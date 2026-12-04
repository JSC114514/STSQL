"""Portable release inventory and file validation. Uses only Python's standard library."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def project_path(variable, default):
    """Expand a configured path relative to the checkout, independent of the caller's cwd."""
    return PROJECT_ROOT / Path(os.environ.get(variable, default)).expanduser()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def sha256_file(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as source:
        for block in iter(lambda:source.read(1024*1024),b""):
            h.update(block)
    return h.hexdigest()


def safe_name(name):
    path=PurePosixPath(name)
    if not name or not path.parts or path.is_absolute() or str(path)!=name or any(p in (".","..") for p in path.parts) or "\\" in name or ":" in name:
        raise ValueError(f"Invalid release path {name!r}")
    return name


def inventory(report):
    files={"safetraj.duckdb":(report["bytes"]["database"],report["database_sha256"])}
    def add(name,size,sha):
        key=safe_name(name)
        if key in files and files[key]!=(size,sha):raise ValueError(f"Conflicting inventory for {key}")
        files[key]=(size,sha)
    for item in report["scenes"]+report["media"]:
        add(item["path"],item["bytes"],item["sha256"])
        if "layout_path" in item:add(item["layout_path"],item["layout_bytes"],item["layout_sha256"])
    if "robot" in report:
        for key in ("model","kinematics"):
            item=report["robot"][key];add(item["path"],item["bytes"],item["sha256"])
    return files


def verify_directory(root,config=None):
    root=Path(root).resolve(strict=True)
    report_path=root/"build_report.json"
    report=read_json(report_path)
    if config and (report["inventory_sha256"]!=config["inventory_sha256"] or
                   sha256_file(report_path)!=config["build_report_sha256"]):
        raise ValueError("Release metadata does not match data_release.json")
    files=inventory(report)
    files["build_report.json"]=(report["bytes"]["build_report"],sha256_file(report_path))
    if set(files)!={p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}:
        raise ValueError("The release has missing or unlisted files")
    for name,(size,checksum) in files.items():
        path=root/name
        if not path.resolve(strict=True).is_relative_to(root) or path.stat().st_size!=size or sha256_file(path)!=checksum:
            raise ValueError(f"Release validation failed for {name}")
    total=sum(size for size,_ in files.values())
    if total!=report["bytes"]["total"] or total>=300000000:raise ValueError(f"Unexpected release size {total}")
    return report


def current_root(data):
    data=Path(data)
    current=data/"current"
    if (current/"safetraj.duckdb").is_file():return current
    prior=data/".previous-current"
    if (prior/"safetraj.duckdb").is_file():return prior
    return data
