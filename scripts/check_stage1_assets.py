"""独立核对成品字节、视频帧表、HTTP Range 和 RLDS 源画面。"""
import hashlib
import io
import json
import struct
import subprocess
from pathlib import Path
from urllib.parse import quote

from PIL import Image, ImageChops, ImageStat

from safetraj.ingest import ffmpeg_path, file_sha256
from safetraj.rlds import read_episodes


def require(condition, detail):
    if not condition:
        raise AssertionError(detail)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def atoms(data):
    """解析 ISO BMFF 子块，保留偏移来检查 faststart 顺序。"""
    view = memoryview(data)
    pos = 0
    while pos < len(view):
        require(pos + 8 <= len(view), "truncated MP4 box header")
        size, kind = struct.unpack_from(">I4s", view, pos)
        header = 8
        if size == 1:
            size, = struct.unpack_from(">Q", view, pos + 8)
            header = 16
        elif size == 0:
            size = len(view) - pos
        require(header <= size <= len(view) - pos, f"invalid MP4 box {kind}")
        yield kind, pos, view[pos + header:pos + size]
        pos += size


def box(data, kind):
    return next(content for name, _, content in atoms(data) if name == kind)


def verify_mp4(data, frames):
    top = {name: (pos, value) for name, pos, value in atoms(data)}
    require(top[b"moov"][0] < top[b"mdat"][0], "moov must precede mdat")
    tracks = [value for name, _, value in atoms(top[b"moov"][1]) if name == b"trak"]
    video = [box(track, b"mdia") for track in tracks
             if bytes(box(box(track, b"mdia"), b"hdlr")[8:12]) == b"vide"]
    require(len(video) == 1, "expected one stitched video track")
    mdhd = box(video[0], b"mdhd")
    scale, = struct.unpack_from(">I", mdhd, 20 if mdhd[0] == 1 else 12)
    table = box(box(video[0], b"minf"), b"stbl")
    desc = box(table, b"stsd")
    entry = list(atoms(desc[8:]))
    require(len(entry) == 1 and entry[0][0] == b"avc1", "expected H.264")
    require(struct.unpack_from(">HH", entry[0][2], 24) == (512, 256), "video dimensions")
    stts = box(table, b"stts")
    durations = list(struct.iter_unpack(">II", stts[8:]))
    require(sum(n for n, _ in durations) == frames, "sample counts")
    require(all(duration * 20 == scale for _, duration in durations), "expected constant 20 fps")
    keyframes = [n for (n,) in struct.iter_unpack(">I", box(table, b"stss")[8:])]
    require(keyframes == list(range(1, frames + 1, 10)), f"expected GOP=10, got {keyframes[:5]}")


def checked_path(root, relative):
    p = Path(relative)
    require(not p.is_absolute() and '..' not in p.parts, f"invalid release path {p}")
    return root / p


def check_range(client, url, raw, mime):
    response = client.get(url, headers={"Range": "bytes=0-23"})
    response.raise_for_status()
    require(response.status_code == 206 and response.content == raw[:24], f"range bytes {url}")
    require(response.headers.get("content-range") == f"bytes 0-23/{len(raw)}", url)
    require(response.headers["content-type"].split(";")[0] == mime, f"{url}: content-type")


def check_pixel_samples(conn, root, source, ffmpeg):
    """每套件一条、每条三个步的左右原始 JPEG 对比，有损 H.264 用 RGB 平均误差。"""
    samples = []
    for suite, key, path, size in conn.execute("""
        SELECT suite, episode_id, video_path, num_frames FROM episodes WHERE has_video
        QUALIFY row_number() OVER (PARTITION BY suite ORDER BY episode_id) = 1 ORDER BY suite
    """).fetchall():
        for eid, ep in read_episodes(source, suite, None):
            if eid != key:
                continue
            targets = {0, size // 2, size - 1}
            for step, pair in enumerate(zip(ep.images("image"), ep.images("wrist_image"), strict=True)):
                if step not in targets:
                    continue
                cmd = [ffmpeg, "-nostdin", "-v", "error", "-threads", "1", "-filter_threads", "1",
                       "-ss", f"{step / 20:.6f}", "-i", str(checked_path(root, path)),
                       "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
                frame = Image.frombytes("RGB", (512, 256), subprocess.check_output(cmd))
                error = []
                for side, jpeg in enumerate(pair):
                    with Image.open(io.BytesIO(jpeg)) as original:
                        pane = frame.crop((side * 256, 0, (side + 1) * 256, 256))
                        difference = ImageChops.difference(pane, original.convert("RGB"))
                        error.append(sum(ImageStat.Stat(difference).mean) / 3)
                require(max(error) < 10, f"{eid} step {step} wrong frame / view: {error}")
                samples.append({"episode_id": eid, "step": step, "mean_rgb_error": error})
            break
    require(len(samples) == 12, "source comparison requires 4 suites x 3 frames")
    return samples


def verify_assets(data, conn, client, preflight=None, source=None):
    release = (data / "safetraj.duckdb").resolve().parent
    report_file = data / "build_report.json"
    report = json.loads(report_file.read_text(encoding="utf-8"))
    ffmpeg = ffmpeg_path()
    media = {r["episode_id"]: r for r in report["media"]}
    scenes = {(r["suite"], r["task_id"]): r for r in report["scenes"]}
    require(len(media) == len(report["media"]) == 300, "300 unique recorded videos")
    require(len(scenes) == len(report["scenes"]) == 40, "40 unique tasks")
    if preflight:
        selection = json.loads((preflight / "selection.json").read_text(encoding="utf-8"))
        reference = json.loads((preflight / "media.json").read_text(encoding="utf-8"))
        require(set(media) == {r["episode_id"] for r in selection}, "Stage 0 selection differs")
        require({i: (r["sha256"], r["bytes"]) for i, r in media.items()} ==
                {r["episode_id"]: (r["sha256"], r["bytes"]) for r in reference}, "Stage 0 MP4 changed")
    video_rows = conn.execute("""
        SELECT episode_id, video_path, num_frames FROM episodes WHERE has_video ORDER BY episode_id
    """).fetchall()
    require({r[0] for r in video_rows} == set(media), "catalog video membership")
    actual_media_paths = set()
    media_bytes = 0
    for eid, path, count in video_rows:
        row = media[eid]
        file = checked_path(release, path)
        raw = file.read_bytes()
        require(path == row["path"] and count == row["num_frames"], f"media catalog {eid}")
        require(sha(raw) == row["sha256"] and len(raw) == row["bytes"], f"media hash {eid}")
        require((data / path).read_bytes() == raw, f"public media alias {path}")
        verify_mp4(raw, count)
        # -xerror 将中途坏帧变成出错，覆盖清册中的全部视频及全部帧。
        subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-xerror", "-threads", "1",
                        "-i", str(file), "-f", "null", "-"], check=True,
                       stdout=subprocess.DEVNULL)
        check_range(client, "/" + quote(path), raw, "video/mp4")
        actual_media_paths.add(file.resolve())
        media_bytes += len(raw)
    require(actual_media_paths == {p.resolve() for p in (release / "media").glob("*.mp4")}, "extra media")

    glb_sizes = {}
    layout_bytes = 0
    max_error = 0.0
    points = 0
    for (suite, tid), row in scenes.items():
        glb = checked_path(release, row["path"])
        layout = checked_path(release, row["layout_path"])
        raw = glb.read_bytes()
        require(struct.unpack_from("<4sII", raw) == (b"glTF", 2, len(raw)), f"GLB header {tid}")
        size, kind = struct.unpack_from("<I4s", raw, 12)
        require(kind == b"JSON" and len(json.loads(raw[20:20 + size])["meshes"]) > 0, f"GLB meshes {tid}")
        require(len(raw) == row["bytes"] and sha(raw) == row["sha256"], f"GLB digest {tid}")
        meta = layout.read_bytes()
        require(sha(meta) == row["layout_sha256"] and len(meta) == row["layout_bytes"], tid)
        require((data / row["path"]).read_bytes() == raw and (data / row["layout_path"]).read_bytes() == meta, tid)
        require(0 <= row["max_alignment_error_mm"] < 1 and row["reference_points"] > 0, f"alignment {tid}")
        endpoint = f"/api/scene/{suite}/{tid}"
        response = client.get(endpoint)
        response.raise_for_status()
        check_range(client, endpoint + "/model.glb", raw, "model/gltf-binary")
        glb_sizes[row["sha256"]] = len(raw)
        layout_bytes += len(meta)
        points += row["reference_points"]
        max_error = max(max_error, row["max_alignment_error_mm"])
    measured = {"database": (release / "safetraj.duckdb").stat().st_size,
                "glb": sum(glb_sizes.values()), "layouts": layout_bytes, "media": media_bytes,
                "build_report": report_file.stat().st_size}
    measured["total"] = sum(measured.values())
    measured["limit"] = 300_000_000
    expected_files = {release/"safetraj.duckdb", release/"build_report.json", *actual_media_paths}
    for row in scenes.values():
        expected_files.update([release/row["path"], release/row["layout_path"]])
    require({p for p in release.rglob("*") if p.is_file()} == expected_files,
            "unaccounted files inside the portable release")
    for key, value in measured.items():
        require(report["bytes"][key] == value, f"byte ledger {key}: {report['bytes'].get(key)} vs {value}")
    require(measured["total"] < measured["limit"], "production release exceeds 300 decimal MB")
    if source:
        for spec in report["source_files"]:
            item = checked_path(source, spec["path"])
            require(item.stat().st_size == spec["bytes"] and file_sha256(item) == spec["sha256"],
                    f"read-only RLDS changed during the build: {spec['path']}")
    return {"counts": report["counts"], "bytes": measured, "range_mp4": len(media),
            "range_glb": len(scenes), "full_mp4_decodes": len(media), "decoded_frames": sum(r[2] for r in video_rows),
            "source_files_rehashed": len(report["source_files"]) if source else 0,
            "alignment_reference_points": points, "max_alignment_error_mm": max_error,
            "source_seek_samples": check_pixel_samples(conn, release, source, ffmpeg) if source else [],
            "inventory_sha256": report["inventory_sha256"]}
