"""Publish measured files after verifying the replay and its protected inputs."""
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import NamedTemporaryFile

from stage3_report import render

ROOT=Path(__file__).resolve().parents[1]
BENCH=ROOT/"benchmarks"
BASE=Path(os.environ.get("SAFETRAJ_STAGE3_BASELINE",BENCH/"baselines/stage3"))


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def copy_atomic(src,dest):
    with src.open("rb") as stream,NamedTemporaryFile(dir=dest.parent,delete=False) as tmp:
        shutil.copyfileobj(stream,tmp)
    p=Path(tmp.name)
    shutil.copymode(src,p)
    p.replace(dest)


def compare_protected():
    for name,digest in read(BASE/"unchanged_files.json").items():
        assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,name


def publish(work):
    compare_protected()
    results=read(work/"stage3_results.json")
    assert results["status"]=="passed" and results["production_check"]["before"]==results["production_check"]["after"]
    assert results["stage1_correctness"]["all_tasks"]==80 and results["stage1_correctness"]["reran_all_tasks"]
    assert len(results["hot"])==152 and len(results["http"])==14 and len(results["paired_http"])==7 and len(results["scoped"])==24
    assert (work/"workload.json").read_bytes()==(BASE/"workload.json").read_bytes()
    for name,count in (("hot_raw",4560),("http_raw",420),("cold_raw",48),("scope_raw",720),("http_before_after_raw",210)):
        with (work/(name+".csv")).open(encoding="utf-8") as f:
            assert sum(1 for _ in csv.DictReader(f))==count,name
    report=work/"04_stage3_benchmarks.md"
    render(work,destination=report)
    for name in ("profiles","measurements"):
        dest=BENCH/name
        if not dest.is_symlink():
            if dest.exists():
                saved=BASE/name
                if saved.exists(): raise RuntimeError(f"Unexpected existing backup: {saved}")
                dest.rename(saved)
        pending=BENCH/("."+name+".new")
        if pending.is_symlink(): pending.unlink()
        pending.symlink_to(os.path.relpath(work/name,BENCH),target_is_directory=True)
        pending.replace(dest)
    for src in sorted(work.glob("*.csv")):
        copy_atomic(src,BENCH/src.name)
    for name in ("correctness.json","production_correctness_80.json","figure_checks.json"):
        sub="figures" if name.startswith("figure") else ""
        copy_atomic(work/sub/name,BENCH/sub/name)
    for suffix in ("pdf","svg","png"):
        name="fig1_scalability_latency."+suffix
        copy_atomic(work/"figures"/name,BENCH/"figures"/name)
    copy_atomic(report,ROOT/"docs"/report.name)
    copy_atomic(work/"stage3_results.json",BENCH/"stage3_results.json")
    compare_protected()
    print("Certified catalogue, task, HTTP and Figure 1 outputs published.",flush=True)


if __name__=="__main__":
    publish(Path(sys.argv[1]).resolve())
