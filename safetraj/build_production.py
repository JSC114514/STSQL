"""Publish a checked, CPU-only LIBERO release from RLDS and the Stage 0 manifests."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import csv
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
from uuid import uuid4
from io import BytesIO

from PIL import Image

from .ingest import FPS, ROOT, SUITES, encode, ffmpeg_path, file_sha256, frame_rows
from .rlds import read_episodes
from .scenes import load_layout, task_id
from .schema import FRAME_FIELDS, build_catalog


FORMAT_VERSION = "safetraj-stage1.v1"
EXPECTED_COUNTS = {"episodes": 1693, "frames": 273465, "tasks": 40, "videos": 300}
BYTE_LIMIT = 300_000_000


def require(condition, explanation):
    if not condition:
        raise ValueError(explanation)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def fingerprint(value):
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(payload).hexdigest()


def source_manifest(root):
    """来源指纹按相对文件名及实际字节计算，不依赖机器路径、mtime 或 inode。"""
    records = []
    for suite in SUITES:
        folder = root / f"libero_{suite}_no_noops" / "1.0.0"
        shards = sorted(folder.glob("*.tfrecord-*"))
        require(bool(shards), f"Missing RLDS shards for {suite}")
        files = shards + [p for p in (folder / "dataset_info.json", folder / "features.json")
                          if p.is_file()]
        for path in files:
            records.append(dict(path=path.relative_to(root).as_posix(), bytes=path.stat().st_size,
                                sha256=file_sha256(path)))
    return records


def frozen_inputs(directory):
    """四份清册按稳定来源键交叉比对，黄金框沿用 Stage 0 全精度闭区间。"""
    episodes = read_json(directory / "episodes.json")
    chosen = read_json(directory / "selection.json")
    media = read_json(directory / "media.json")
    survey = read_json(directory / "survey.json")
    scenes = read_json(directory / "scene-audit.json")["tasks"]
    indexed = {r["episode_id"]: r for r in episodes}
    selected = {r["episode_id"]: r for r in chosen}
    encodings = {r["episode_id"]: r for r in media}
    require(len(indexed) == len(episodes) == EXPECTED_COUNTS["episodes"], "Invalid episode inventory")
    require(len(set(r["eid"] for r in episodes)) == len(episodes), "Duplicate numeric source key")
    require(sum(r["num_frames"] for r in episodes) == EXPECTED_COUNTS["frames"], "Frame count mismatch")
    require(len(chosen) == len(selected) == len(media) == EXPECTED_COUNTS["videos"]
            and selected.keys() == encodings.keys(), "Selection and media inventories differ")
    scope = {(r["suite"], r["task_id"], r["task_prompt"]) for r in episodes}
    require(len(scope) == 40 and all(tid == task_id(prompt) for _, tid, prompt in scope),
            "Invalid task identity")
    require(len(scenes) == 40 and {(r["suite"], r["tid"], r["prompt"]) for r in scenes} == scope,
            "Scene inventory does not cover all tasks")
    for key, entry in selected.items():
        reference = encodings[key]
        require(entry == indexed.get(key) and reference["eid"] == entry["eid"]
                and reference["frames"] == entry["num_frames"], f"Stale media reference: {key}")
        signature = reference["sha256"]
        require(len(signature) == 64 and all(c in "0123456789abcdef" for c in signature),
                f"Invalid video digest: {key}")
    quota = Counter((r["suite"], r["task_id"]) for r in chosen)
    gold = set(survey["gold"])
    require(len(gold) == 4 and len(quota) == 40, "Missing gold or stratified selections")
    presets = []
    for row in survey["tasks"]:
        require(quota[row["suite"], row["tid"]] == row["video_n"], "Task video quota mismatch")
        if row["tid"] in gold:
            require(quota[row["suite"], row["tid"]] == 14, "Gold task must have 14 videos")
            presets.append((row["suite"], row["tid"], [ex["bounds"] for ex in row["examples"]]))
    require(len(presets) == 4, "Incomplete gold presets")
    return indexed, encodings, scenes, presets


def inspect_glb(path, layout):
    """验证实际 GLB 头、内嵌贴图和纹理尺寸；网格的米制坐标另由共享解码器复核。"""
    buf = path.read_bytes()
    magic, version, size, json_bytes, tag = struct.unpack_from("<4sIII4s", buf)
    require((magic, version, size, tag) == (b"glTF", 2, len(buf), b"JSON"), f"Invalid GLB: {path}")
    gltf = json.loads(buf[20:20+json_bytes])
    bin_size, tag = struct.unpack_from("<I4s", buf, 20+json_bytes)
    binary = memoryview(buf)[28+json_bytes:]
    require(tag == b"BIN\x00" and len(binary) == bin_size, f"Invalid GLB BIN chunk: {path}")
    require(not any("uri" in b for b in gltf["buffers"]), "Unexpected external buffer")
    images = gltf.get("images", [])
    require(len(images) == layout["model"]["texture_count"], f"Missing texture: {path}")
    for texture in images:
        view = gltf["bufferViews"][texture["bufferView"]]
        start = view.get("byteOffset", 0)
        with Image.open(BytesIO(binary[start:start+view["byteLength"]])) as image:
            image.load()
            require(max(image.size) <= 512, f"Oversized GLB texture: {path}")


def stage_scenes(directory, release, scene_rows):
    """保留每任务入口，相同模型只保留一份实体；只从历史场景复制，不修改历史文件。"""
    sources = directory / "scenes"
    models = {}
    rows = []
    measurements = []
    for entry in sorted(scene_rows, key=lambda r: (r["suite"], r["tid"])):
        suite, tid, prompt = entry["suite"], entry["tid"], entry["prompt"]
        require(entry["ok"] and tid == task_id(prompt), f"Unverified scene {suite}/{tid}")
        layout = load_layout(sources, suite, prompt)
        require(layout["available"] and layout["source"]["initial_state_index"] == 0 and
                layout["source"]["state_sha256"] == entry["state_sha"] and
                layout["table_z"] == entry["table_z"], f"Invalid reference state: {suite}/{tid}")
        name = Path("scenes") / suite / tid
        mesh_name, layout_name = name.with_suffix(".glb"), name.with_suffix(".json")
        glb = directory / mesh_name
        src = directory / layout_name
        check = sources / suite / ".checks" / (tid + ".json")
        refs = read_json(check)
        digest = file_sha256(glb)
        require(digest == refs["sha256"] == layout["model"]["sha256"] == entry["glb_hash"]
                and refs["source_sha256"] == entry["state_sha"]
                and glb.stat().st_size == entry["bytes"], f"Unmatched reference mesh {suite}/{tid}")
        dest = release / mesh_name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if digest not in models:
            inspect_glb(glb, layout)
            shutil.copyfile(glb, dest)
            models[digest] = dest
        else:
            dest.symlink_to(os.path.relpath(models[digest], dest.parent))
        shutil.copyfile(src, release / layout_name)
        rows.append(dict(suite=suite, task_id=tid, task_prompt=prompt, table_z=layout["table_z"],
                         path=mesh_name.as_posix(), layout_path=layout_name.as_posix(), sha256=digest,
                         bytes=entry["bytes"], layout_sha256=file_sha256(src), layout_bytes=src.stat().st_size,
                         reference_sha256=file_sha256(check), initial_state_sha256=entry["state_sha"]))
        measurements.append(dict(model=str(dest), references=str(check)))
    node = os.environ.get("NODE") or shutil.which("node")
    if not node:
        import importlib.util
        pkg = importlib.util.find_spec("playwright")
        if pkg and pkg.origin:
            node = Path(pkg.origin).parent / "driver" / "node"
    if not node:
        raise RuntimeError("Node is required for the CPU Meshopt geometry check (set NODE)")
    tool = Path(__file__).with_name("measure_alignment.mjs")
    process = subprocess.run([node, tool], input=json.dumps(measurements), text=True,
                             capture_output=True)
    if process.returncode:
        raise RuntimeError(f"Meshopt verification failed: {process.stderr[-2500:]}")
    for row, metric in zip(rows, json.loads(process.stdout), strict=True):
        require(metric["reference_points"] > 0 and 0 <= metric["max_alignment_error_mm"] < 1.0,
                f"Geometry out of tolerance for {row['task_id']}")
        row.update(metric)
    return rows


def stage_episodes(raw, release, data, scratch, indexed, expected_media):
    """逐条流读原始 RLDS，边生成数值表边编码指定视频，最终每条均验证 Stage 0 SHA。"""
    ffmpeg = ffmpeg_path()
    dest = release / "media"
    dest.mkdir()
    seen = set()
    media = []
    with (scratch / "frames.csv").open("w", newline="", encoding="utf-8") as source:
        writer = csv.writer(source, lineterminator="\n")
        writer.writerow(FRAME_FIELDS)
        for suite in SUITES:
            for key, episode in read_episodes(raw, suite, None):
                inventory = indexed.get(key)
                require(inventory and key not in seen and inventory["suite"] == suite
                        and episode.task_prompt() == inventory["task_prompt"], f"Unmatched episode: {key}")
                seen.add(key)
                states = episode.states()
                require(len(states) == inventory["num_frames"], f"RLDS length mismatch: {key}")
                previous = (None, None, None)
                for _, step, x, y, z, disp, jerk, left, right, width in frame_rows(key, states):
                    require(None not in (x, y, z, left, right), f"Non-finite RLDS state {key}/{step}")
                    writer.writerow((inventory["eid"], step, x, y, z, *previous,
                                     disp, jerk, left, right, width))
                    previous = (x, y, z)
                if key not in expected_media:
                    continue
                reference = expected_media[key]
                digest = reference["sha256"]
                name = digest + ".mp4"
                target = dest / name
                # 只接纳字节和哈希匹配的旧媒体；其他情况严格从当前原始 JPEG 重建。
                if not target.exists():
                    for candidate in (data / "media" / name, data / "videos" / name):
                        if (candidate.is_file() and candidate.stat().st_size == reference["bytes"]
                                and file_sha256(candidate) == digest):
                            shutil.copyfile(candidate, target)
                            break
                    else:
                        encode(episode, target, len(states), ffmpeg)
                require(target.stat().st_size == reference["bytes"] and file_sha256(target) == digest,
                        f"MP4 differs from Stage 0 ({key}); use the same FFmpeg/libx264 encoder")
                media.append(dict(episode_id=key, suite=suite, task_id=inventory["task_id"],
                                  num_frames=len(states), path="media/"+name, sha256=digest,
                                  bytes=reference["bytes"]))
            print(f"Read {suite}: {len(seen)} episodes, {len(media)} selected videos", flush=True)
    require(seen == indexed.keys() and len(media) == len(expected_media), "Incomplete input scan")
    return sorted(media, key=lambda m: m["episode_id"])


def inventory_evidence(directory, archive):
    """若提供已归档的报告附件，则逐份核对校准清册，防止同数量、不同来源的替换。"""
    names = ("selection.json", "media.json", "episodes.json", "survey.json", "scene-audit.json")
    digests = {n: file_sha256(directory/n) for n in names}
    if archive:
        from zipfile import ZipFile
        with ZipFile(archive) as zipped:
            for name in names:
                original = zipped.read("measurements/" + name)
                require(hashlib.sha256(original).hexdigest() == digests[name],
                        f"Preflight manifest differs from published evidence: {name}")
    return digests


def payload_bytes(report):
    # 单个发布目录即便复制到另一台机器，也可用这些相对路径核验全部资产。
    return (json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode()


def save_report(release, inventory_sha, build_code_sha, source_files, evidence, episodes, media, scenes):
    catalog = release / "safetraj.duckdb"
    models = {r["sha256"]: r["bytes"] for r in scenes}
    videos = {r["sha256"]: r["bytes"] for r in media}
    sizes = dict(database=catalog.stat().st_size, glb=sum(models.values()),
                 layouts=sum(r["layout_bytes"] for r in scenes), media=sum(videos.values()),
                 build_report=0, total=0, limit=BYTE_LIMIT)
    counts = dict(episodes=len(episodes), frames=sum(r["num_frames"] for r in episodes),
                  tasks=len(scenes), videos=len(media), unique_glbs=len(models))
    report = dict(schema_version=FORMAT_VERSION, built_at=datetime.now(timezone.utc).isoformat(),
                  inventory_sha256=inventory_sha, build_code_sha256=build_code_sha,
                  database_sha256=file_sha256(catalog),
                  counts=counts, bytes=sizes, source_files=source_files, preflight_sha256=evidence,
                  codec=dict(format="H.264", width=512, height=256, fps=FPS, gop=10,
                             pix_fmt="yuv420p", faststart=True),
                  scenes=scenes, media=media,
                  size_scope="Published DuckDB, unique GLB and MP4 bytes, all task layouts and this "
                             "report. Local development dependencies, historical releases and review ledgers "
                             "are outside this portable package.")
    asset_bytes = sum(sizes[k] for k in ("database", "glb", "layouts", "media"))
    for _ in range(8):
        content = payload_bytes(report)
        if sizes["build_report"] == len(content):
            require(sizes["total"] < BYTE_LIMIT, f"Production release exceeds budget: {sizes['total']}")
            (release / "build_report.json").write_bytes(content)
            return report
        sizes["build_report"] = len(content)
        sizes["total"] = asset_bytes + len(content)
    raise RuntimeError("Could not determine build_report byte count")


def verify_release(root):
    """直接核对发布目录的尺寸、内容摘要及数据库元信息，可脱离原始 RLDS 调用。"""
    import duckdb
    root = root.resolve()
    report = read_json(root / "build_report.json")
    require(report["schema_version"] in (FORMAT_VERSION, "safetraj-stage3.5.v1"), "Unexpected production schema")
    for key, number in EXPECTED_COUNTS.items():
        require(report["counts"][key] == number, f"Count mismatch: {key}")
    files = {}

    def check(relative, size, sha):
        actual = (root / relative).resolve(strict=True)
        require(actual.is_relative_to(root), f"Asset outside release: {relative}")
        if actual not in files:
            files[actual] = (actual.stat().st_size, file_sha256(actual))
        require(files[actual] == (size, sha), f"Asset digest or length mismatch: {relative}")

    sizes = report["bytes"]
    check("safetraj.duckdb", sizes["database"], report["database_sha256"])
    for row in report["media"]:
        check(row["path"], row["bytes"], row["sha256"])
    for row in report["scenes"]:
        check(row["path"], row["bytes"], row["sha256"])
        check(row["layout_path"], row["layout_bytes"], row["layout_sha256"])
        require(row["reference_points"] > 0 and 0 <= row["max_alignment_error_mm"] < 1.0,
                f"Invalid alignment evidence: {row['task_id']}")
    require(len(report["media"]) == 300 and len(report["scenes"]) == 40, "Incomplete media inventory")
    if report["schema_version"]=="safetraj-stage3.5.v1":
        robot=report["robot"]
        for key in ("model","kinematics"):
            asset=robot[key];check(asset["path"],asset["bytes"],asset["sha256"])
        require(robot["fk"]["quantized_max_mm"]<1.0 and robot["fk"]["frames"]==273465, "Invalid FK evidence")
    self_size = (root / "build_report.json").stat().st_size
    require(self_size == sizes["build_report"] and
            sum(n for n, _ in files.values()) + self_size == sizes["total"] < BYTE_LIMIT,
            "Release byte accounting mismatch")
    with duckdb.connect(str(root / "safetraj.duckdb"), read_only=True) as db:
        info = db.execute("SELECT inventory_sha256, episode_count, frame_count FROM dataset_info").fetchone()
        require(info == (report["inventory_sha256"], 1693, 273465), "Database fingerprint mismatch")
        counts = db.execute("""SELECT (SELECT count(*) FROM episodes), (SELECT count(*) FROM frames),
              (SELECT count(*) FROM tasks), (SELECT count(*) FROM episodes WHERE has_video),
              (SELECT count(*) FROM traj_index), (SELECT count(*) FROM presets)""").fetchone()
        require(counts == (1693, 273465, 40, 300, 1693, 4), "Incomplete production catalog")
        expected = {(r["episode_id"], r["path"]) for r in report["media"]}
        require(expected == set(db.execute("SELECT episode_id, video_path FROM episodes "
                                           "WHERE has_video").fetchall()), "Stale catalog media reference")
    return report


def symlink_atomic(link, target):
    if link.is_symlink() and link.readlink() == target:
        return
    temporary = link.with_name("." + link.name + "-" + uuid4().hex)
    try:
        temporary.symlink_to(target)
        temporary.replace(link)
    finally:
        temporary.unlink(missing_ok=True)


def publish(data, release, report):
    """先接好与旧版逻辑等价的稳定入口，最后仅替换 current，不删除任何旧发布。"""
    current = data / "current"
    require(not current.exists() or current.is_symlink(), "Unmanaged current directory")
    previous = current.resolve(strict=True) if current.exists() else None
    if previous:
        require(previous.parent == data / "releases", "Current release outside managed releases")
    for name in ("safetraj.duckdb", "media", "build_report.json"):
        public = data / name
        require(not public.exists() or (public.is_symlink() and public.readlink() == Path("current")/name),
                f"Refusing to replace unmanaged {name}")
    public_scenes = data / "scenes"
    if public_scenes.exists() and not public_scenes.is_symlink():
        # V1.5 的八个实文件属于已交付的场景。与冻结清册逐字节一致时直接保留；
        # 新模型仅建立跟随 current 的入口，历史 release 始终只读。
        require(previous is not None, "No old release for existing V1.5 scenes")
        for scene in report["scenes"]:
            for key in ("path", "layout_path"):
                relative = Path(scene[key])
                link = data / relative
                link.parent.mkdir(exist_ok=True, parents=True)
                destination = Path(os.path.relpath(current / relative, link.parent))
                if link.is_symlink():
                    require(link.readlink() == destination, f"Unmanaged task reference: {link}")
                    continue
                if link.exists():
                    expected = scene["sha256" if key == "path" else "layout_sha256"]
                    require(link.is_file() and file_sha256(link) == expected,
                            f"Conflicting standalone scene at {link}; existing file preserved")
                    continue
                symlink_atomic(link, destination)
    else:
        require(not public_scenes.is_symlink() or public_scenes.readlink() == Path("current/scenes"),
                "Unmanaged scenes link")
        symlink_atomic(public_scenes, Path("current/scenes"))
    if report.get("robot") and not public_scenes.is_symlink():
        arm_link=public_scenes/"robot"
        expected=Path(os.path.relpath(current/"scenes/robot",public_scenes))
        require(not arm_link.exists() or (arm_link.is_symlink() and arm_link.readlink()==expected),
                "Unmanaged public robot asset directory")
        symlink_atomic(arm_link,expected)
    # V0 校准日志独立于全量版，不把旧的 8 轨迹报告误署为本次生产构建。
    calibration = data / "calibration.json"
    if (previous and calibration.is_symlink() and calibration.readlink() == Path("current/calibration.json")
            and (previous / "calibration.json").is_file()):
        symlink_atomic(calibration, (previous / "calibration.json").relative_to(data))
    for name in ("safetraj.duckdb", "media", "build_report.json"):
        symlink_atomic(data / name, Path("current") / name)
    symlink_atomic(current, release.relative_to(data))


def build(args):
    data = args.data_dir.resolve()
    raw = args.rlds_dir.resolve(strict=True)
    inputs = args.preflight_dir.resolve(strict=True)
    if (inputs / "measurements").is_dir():
        inputs = inputs / "measurements"
    require(not data.is_relative_to(raw) and not data.is_relative_to(inputs),
            "The destination must be outside the read-only inputs")
    data.mkdir(parents=True, exist_ok=True)
    releases = data / "releases"
    releases.mkdir(exist_ok=True)
    with (data / ".ingest.lock").open("a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        indexed, media_ref, scene_ref, presets = frozen_inputs(inputs)
        evidence = inventory_evidence(inputs, args.reference_archive)
        source_files = source_manifest(raw)
        # 数据版本同时绑定 RLDS 字节、稳定键、300+40 个资产及场景布局与参考初态。
        scene_inputs = [(r["suite"], r["tid"], r["glb_hash"],
                         file_sha256(inputs/"scenes"/r["suite"]/(r["tid"]+".json")),
                         file_sha256(inputs/"scenes"/r["suite"]/".checks"/(r["tid"]+".json")))
                        for r in sorted(scene_ref, key=lambda x: (x["suite"], x["tid"]))]
        modules = ("schema.py", "build_production.py", "measure_alignment.mjs", "ingest.py", "rlds.py")
        code = {module: file_sha256(Path(__file__).with_name(module)) for module in modules}
        build_code_sha = fingerprint(code)
        # 账本中的公开版本同时区分源字节和派生算法，避免修改运动学算法后沿用旧决定。
        inventory = fingerprint(dict(schema=FORMAT_VERSION, build_code_sha256=build_code_sha,
                                     raw=source_files, evidence=evidence, scenes=scene_inputs))
        generation = releases / ("stage1-" + inventory[:24])
        if generation.exists():
            report = verify_release(generation)
            publish(data, generation, report)
            return report
        with tempfile.TemporaryDirectory(prefix=".stage1-", dir=data) as tmp:
            scratch = Path(tmp)
            release = scratch / "release"
            release.mkdir()
            scenes = stage_scenes(inputs, release, scene_ref)
            media = stage_episodes(raw, release, data, scratch, indexed, media_ref)
            episodes = sorted(indexed.values(), key=lambda e: (e["suite"], e["task_id"], e["episode_id"]))
            tasks = [(s["suite"], s["task_id"], s["task_prompt"], s["table_z"]) for s in scenes]
            build_catalog(release / "safetraj.duckdb", scratch / "frames.csv", episodes,
                          tasks, media, presets, inventory)
            report = save_report(release, inventory, build_code_sha, source_files, evidence,
                                 episodes, media, scenes)
            verify_release(release)
            release.rename(generation)
        publish(data, generation, report)
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight-dir", type=Path, default=os.environ.get("SAFETRAJ_PREFLIGHT_DIR"),
                        help="Stage 0 measurements directory (or its parent)")
    parser.add_argument("--rlds-dir", type=Path, default=os.environ.get("SAFETRAJ_RLDS_DIR"),
                        help="Parent of the four read-only RLDS suites")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data",
                        help="Production catalog entries and immutable releases")
    archive = ROOT / "docs" / "02_preflight_evidence.zip"
    parser.add_argument("--reference-archive", type=Path, default=archive if archive.is_file() else None,
                        help="Compare calibrated manifests against the published Stage 0 evidence ZIP")
    parser.add_argument("--verify-only", action="store_true",
                        help="Verify the current release's hashes, metadata, counts and byte budget")
    args = parser.parse_args()
    if args.verify_only:
        report = verify_release((args.data_dir / "safetraj.duckdb").resolve(strict=True).parent)
    else:
        if not args.rlds_dir or not args.preflight_dir:
            parser.error("Building requires --rlds-dir and --preflight-dir (or their environment variables)")
        os.environ["CUDA_VISIBLE_DEVICES"] = ""
        report = build(args)
    print(json.dumps({k: report[k] for k in ("inventory_sha256", "counts", "bytes")}, indent=2))


if __name__ == "__main__":
    main()
