"""Promote only a fully checked candidate; the previous release remains available for rollback."""
import argparse
import json
import os
from pathlib import Path
import shutil
from tempfile import NamedTemporaryFile

from verify_stage1 import ROOT
from safetraj.build_production import publish,verify_release
from safetraj.release_io import read_json,sha256_file,verify_directory


def copy_atomic(src,dest):
    if dest.exists() and sha256_file(src)==sha256_file(dest):return
    dest.parent.mkdir(parents=True,exist_ok=True)
    with src.open("rb") as source,NamedTemporaryFile(dir=dest.parent,delete=False) as target:
        shutil.copyfileobj(source,target)
    tmp=Path(target.name);shutil.copymode(src,tmp);tmp.replace(dest)


def promote(a):
    candidate=a.release.resolve(strict=True)
    work=a.work.resolve()
    data=(ROOT/"data").resolve()
    cfg=read_json(work/"data_release.json")
    report=verify_release(candidate)
    qa=read_json(work/"deploy.json");ui=read_json(a.screens/"browser.json")
    assert candidate.parent==data/"releases" and candidate.name==cfg["release_id"]==qa["release_id"]
    assert report["inventory_sha256"]==cfg["inventory_sha256"]==qa["inventory_sha256"]==ui["inventory_sha256"]
    assert qa["status"]==ui["status"]=="passed" and len(qa["full_matrix"])==80 and not ui["errors"]
    assert set(ui["screenshots"]) >= {"en_01_default_workbench.png","en_02_multi_zone_review.png",
            "en_03_unknown_sql_drawer.png","en_04_numeric_virtual_clock.png","en_05_gripper_zone_entry.png","zh_01_panda_workbench.png"}
    verify_directory(candidate,cfg)
    assert sha256_file(ROOT/"dist_release"/cfg["archive_name"])==cfg["archive_sha256"]
    dist=work/"frontend/dist";target=ROOT/"frontend/dist"
    for file in sorted((dist/"assets").glob("*")):copy_atomic(file,target/"assets"/file.name)
    copy_atomic(dist/"index.html",target/"index.html")
    publish(data,candidate,report)
    copy_atomic(work/"data_release.json",ROOT/"data_release.json")
    assert (data/"current").resolve()==candidate
    assert sha256_file(data/"scenes/robot/panda_arm.glb")==report["robot"]["model"]["sha256"]
    print("Published",cfg["release_id"],cfg["unpacked_bytes"],cfg["archive_sha256"])


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for key in ("release","work","screens"):p.add_argument("--"+key,type=Path,required=True)
    promote(p.parse_args())
