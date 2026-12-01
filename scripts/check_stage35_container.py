"""Exercise the supplied Dockerfile when the current user's OCI runtime can build images."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import urllib.request

ROOT=Path(__file__).resolve().parents[1]


def run(argv,timeout=20):
    p=subprocess.run(argv,capture_output=True,encoding="utf-8",errors="replace",timeout=timeout)
    if p.returncode:
        tail=re.sub(r"(https?://)[^/@\s]+:[^/@\s]+@",r"\1",p.stderr[-1600:])
        raise RuntimeError(f"{argv[1]} exited {p.returncode}: {tail}")
    return p.stdout.strip()


def check(cfg,release,dist):
    docker=shutil.which("docker")
    if not docker:return {"status":"unavailable","reason":"Docker CLI unavailable"}
    name="safetraj-deploy-qa-"+str(os.getpid())
    image="localhost/"+name
    created=False;running=False
    try:
        run([docker,"info"])
        with tempfile.TemporaryDirectory() as scratch:
            context=Path(scratch)
            for filename in ("Dockerfile",".dockerignore","requirements.txt"):shutil.copy2(ROOT/filename,context/filename)
            shutil.copy2(cfg,context/"data_release.json")
            shutil.copytree(ROOT/"safetraj",context/"safetraj",ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copytree(dist,context/"frontend/dist")
            (context/"scripts").mkdir()
            for n in ("fetch_data.py","start_local.py"):shutil.copy2(ROOT/"scripts"/n,context/"scripts"/n)
            run([docker,"build","-t",image,str(context)],timeout=360)
            created=True
            run([docker,"run","-d","--rm","--name",name,"-p","127.0.0.1::8000","-v",f"{release}:/app/data/current:ro",image])
            running=True
            port=run([docker,"port",name,"8000/tcp"]).splitlines()[0].rsplit(":",1)[-1]
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
            for _ in range(100):
                try:
                    with opener.open(f"http://127.0.0.1:{port}/api/meta",timeout=1) as resp:
                        result=json.load(resp)
                    assert result["source_dataset"]["inventory_sha256"]==json.loads(cfg.read_text(encoding="utf-8"))["inventory_sha256"]
                    return {"status":"passed","base":"python:3.11-slim","episodes":result["source_dataset"]["episode_count"]}
                except OSError:time.sleep(.2)
            raise RuntimeError("Container did not serve /api/meta")
    except (OSError,RuntimeError,subprocess.TimeoutExpired) as e:return {"status":"unavailable","reason":str(e)}
    finally:
        if running:subprocess.run([docker,"stop","-t","2",name],capture_output=True,timeout=15)
        if created:subprocess.run([docker,"rmi",image],capture_output=True,timeout=20)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for k in ("config","release","dist","output"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--single-uid",action="store_true",help="Test a private rootless Podman VFS store on single-UID workers")
    a=p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        if a.single_uid:
            store=Path(tmp);conf=store/"storage.conf"
            conf.write_text('[storage]\ndriver="vfs"\ngraphroot="'+str(store/"graph")+'"\nrunroot="'+str(store/"run")+'"\n[storage.options.vfs]\nignore_chown_errors="true"\n',encoding="utf-8")
            runtime=store/"xdg";runtime.mkdir(mode=0o700)
            os.environ["XDG_RUNTIME_DIR"]=str(runtime)
            os.environ["CONTAINERS_STORAGE_CONF"]=str(conf)
        result=check(a.config.resolve(),a.release.resolve(),a.dist.resolve())
        result["single_uid_test_store"]=a.single_uid
    a.output.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print("Docker runtime check:",result["status"],flush=True)
