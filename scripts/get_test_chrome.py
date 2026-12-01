"""Download the matching official Chrome for Testing for optional Linux browser acceptance."""
import hashlib
import os
from pathlib import Path
import shutil
import sys
import tempfile
import urllib.request
import zipfile

VERSION="140.0.7339.16"
SIZE=176652297
ETAG="fb1a6f12eaefc7c40c10b5afb18dfced"
URL=f"https://storage.googleapis.com/chrome-for-testing-public/{VERSION}/linux64/chrome-linux64.zip"


def get(cache):
    install=cache/("chrome-for-testing-"+VERSION)
    binary=install/"chrome-linux64/chrome"
    if binary.is_file() and (install/"archive.md5").is_file() and (install/"archive.md5").read_text(encoding="utf-8").strip()==ETAG:
        return binary
    cache.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=cache) as name:
        temp=Path(name);zip_path=temp/"chrome.zip";md5=hashlib.md5()
        with urllib.request.urlopen(URL,timeout=60) as response,zip_path.open("xb") as out:
            while block:=response.read(2**20):out.write(block);md5.update(block)
        if zip_path.stat().st_size!=SIZE or md5.hexdigest()!=ETAG:raise ValueError("Chrome distribution digest mismatch")
        stage=temp/"installation";stage.mkdir()
        with zipfile.ZipFile(zip_path) as z:
            for member in z.infolist():
                dst=(stage/member.filename).resolve()
                if not dst.is_relative_to(stage.resolve()):raise ValueError("Invalid browser archive path")
                if member.is_dir():continue
                dst.parent.mkdir(exist_ok=True,parents=True)
                with z.open(member) as src,dst.open("xb") as out:shutil.copyfileobj(src,out,2**20)
                if member.external_attr>>16 & 0o111:dst.chmod(0o755)
        (stage/"archive.md5").write_text(ETAG+"\n",encoding="utf-8");stage.rename(install)
    return binary


if __name__=="__main__":print(get(Path(sys.argv[1]).resolve()))
