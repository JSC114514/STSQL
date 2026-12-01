"""One checkout-local bootstrap and single-port server for Windows, Linux and macOS."""
import argparse
import hashlib
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from fetch_data import fetch,install_lock
from safetraj.release_io import read_json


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
        requirements=ROOT/"requirements.txt"; digest=hashlib.sha256(requirements.read_bytes()).hexdigest()
        stamp=venv/".safetraj-requirements.sha256"
        if not stamp.is_file() or stamp.read_text(encoding="utf-8").strip()!=digest:
            pinned=[r.split("==",1) for r in requirements.read_text(encoding="utf-8").splitlines() if r and not r.startswith("#")]
            code="import importlib.metadata as m,sys;sys.exit(not all(m.version(k)==v for k,v in "+repr(pinned)+"))"
            result=subprocess.run([str(python),"-c",code],stderr=subprocess.DEVNULL)
            if result.returncode:
                subprocess.run([str(python),"-m","pip","--disable-pip-version-check","install","-r",str(requirements)],check=True)
            stamp.write_text(digest+"\n",encoding="utf-8")
    cmd=[str(python),str(Path(__file__).resolve()),"--serve",*args]
    if os.name!="nt":os.execv(str(python),cmd)
    return subprocess.call(cmd)


def serve(options):
    if "SAFETRAJ_DB" not in os.environ:
        data=Path(os.environ.get("SAFETRAJ_DATA_DIR",ROOT/"data"))
        config=Path(os.environ.get("SAFETRAJ_RELEASE_CONFIG",ROOT/"data_release.json"))
        print("Data:",fetch(data,read_json(config),options.local_zip),flush=True)
    from uvicorn import Config,Server
    host=os.environ.get("SAFETRAJ_HOST","127.0.0.1")
    if not 0<=options.port<=65535:raise ValueError("PORT must be between 0 and 65535")
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as listener:
        if os.name=="nt":listener.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        for port in range(options.port,min(options.port+100,65536)):
            try:listener.bind((host,port));break
            except OSError as exc:
                import errno
                if exc.errno not in (errno.EADDRINUSE,10048):raise
        else:raise OSError("No free port in the selected range")
        listener.listen(128)
        actual=listener.getsockname()[1]
        local=f"http://127.0.0.1:{actual}"
        url=local+"/?lang="+options.language
        def when_ready():
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
            for _ in range(300):
                try:
                    with opener.open(local+"/api/meta",timeout=1) as response:
                        if response.status==200:
                            print("SafeTraj-SQL ready at "+url,flush=True)
                            if options.open_browser:webbrowser.open(url)
                            return
                except OSError:time.sleep(.2)
        t=threading.Thread(target=when_ready,daemon=True);t.start()
        server=Server(Config("safetraj.api:app",host=host,port=actual,access_log=False))
        server.run(sockets=[listener])
        return 0 if server.started else 1


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("language",choices=("zh","en"),nargs="?",default="zh")
    p.add_argument("--port",type=int,default=os.environ.get("PORT","8000"))
    p.add_argument("--local-zip",type=Path)
    p.add_argument("--serve",action="store_true",help=argparse.SUPPRESS)
    toggle=p.add_mutually_exclusive_group()
    toggle.add_argument("--open",dest="open_browser",action="store_true")
    toggle.add_argument("--no-browser",dest="open_browser",action="store_false")
    p.set_defaults(open_browser=os.name=="nt")
    opt=p.parse_args()
    setup_environment()
    return serve(opt) if opt.serve else bootstrap(sys.argv[1:])


if __name__=="__main__":
    try:sys.exit(main())
    except (OSError,ValueError,subprocess.CalledProcessError) as exc:sys.exit("Startup failed: "+str(exc))
