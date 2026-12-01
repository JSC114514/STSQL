"""Check both query plans against a direct frame-level oracle and the recorded Spatial case."""
import argparse
import json
import math
import os
import struct
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from urllib.parse import quote

import duckdb
import httpx

ROOT = Path(__file__).resolve().parents[1]
BASE_ID = "spatial/1.0.0/train/libero_spatial-train.tfrecord-00000-of-00016/0"

def iso_boxes(path):
    boxes = []
    with path.open("rb") as stream:
        length = path.stat().st_size
        while stream.tell() < length:
            start = stream.tell()
            size, name = struct.unpack(">I4s", stream.read(8))
            if size == 1:
                size = struct.unpack(">Q",stream.read(8))[0]
            if size == 0:
                size = length - start
            assert size >= 8 and start + size <= length
            boxes.append(name.decode("ascii"))
            stream.seek(start + size)
    return boxes

def read_media(path, expected):
    import imageio_ffmpeg
    ffmpeg = os.getenv("FFMPEG") or imageio_ffmpeg.get_ffmpeg_exe()
    result = subprocess.run([ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "info",
        "-threads", "1", "-i", str(path), "-map", "0:v:0", "-an", "-f", "framemd5", "-"],
        capture_output=True, text=True, check=True)
    frame_count = sum(bool(s.strip()) and not s.startswith("#") for s in result.stdout.splitlines())
    assert frame_count == expected and "Video: h264" in result.stderr
    assert "512x256" in result.stderr and "yuv420p" in result.stderr and "20 fps" in result.stderr
    boxes = iso_boxes(path)
    assert boxes.index("moov") < boxes.index("mdat")
    return frame_count

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url",default="http://127.0.0.1:8000")
    parser.add_argument("--out",type=Path)
    parser.add_argument("--calibration",action="store_true",help="Additionally verify the eight source videos and the calibration schema")
    args = parser.parse_args()
    dbpath = Path(os.environ.get("SAFETRAJ_DB",ROOT/"data/safetraj.duckdb"))
    http = httpx.Client(base_url=args.url,timeout=60,trust_env=False)
    meta = http.get("/api/meta").raise_for_status().json()
    raw = duckdb.connect(str(dbpath),read_only=True)
    rows = raw.execute("SELECT episode_id,suite,task_prompt,num_frames,has_video,video_path FROM episodes ORDER BY episode_id").fetchall()
    counts = dict(Counter(r[1] for r in rows))
    assert len(rows) == meta["total_episodes"]
    sources = {}
    for eid,suite,prompt,n,_,_ in rows:
        frames = raw.execute("SELECT step,ee_x,ee_y,ee_z,step_disp,jerk_step,finger_l,finger_r,gripper_open FROM frames WHERE episode_id=? ORDER BY step",[eid]).fetchall()
        assert n == len(frames)
        for idx,(step,x,y,z,disp,jerk,left,right,opening) in enumerate(frames):
            assert idx == step and math.isclose(left-right,opening,abs_tol=1e-7)
            if idx: assert math.isclose(disp,math.dist((x,y,z),frames[idx-1][1:4]),rel_tol=2e-6,abs_tol=1e-9)
            else: assert disp is None
            if idx < 3: assert jerk is None
            else:
                d3 = [frames[idx][j] - 3*frames[idx-1][j] + 3*frames[idx-2][j] - frames[idx-3][j] for j in (1,2,3)]
                assert math.isclose(jerk, math.hypot(*d3), rel_tol=2e-6, abs_tol=1e-8)
        sources[eid] = (suite,prompt,frames)
    def expanded(hits):
        return {(row["episode_id"],i) for row in hits for start,end in row["intervals"] for i in range(start,end+1)}
    def run(rule):
        xmin,xmax,ymin,ymax,zmin,zmax = rule["zone"]
        expected = set()
        for eid,(suite,prompt,frames) in sources.items():
            if suite != rule["suite"] or (rule.get("task_prompt") is not None and prompt != rule["task_prompt"]): continue
            for i,x,y,z,d,*_ in frames:
                if d is not None and xmin<=x<=xmax and ymin<=y<=ymax and zmin<=z<=zmax and d > rule["min_step_disp"]: expected.add((eid,i))
        result=[]
        for mode in (False,True):
            res=http.post("/api/query",json={**rule,"use_pruning":mode}).raise_for_status().json()
            assert expanded(res["hits"]) == expected
            assert 0 <= res["hit_episodes"] <= res["candidate_episodes"] <= res["eligible_episodes"]
            result.append(res)
        assert result[0]["hits"] == result[1]["hits"]
        return result
    preset = meta["preset"]["rule"]
    a,b=run(preset)
    classic=next(row for row in b["hits"] if row["episode_id"]==BASE_ID)
    assert classic["intervals"] == [[20,26]] and classic["hit_frames"] == 7
    tested=1
    for scene in meta["scenes"]:
        rule=dict(suite=scene["suite"],task_prompt=scene["task_prompt"],zone=scene["bounds"],min_step_disp=0)
        run(rule)
        run({**rule,"min_step_disp":scene["max_step_disp"] or 0})
        run({**rule,"task_prompt":None,"zone":[90,91,90,91,90,91]})
        tested+=3
    clip = http.get("/api/episode/"+quote(BASE_ID,safe="/")).raise_for_status().json()
    assert len(clip["frames"])==110 and clip["episode_id"]==BASE_ID
    range_result=http.get(clip["video_url"],headers={"Range":"bytes=0-31"})
    assert range_result.status_code==206 and len(range_result.content)==32
    keep_id=next(row[0] for row in rows if row[0]!=BASE_ID)
    manifest=http.post("/api/export",json={"rule":preset,"keep":[keep_id],"exclude":[BASE_ID]}).raise_for_status()
    assert "attachment" in manifest.headers["content-disposition"]
    content=manifest.json()
    assert BASE_ID in content["exclude"] and keep_id in content["keep"]
    assert content["counts"]["remaining"]==len(rows)-1
    assert http.post("/api/export",json={"rule":preset,"keep":[BASE_ID],"exclude":[BASE_ID]}).status_code in (400,422)
    decoded={}
    if args.calibration:
        assert counts=={"spatial":2,"object":2,"goal":2,"10":2}
        for eid,_,_,n,has,path in rows:
            assert has
            decoded[eid]=read_media(dbpath.parent/path,n)
    recorded=dict(episodes=len(rows),suite_counts=counts,frames=sum(row[3] for row in rows),rule_cases=tested,
        classic_episode=BASE_ID,classic_intervals=classic["intervals"],classic_hit_frames=classic["hit_frames"],
        plan_a={k:a[k] for k in ("eligible_episodes","candidate_episodes","hit_episodes","query_ms")},
        plan_b={k:b[k] for k in ("eligible_episodes","candidate_episodes","hit_episodes","query_ms")},
        difference_a_minus_b=0,difference_b_minus_a=0,media_http_range=range_result.status_code,
        decoded_video_frames=decoded,manifest_remaining=content["counts"]["remaining"])
    if args.out: args.out.write_text(json.dumps(recorded,ensure_ascii=False,indent=2)+"\n", encoding="utf-8")
    print(json.dumps(recorded,ensure_ascii=False))
    raw.close()
    http.close()

if __name__=="__main__":
    main()
