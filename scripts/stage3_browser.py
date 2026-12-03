"""Production entry point and stage-2 regression in clean CPU Chromium sessions."""
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from verify_stage1 import browser_entry,http_service
from check_stage2 import run_stage2
from run_stage3_benchmarks import dump,release_mark


if __name__=="__main__":
    data=ROOT/"data"
    _,before=release_mark((data/"safetraj.duckdb").resolve().parent)
    with TemporaryDirectory() as temp:
        scratch=Path(temp)
        with http_service(data,scratch) as client:
            url=str(client.base_url)
            zh=ROOT/"logs/stage3-zh-regression"
            en=ROOT/"logs/stage3-screenshots-en"
            # Each browser context has a fresh review collection; the service uses a temporary ledger.
            run_stage2(url,zh,"zh")
            classic=browser_entry(url,scratch)
            run_stage2(url,en,"en")
    _,after=release_mark((data/"safetraj.duckdb").resolve().parent)
    assert after==before
    dump(en/"release-check.json",dict(before=before,after=after,classic=classic,job=os.getenv("SAFETRAJ_RUN_ID")))
