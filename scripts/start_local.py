"""One checkout-local bootstrap and single-port server for Windows, Linux and macOS."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from fetch_data import install_lock


def setup_environment():
    if sys.version_info<(3,10):raise SystemExit("SafeTraj-SQL requires Python 3.10 or later.")
    cache=ROOT/".cache"
    for key,folder in (("PIP_CACHE_DIR","pip"),("TMPDIR","tmp"),("TEMP","tmp"),("TMP","tmp")):
        loc=cache/folder;loc.mkdir(exist_ok=True,parents=True);os.environ[key]=str(loc)
    os.environ.setdefault("SAFETRAJ_CURATION_DB",str(ROOT/"var/curation.sqlite3"))
    os.environ["PYTHONUTF8"]="1"


def bootstrap(args):
    venv=ROOT/".venv"
    python=venv/("Scripts/python.exe" if os.name=="nt" else "bin/python")
    with install_lock(ROOT/".cache/bootstrap.lock"):
        if not python.is_file():
            subprocess.run([sys.executable,"-m","venv",str(venv)],check=True)
        requirements=ROOT/"requirements-demo.txt"; digest=hashlib.sha256(requirements.read_bytes()).hexdigest()
        stamp=venv/".safetraj-requirements.sha256"
        if not stamp.is_file() or stamp.read_text(encoding="utf-8").strip()!=digest:
            pinned=[r.split("==",1) for r in requirements.read_text(encoding="utf-8").splitlines() if r and not r.startswith("#")]
            code="import importlib.metadata as m,sys;sys.exit(not all(m.version(k)==v for k,v in "+repr(pinned)+"))"
            result=subprocess.run([str(python),"-c",code],stderr=subprocess.DEVNULL)
            if result.returncode:
                subprocess.run([str(python),"-m","pip","--disable-pip-version-check","install","-r",str(requirements)],check=True)
            stamp.write_text(digest+"\n",encoding="utf-8")
    cmd=[str(python),str(ROOT/"run_demo.py"),*args]
    if os.name!="nt":os.execv(str(python),cmd)
    return subprocess.call(cmd)


def main():
    args = sys.argv[1:]
    if "--serve" in args:
        from run_demo import main as run
        args.remove("--serve")
        return run(["--next-port", *args])
    if "--help" in args or "-h" in args or "--check-only" in args:
        from run_demo import main as run
        return run(args)
    setup_environment()
    if os.name == "nt" and "--open" not in args and "--no-browser" not in args:
        args = ["--open", *args]
    return bootstrap(args)


if __name__=="__main__":
    try:sys.exit(main())
    except (OSError,ValueError,subprocess.CalledProcessError) as exc:sys.exit("Startup failed: "+str(exc))
