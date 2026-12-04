# 接入 LIBERO 示范，将逐步状态、轨迹摘要与同步视频发布为一版可查询的数据。
"""Build the SafeTraj-SQL catalog and measure real CPU video encoding."""
import argparse
import csv
import fcntl
import hashlib
import io
import json
import math
import os
import resource
import shutil
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import duckdb
from PIL import Image

from .rlds import add_rlds_argument, read_episodes

ROOT = Path(__file__).resolve().parents[1]
SUITES = ("spatial", "object", "goal", "10")
FPS = 20
TIME_BASE = "Retained RLDS steps; video at 20 fps. Motion units are m/step and m/step^3."
COLUMNS = {
    "episode_id": "VARCHAR", "step": "INTEGER", "ee_x": "DOUBLE", "ee_y": "DOUBLE",
    "ee_z": "DOUBLE", "step_disp": "DOUBLE", "jerk_step": "DOUBLE",
    "finger_l": "DOUBLE", "finger_r": "DOUBLE", "gripper_open": "DOUBLE",
}


def cpu_seconds():
    # 同时统计 Python 与已退出的 FFmpeg 子进程所消耗的 CPU 时间。
    me = resource.getrusage(resource.RUSAGE_SELF)
    children = resource.getrusage(resource.RUSAGE_CHILDREN)
    return me.ru_utime + me.ru_stime + children.ru_utime + children.ru_stime


def difference(current, previous):
    if current is None or previous is None:
        return None
    return tuple(a - b for a, b in zip(current, previous))


def frame_rows(key, states):
    # key 是稳定轨迹键；states 每行是一个观测步。差分历史只在本条轨迹内延续。
    previous_position = previous_delta = previous_accel = None
    for step, row in enumerate(states):
        x, y, z = (v if math.isfinite(v) else None for v in row[:3])
        left, right = (v if math.isfinite(v) else None for v in row[6:8])
        position = (x, y, z) if None not in (x, y, z) else None
        # 先做向量差分，再取范数；历史不足或坐标缺失时相应指标写作 NULL。
        delta = difference(position, previous_position)
        accel = difference(delta, previous_delta)
        jerk = difference(accel, previous_accel)
        yield (key, step, x, y, z, math.hypot(*delta) if delta is not None else None,
               math.hypot(*jerk) if jerk is not None else None, left, right,
               left - right if left is not None and right is not None else None)
        previous_position, previous_delta, previous_accel = position, delta, accel


def ffmpeg_path():
    requested = os.environ.get("FFMPEG")
    if requested:
        return requested
    executable = shutil.which("ffmpeg")
    if executable:
        return executable
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError as err:
        raise RuntimeError("Set FFMPEG to an ffmpeg binary with libx264 support") from err


def encode(episode, output, expected, ffmpeg):
    wall_start, cpu_start = time.perf_counter(), cpu_seconds()
    # episode 提供两路同步图像，expected 来自状态行数。output 接收可按步号定位的视频。
    command = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-video_size", "512x256",
        "-framerate", str(FPS), "-i", "pipe:0", "-an", "-filter_threads", "1",
        "-c:v", "libx264", "-preset", "veryfast", "-threads", "1", "-pix_fmt", "yuv420p",
        "-b:v", "560k", "-maxrate", "640k", "-bufsize", "640k", "-g", "10",
        "-keyint_min", "10", "-sc_threshold", "0", "-movflags", "+faststart", str(output),
    ]
    canvas = Image.new("RGB", (512, 256))
    with tempfile.TemporaryFile(dir=output.parent) as errors:
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=errors)
        try:
            count = 0
            with process.stdin as pipe:
                # 同一步的前视在左、腕部在右；两路帧数或状态长度不一致即报错。
                for front, wrist in zip(episode.images("image"), episode.images("wrist_image"), strict=True):
                    for offset, payload in ((0, front), (256, wrist)):
                        with Image.open(io.BytesIO(payload)) as image:
                            if (image.format, image.size, image.mode) != ("JPEG", (256, 256), "RGB"):
                                raise ValueError("Unexpected LIBERO image format")
                            canvas.paste(image, (offset, 0))
                    pipe.write(canvas.tobytes())
                    count += 1
                if count != expected:
                    raise ValueError(f"Video has {count} steps, state has {expected}")
            if process.wait() != 0:
                raise RuntimeError("ffmpeg failed")
        except BaseException as err:
            if process.poll() is None:
                process.kill()
            process.wait()
            errors.seek(0)
            message = errors.read(4096).decode(errors="replace")
            if message:
                raise RuntimeError(f"ffmpeg reported {message}") from err
            raise
    return time.perf_counter() - wall_start, cpu_seconds() - cpu_start


def build_database(path, frame_csv, episode_rows):
    # path 是待发布的数据库，frame_csv 存逐步数值，episode_rows 存来源与媒体路径。
    conn = duckdb.connect(str(path))
    try:
        conn.execute("SET threads=1")
        conn.execute("""CREATE TABLE episodes (
            episode_id VARCHAR PRIMARY KEY, suite VARCHAR, task_prompt VARCHAR, num_frames INTEGER,
            has_video BOOLEAN, video_path VARCHAR, time_base_note VARCHAR)""")
        conn.execute("BEGIN TRANSACTION")
        conn.executemany("INSERT INTO episodes VALUES (?,?,?,?,?,?,?)", sorted(episode_rows))
        conn.execute("COMMIT")
        # 先按轨迹与步号紧凑写入帧表，再从同一批数值计算包围盒和运动极值。
        layout = "{" + ", ".join(f"'{name}':'{dtype}'" for name, dtype in COLUMNS.items()) + "}"
        conn.execute(f"""CREATE TABLE frames AS SELECT * FROM read_csv(
            ?, header=false, auto_detect=false, delim=',', quote='"', escape='"',
            columns={layout}, nullstr='') ORDER BY episode_id, step""", [str(frame_csv)])
        conn.execute("""CREATE TABLE traj_index AS
            SELECT e.episode_id, e.suite, e.task_prompt,
                min(ee_x) AS min_x, max(ee_x) AS max_x, min(ee_y) AS min_y, max(ee_y) AS max_y,
                min(ee_z) AS min_z, max(ee_z) AS max_z, max(step_disp) AS max_step_disp,
                max(jerk_step) AS max_jerk_step
            FROM frames f JOIN episodes e USING (episode_id)
            GROUP BY e.episode_id, e.suite, e.task_prompt ORDER BY e.episode_id""")
        conn.execute("CHECKPOINT")
    finally:
        conn.close()


def file_sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def link_catalog_entries(data):
    # 固定入口都指向 current，因此报告和数据库随同一次发布一起切换。
    for name in ("safetraj.duckdb", "calibration.json"):
        target = data / name
        destination = Path("current") / name
        if target.is_symlink() and target.readlink() == destination:
            continue
        if target.exists() or target.is_symlink():
            raise FileExistsError(f"Refusing to replace an unmanaged catalog entry: {target}")
        target.symlink_to(destination)


def build(args, data):
    wall_start, cpu_start = time.perf_counter(), cpu_seconds()
    # args 指定输入和每套件数量；data 容纳临时构建、按内容命名的视频和各版数据库。
    generation = uuid4().hex
    video_limit = args.video_per_suite
    limit = None if args.all else args.per_suite
    media = data / "videos"
    releases = data / "releases"
    media.mkdir(exist_ok=True)
    releases.mkdir(exist_ok=True)
    ffmpeg = ffmpeg_path() if video_limit != 0 else None
    metrics, episode_rows = [], []
    with tempfile.TemporaryDirectory(prefix=".ingest-", dir=data) as temporary:
        staging = Path(temporary)
        files = staging / "catalog"
        files.mkdir()
        frame_csv = staging / "frames.csv"
        with frame_csv.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            for suite in SUITES:
                for number, (key, episode) in enumerate(read_episodes(args.source_root, suite, limit)):
                    states = episode.states()
                    n = len(states)
                    if not n:
                        raise ValueError(f"Empty state array: {key}")
                    writer.writerows(frame_rows(key, states))
                    has_video = video_limit is None or number < video_limit
                    metric = dict(episode_id=key, suite=suite, num_frames=n, video_path=None,
                                  video_bytes=0, duration_s=None, bitrate_kbps=None,
                                  encode_wall_s=0.0, encode_cpu_s=0.0)
                    if has_video:
                        temp_video = staging / "encoding.mp4"
                        elapsed, cpu = encode(episode, temp_video, n, ffmpeg)
                        size = temp_video.stat().st_size
                        target = media / (file_sha256(temp_video) + ".mp4")
                        if not target.exists():
                            temp_video.replace(target)
                        else:
                            temp_video.unlink()
                        duration = n / FPS
                        metric.update(video_path=str(target.relative_to(data)), video_bytes=size,
                                      duration_s=duration, bitrate_kbps=size * 8 / duration / 1000,
                                      encode_wall_s=elapsed, encode_cpu_s=cpu)
                    metrics.append(metric)
                    episode_rows.append((key, suite, episode.task_prompt(), n, has_video,
                                         metric["video_path"], TIME_BASE))
        database = files / "safetraj.duckdb"
        build_database(database, frame_csv, episode_rows)
        # 各版数据库通过相对链接共享视频；从固定入口或版本目录打开都能找到媒体。
        (files / "videos").symlink_to("../../videos", target_is_directory=True)
        videos = [m for m in metrics if m["video_path"]]
        totals = dict(episodes=len(metrics), frames=sum(m["num_frames"] for m in metrics),
                      video_episodes=len(videos), video_frames=sum(m["num_frames"] for m in videos),
                      video_bytes=sum(m["video_bytes"] for m in videos), database_bytes=database.stat().st_size,
                      encode_wall_s=sum(m["encode_wall_s"] for m in videos),
                      encode_cpu_s=sum(m["encode_cpu_s"] for m in videos),
                      wall_s=time.perf_counter() - wall_start, cpu_s=cpu_seconds() - cpu_start)
        report = dict(generation=generation, created_at=datetime.now(timezone.utc).isoformat(),
                      source_root=str(args.source_root), suite_order=SUITES,
                      per_suite=limit, video_per_suite=video_limit, fps=FPS,
                      codec="libx264 veryfast, 560k ABR, GOP 10, yuv420p, faststart",
                      cpu_definition="process plus waited-for children, user plus system",
                      totals_time_scope="Open source through database checkpoint and close; excludes report publication",
                      totals=totals, episodes=metrics)
        (files / "calibration.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        link_catalog_entries(data)
        files.rename(releases / generation)
        switch = staging / "current"
        switch.symlink_to(Path("releases") / generation, target_is_directory=True)
        # 版本目录齐备后原子切换 current；读取方不会看到只写了一部分的帧表。
        switch.replace(data / "current")
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--per-suite", type=int, default=2, help="First N stored episodes per suite")
    scope.add_argument("--all", action="store_true", help="Read every stored episode")
    parser.add_argument("--video-per-suite", type=int, help="Encode only the first N selected per suite")
    add_rlds_argument(parser)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    args = parser.parse_args()
    if args.per_suite < 1 or (args.video_per_suite is not None and args.video_per_suite < 0):
        parser.error("--per-suite must be positive and --video-per-suite must be nonnegative")
    data = args.data_dir.resolve()
    data.mkdir(parents=True, exist_ok=True)
    with (data / ".ingest.lock").open("a", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.exit(1, "Another ingest is building this catalog\n")
        result = build(args, data)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
