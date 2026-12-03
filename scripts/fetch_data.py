#!/usr/bin/env python3
"""Install the release matching this checkout, via HTTPS or an offline ZIP."""
import argparse
from contextlib import contextmanager
import http.client
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from uuid import uuid4
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from safetraj.release_io import inventory,read_json,safe_name,sha256_file,verify_directory


@contextmanager
def install_lock(path):
    with path.open("a+b") as file:
        if os.name=="nt":
            import msvcrt
            if not file.tell():file.write(b"0");file.flush()
            file.seek(0)
            for i in range(180):
                try:msvcrt.locking(file.fileno(),msvcrt.LK_NBLCK,1);break
                except OSError:
                    if i==179:raise
                    time.sleep(1)
        else:
            import fcntl
            fcntl.flock(file,fcntl.LOCK_EX)
        try:yield
        finally:
            if os.name=="nt":
                file.seek(0);msvcrt.locking(file.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(file,fcntl.LOCK_UN)


def verify_installed(path, cfg):
    report = verify_directory(path, cfg)
    count = len(inventory(report)) + 1  # Include build_report.json itself.
    total = report["bytes"]["total"]
    if ("file_count" in cfg and count != cfg["file_count"]) or total != cfg["unpacked_bytes"]:
        raise ValueError(f"Unexpected file inventory: {count} files, {total} bytes")
    return count, total


def matches(path, cfg):
    try:
        verify_installed(path, cfg)
        return True
    except (OSError, ValueError, KeyError):
        return False


def release_url(cfg):
    override=os.environ.get("SAFETRAJ_DATA_URL")
    if override:return override
    repository=cfg["repository"]
    try:
        row=subprocess.run(["git","remote","get-url","origin"],cwd=ROOT,capture_output=True,
                           encoding="utf-8",errors="replace",check=True,timeout=4).stdout.strip().rstrip("/")
        match=re.search(r"(?:@|//)github\.com[:/]([\w.-]+/[\w.-]+)$",row,re.I)
        if match:repository=match[1].removesuffix(".git")
    except (OSError,subprocess.SubprocessError):pass
    return cfg["url_template"].format(**{**cfg,"repository":repository})


def download(url,part,cfg):
    if not url.startswith(("http://","https://")):raise ValueError("Expected an HTTP(S) release URL")
    total=cfg["archive_bytes"]
    for attempt in range(4):
        offset=part.stat().st_size if part.exists() else 0
        if offset==total and sha256_file(part)==cfg["archive_sha256"]:return
        if offset>=total:part.unlink(missing_ok=True);offset=0
        req=urllib.request.Request(url,headers={"Range":f"bytes={offset}-"} if offset else {})
        try:
            with urllib.request.urlopen(req,timeout=40) as response:
                if response.status==206:
                    content=response.headers.get("Content-Range","")
                    if not re.fullmatch(rf"bytes {offset}-\d+/{total}",content):
                        part.unlink(missing_ok=True);raise OSError("Unexpected Content-Range")
                elif response.status==200:offset=0
                else:raise OSError(f"Unexpected HTTP {response.status}")
                with part.open("ab" if offset else "wb") as dest:
                    done=offset;last=-1
                    while block:=response.read(1024*1024):
                        done+=len(block)
                        if done>total:raise ValueError("Archive exceeds expected length")
                        dest.write(block)
                        bucket=20*done//total
                        if bucket!=last:
                            print(f"\r[{'#'*bucket}{'.'*(20-bucket)}] {100*done/total:5.1f}%",end="",flush=True);last=bucket
            print()
            if part.stat().st_size!=total:raise OSError("Interrupted download")
            if sha256_file(part)!=cfg["archive_sha256"]:
                part.unlink(missing_ok=True);raise OSError("Downloaded SHA-256 mismatch")
            return
        except urllib.error.HTTPError as exc:
            if exc.code==416:part.unlink(missing_ok=True)
            elif 400<=exc.code<500 and exc.code not in (408,429):raise
            if attempt==3:raise
        except (OSError,http.client.HTTPException):
            if attempt==3:raise
        time.sleep(2**attempt)


def verify_archive(archive,cfg):
    if archive.stat().st_size!=cfg["archive_bytes"] or sha256_file(archive)!=cfg["archive_sha256"]:
        raise ValueError("Archive length or SHA-256 does not match the release descriptor")


def unpack(archive,stage,cfg):
    verify_archive(archive,cfg)
    with zipfile.ZipFile(archive) as z:
        items=z.infolist();names=[safe_name(i.filename) for i in items]
        if len(names)!=len(set(n.casefold() for n in names)):raise ValueError("Duplicate archive path")
        if sum(i.file_size for i in items)!=cfg["unpacked_bytes"] or cfg["unpacked_bytes"]>=300000000:
            raise ValueError("Invalid unpacked release size")
        for item,name in zip(items,names):
            if item.is_dir() or stat.S_IFMT(item.external_attr>>16) not in (0,stat.S_IFREG):
                raise ValueError(f"Expected an ordinary file: {name}")
            dest=stage/name;dest.parent.mkdir(parents=True,exist_ok=True)
            with z.open(item) as src,dest.open("xb") as out:shutil.copyfileobj(src,out,1024*1024)
    verify_installed(stage,cfg)


def install(stage,data,cfg):
    current=data/"current"
    if current.is_symlink():
        releases=data/"releases";releases.mkdir(exist_ok=True)
        dest=releases/cfg["release_id"]
        if dest.exists():verify_directory(dest,cfg)
        else:stage.rename(dest)
        link=data/(".new-current-"+uuid4().hex)
        try:
            link.symlink_to(dest.relative_to(data),target_is_directory=True);link.replace(current)
        finally:link.unlink(missing_ok=True)
        return
    # Windows ordinary directories: prepare the entire tree on the same volume. The
    # rollback directory doubles as a crash journal and remains readable during the switch.
    prior=data/".previous-current"
    for existing in (prior,current):
        if existing.exists() and (not existing.is_dir() or (any(existing.iterdir()) and not (existing/"build_report.json").is_file())):
            raise ValueError(f"Refusing to replace an unmanaged directory: {existing}")
    if prior.exists():
        if not current.exists():prior.rename(current)
        else:shutil.rmtree(prior)
    if current.exists():current.rename(prior)
    try:stage.rename(current)
    except BaseException:
        if prior.exists() and not current.exists():prior.rename(current)
        raise
    if prior.exists():shutil.rmtree(prior)


def fetch(data,cfg,archive=None,*,download_url=None):
    def ready():
        if not matches(data/"current",cfg):
            return False
        if archive is not None:
            verify_archive(archive,cfg)
        return True
    if ready():return "ready"
    data.mkdir(parents=True,exist_ok=True)
    with install_lock(data/".install.lock"):
        if ready():return "ready"
        for key in ("release_id","archive_name"):
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*",cfg[key]):raise ValueError("Invalid release identifier")
        part=data/("."+cfg["archive_name"]+".part")
        if archive is None:download(download_url or release_url(cfg),part,cfg)
        with tempfile.TemporaryDirectory(prefix=".install-",dir=data) as tmp:
            stage=Path(tmp)/"release";stage.mkdir()
            unpack(archive or part,stage,cfg);install(stage,data,cfg)
        if archive is None:part.unlink(missing_ok=True)
    return "installed"


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir",type=Path,default=os.environ.get("SAFETRAJ_DATA_DIR",ROOT/"data"))
    parser.add_argument("--config",type=Path,default=ROOT/"data_release.json")
    parser.add_argument("--local-zip",type=Path)
    args=parser.parse_args()
    try:print("Data:",fetch(args.data_dir.resolve(),read_json(args.config),args.local_zip))
    except (OSError,ValueError,zipfile.BadZipFile) as exc:
        sys.exit(f"Data setup failed: {exc}. An offline archive can be installed with --local-zip PATH.")
