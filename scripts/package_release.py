#!/usr/bin/env python3
"""Create a deterministic, link-free GitHub Release ZIP and its matching small Git descriptor."""
import argparse
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from safetraj.release_io import sha256_file,verify_directory,inventory


def atomic_json(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile("w",encoding="utf-8",dir=path.parent,delete=False) as tmp:
        tmp.write(json.dumps(data,indent=2,ensure_ascii=False)+"\n")
    os.replace(tmp.name,path)


def package(source,out,metadata,repository,*,portable=False):
    source=source.resolve(strict=True);report=verify_directory(source)
    ident=report.get("release_id") or "stage1-"+report["inventory_sha256"][:24]
    name="safetraj-sql-demo-data-v1.zip" if portable else "safetraj-data-"+ident+".zip"
    members=sorted([*inventory(report),"build_report.json"])
    if portable and (len(members),report["bytes"]["total"]) != (384,298995108):
        raise ValueError("Unexpected frozen demo inventory")
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as d:
        temp=Path(d)/name
        with zipfile.ZipFile(temp,"x",allowZip64=False) as z:
            for member in members:
                info=zipfile.ZipInfo(member,date_time=(2020,1,1,0,0,0))
                info.create_system=3;info.external_attr=(stat.S_IFREG|0o644)<<16
                info.compress_type=zipfile.ZIP_STORED if member.endswith((".mp4",".glb")) else zipfile.ZIP_DEFLATED
                with (source/member).open("rb") as src,z.open(info,"w") as dest:
                    import shutil
                    shutil.copyfileobj(src,dest,length=1024*1024)
        with zipfile.ZipFile(temp) as z:
            if z.namelist()!=members or z.testzip() or any(not stat.S_ISREG(i.external_attr>>16) for i in z.infolist()):
                raise ValueError("Archive member validation failed")
        sha=sha256_file(temp)
        path=out/name
        if path.exists() and sha256_file(path)!=sha:raise ValueError("A different archive already exists for this release ID")
        if not path.exists():temp.replace(path)
    sums = out / ("SHA256SUMS.txt" if portable else name + ".sha256")
    note = (
        "# The ZIP contains 384 files, totaling 298995108 uncompressed bytes.\n"
        "# The SHA-256 of build_report.json is pinned in the repository data_release.json.\n"
        "# After installation, python run_demo.py --check-only verifies every member.\n"
    ) if portable else ""
    sums.write_text(f"{sha}  {name}\n" + note, encoding="utf-8")
    config=dict(version=report["schema_version"],release_id=ident,release_tag="data-"+ident,
                repository=repository,archive_name=name,archive_sha256=sha,archive_bytes=path.stat().st_size,
                inventory_sha256=report["inventory_sha256"],build_report_sha256=sha256_file(source/"build_report.json"),
                unpacked_bytes=report["bytes"]["total"],url_template="https://github.com/{repository}/releases/download/{release_tag}/{archive_name}")
    if portable:
        config.update(release_tag="demo-data-v1", file_count=len(members))
    atomic_json(metadata,config)
    return config


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path,default=ROOT/"data/current");p.add_argument("--out",type=Path,default=ROOT/"dist_release")
    p.add_argument("--metadata",type=Path,default=ROOT/"data_release.json")
    p.add_argument("--repository",default="JSC114514/SafeTraj-SQL")
    p.add_argument("--portable", action="store_true", help="Build the Stage 4 GitHub data asset.")
    a=p.parse_args();print(json.dumps(package(a.source,a.out,a.metadata,a.repository,portable=a.portable),indent=2))
