"""Fetch the pinned FMB subset. FFmpeg seeks into the two packed AV1 streams.

CPU build dependencies: pip install -r scripts/requirements-stage5.txt
Run from the checkout: python scripts/fetch_stage5_fmb.py --staging data/stage5_staging
Use --endpoint or HF_ENDPOINT for a compatible Hugging Face mirror.
"""
import argparse
from collections import defaultdict
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.request

import duckdb

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from safetraj.ingest import ffmpeg_path
from safetraj.release_io import sha256_file

REPO = "robot-lev/fmb_multi"
REV = "4ae121df98f0b7abb212704a7f296ca32446b6a6"
VIEWS = ("observation.images.side_1", "observation.images.wrist_1")
EP_META = "meta/episodes/chunk-000/file-000.parquet"
META = ("README.md", "meta/info.json", "meta/tasks.parquet", "meta/fmb_episodes.json", EP_META)


def source_url(endpoint, name):
    return f"{endpoint.rstrip('/')}/datasets/{REPO}/resolve/{REV}/{name}"


def download(url, target, digest=None):
    if target.is_file() and (digest is None or sha256_file(target) == digest):
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as out:
        tmp = Path(out.name)
    try:
        with urllib.request.urlopen(url, timeout=60) as response, tmp.open("wb") as out:
            shutil.copyfileobj(response, out, 1024 * 1024)
        if digest is not None and sha256_file(tmp) != digest:
            raise ValueError(f"Source file digest mismatch: {target.name}")
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)


def select_episodes(source, conn):
    details = {e["global_index"]: e for e in json.loads((source / META[3]).read_text())}
    cols = ["episode_index", "length", "data/chunk_index", "data/file_index",
            "dataset_from_index", "dataset_to_index"]
    cols += [f"videos/{cam}/{c}" for cam in VIEWS for c in
             ("chunk_index", "file_index", "from_timestamp", "to_timestamp")]
    projection = ",".join(f'"{c}"' for c in cols)
    rows = conn.execute(f"SELECT {projection} FROM read_parquet(?) ORDER BY episode_index",
                        [str(source / EP_META)]).fetchall()
    groups = defaultdict(list)
    fps = json.loads((source / "meta/info.json").read_text())["fps"]
    for i, n, dc, df, first, stop, *video in rows:
        detail = details[i]
        if detail["n_frames"] != n or stop - first != n:
            raise ValueError(f"Source length mismatch at episode {i}")
        views = {}
        for j, cam in enumerate(VIEWS):
            chunk, pack, start, end = video[j*4:j*4+4]
            if abs((end-start)*fps-n) > .03:
                raise ValueError(f"Source video timestamps disagree at {i}/{cam}")
            views[cam] = {"path": f"videos/{cam}/chunk-{chunk:03}/file-{pack:03}.mp4",
                          "first": round(start*fps)}
        key = (detail["board"], detail["object_id"], tuple(sorted(detail["primitives"])))
        groups[key].append(dict(detail, numeric_file=f"data/chunk-{dc:03}/file-{df:03}.parquet",
                                from_index=first, to_index=stop, views=views))

    # Choose the cohort and its contiguous source-index window before accessing force.
    # Prefer the fewest packed source files, then more demonstrations, then the earliest key.
    best_score = None
    for group in groups.values():
        for n in range(30, min(36, len(group))+1):
            for j in range(len(group)-n+1):
                selection = group[j:j+n]
                numeric = {e["numeric_file"] for e in selection}
                files = numeric | {v["path"] for e in selection for v in e["views"].values()}
                score = (len(numeric), len(files), -n, selection[0]["global_index"])
                if best_score is None or score < best_score:
                    best_score = score
                    best = dict(repo=REPO, revision=REV, fps=fps, cohort_size=len(group),
                                paths=sorted(files), episodes=selection)
    if best_score is None:
        raise ValueError("No coherent group of 30 whole demonstrations")
    best["selection"] = "Same board, object and primitive set; fewest numeric packs, then fewest total packs, maximum 30–36 episodes, earliest global index."
    return best


def fetch_numeric(source, manifest, endpoint, conn):
    numeric = sorted({e["numeric_file"] for e in manifest["episodes"]})
    source_info = {}
    for folder in sorted({str(Path(p).parent) for p in manifest["paths"]}):
        with urllib.request.urlopen(f"{endpoint}/api/datasets/{REPO}/tree/{REV}/{folder}", timeout=30) as resp:
            for row in json.load(resp):
                if row["path"] in manifest["paths"]:
                    source_info[row["path"]] = dict(size=row["size"], sha256=row["lfs"]["oid"])
    if set(source_info) != set(manifest["paths"]):
        raise ValueError("Incomplete upstream file inventory")
    manifest["source_files"] = source_info
    ids = [e["global_index"] for e in manifest["episodes"]]
    with tempfile.TemporaryDirectory(dir=source) as tmp:
        packs = []
        for i, rel in enumerate(numeric):
            file = Path(tmp) / f"source-{i}.parquet"
            download(source_url(endpoint, rel) + "?download=true", file, source_info[rel]["sha256"])
            packs.append(str(file))
        selection = conn.execute("SELECT * FROM read_parquet(?) LIMIT 0", [packs])
        names = [col[0] for col in selection.description]
        for field in ("observation.force", "observation.torque", "observation.state.ee_pose",
                      "observation.state.joint_position", "observation.state.gripper", "frame_index"):
            if field not in names:
                raise ValueError("Missing source field: " + field)
        dest = Path(tmp) / "selected.parquet"
        conn.from_query("SELECT * FROM read_parquet(?) WHERE episode_index=ANY(?) ORDER BY episode_index,frame_index",
                        params=[packs, ids]).write_parquet(str(dest), compression="zstd")
        got = conn.execute("SELECT episode_index,count(*),min(frame_index),max(frame_index),count(DISTINCT frame_index) "
                           "FROM read_parquet(?) GROUP BY 1 ORDER BY 1", [str(dest)]).fetchall()
        if got != [(e["global_index"], e["n_frames"], 0, e["n_frames"]-1, e["n_frames"]) for e in manifest["episodes"]]:
            raise ValueError("Numeric sample counts do not match the source episodes")
        dest.replace(source / "selected.parquet")
    manifest["selected_parquet_sha256"] = sha256_file(source / "selected.parquet")
    print("Real numeric slice:", len(ids), "episodes,", sum(e["n_frames"] for e in manifest["episodes"]), "steps", flush=True)


def encode_video(episode, media, endpoint, fps, ffmpeg):
    eid = episode["global_index"]
    name = f"fmb-{REV[:12]}-{eid:06}.mp4"
    dest = media / name
    with tempfile.TemporaryDirectory(dir=media) as temp:
        out = Path(temp) / "episode.mp4"
        cmd = [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-xerror", "-filter_complex_threads", "1"]
        for camera in VIEWS:
            view = episode["views"][camera]
            cmd += ["-rw_timeout", "25000000", "-ss", f"{view['first']/fps:.6f}", "-threads", "1",
                    "-i", source_url(endpoint, view["path"])]
        cmd += ["-filter_complex", "[0:v:0][1:v:0]hstack=inputs=2:shortest=1[v]", "-map", "[v]",
                "-frames:v", str(episode["n_frames"]), "-an", "-threads", "1", "-c:v", "libx264",
                "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", "-r", str(fps),
                "-g", "10", "-keyint_min", "10", "-sc_threshold", "0", "-movflags", "+faststart", str(out)]
        subprocess.run(cmd, check=True, timeout=150)
        out.replace(dest)
    return {"path": "media/" + name, "bytes": dest.stat().st_size, "sha256": sha256_file(dest)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--staging", type=Path, required=True)
    p.add_argument("--endpoint", default=os.environ.get("HF_ENDPOINT", "https://huggingface.co"))
    a = p.parse_args()
    staging = a.staging.resolve()
    active = (ROOT / "data/current").resolve()
    if staging == active or staging.is_relative_to(active) or active.is_relative_to(staging):
        raise ValueError("FMB staging must be disjoint from the active release")
    if (staging / "build_report.json").exists() and not (staging / "_sources/fmb").exists():
        raise ValueError("Choose an independent staging directory")
    source = staging / "_sources/fmb"
    media = staging / "media"
    source.mkdir(parents=True, exist_ok=True)
    media.mkdir(parents=True, exist_ok=True)
    for rel in META:
        download(source_url(a.endpoint, rel), source / rel)
    with duckdb.connect(config={"threads": 1}) as conn:
        manifest = select_episodes(source, conn)
        fetch_numeric(source, manifest, a.endpoint, conn)
    ff = ffmpeg_path()
    cache = source / "media_progress.json"
    seen = json.loads(cache.read_text()) if cache.exists() else {}
    for ep in manifest["episodes"]:
        key = str(ep["global_index"])
        old = seen.get(key)
        if old is None or not (staging / old["path"]).is_file() or sha256_file(staging/old["path"]) != old["sha256"]:
            seen[key] = encode_video(ep, media, a.endpoint, manifest["fps"], ff)
            tmp = cache.with_suffix(".tmp")
            tmp.write_text(json.dumps(seen, sort_keys=True))
            tmp.replace(cache)
        ep["media"] = seen[key]
        print("FMB media", key, ep["n_frames"], ep["media"]["bytes"], flush=True)
    target = source / "selection.json"
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    tmp.replace(target)


if __name__ == "__main__":
    main()
