"""Verify the actual Stage 3.5 release through offline, resumed HTTP and real server entry points."""
import argparse
from contextlib import contextmanager
import http.server
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import quote

import duckdb
import httpx

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from safetraj.release_io import read_json,sha256_file,verify_directory
from verify_stage1 import actual_matrix,directed_tests


@contextmanager
def release_http(archive):
    ranges=[]
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path!="/"+archive.name:self.send_error(404);return
            size=archive.stat().st_size
            header=self.headers.get("Range")
            start=int(header.removeprefix("bytes=").rstrip("-")) if header else 0
            ranges.append(start)
            self.send_response(206 if start else 200)
            if start:self.send_header("Content-Range",f"bytes {start}-{size-1}/{size}")
            self.send_header("Content-Length",str(size-start));self.end_headers()
            with archive.open("rb") as src:
                src.seek(start)
                if len(ranges)==1:
                    # Deliberately end an otherwise valid Range response early.
                    self.wfile.write(src.read(2*1024*1024));self.close_connection=True
                else:shutil.copyfileobj(src,self.wfile,1024*1024)
        def log_message(self,*args):pass
    with http.server.ThreadingHTTPServer(("127.0.0.1",0),Handler) as srv:
        t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
        try:yield f"http://127.0.0.1:{srv.server_port}/{archive.name}",ranges
        finally:srv.shutdown();t.join()


def smoke(data,cfg_path,work,launcher):
    env=dict(os.environ,SAFETRAJ_DATA_DIR=str(data),SAFETRAJ_RELEASE_CONFIG=str(cfg_path),SAFETRAJ_CURATION_DB=str(work/"review.sqlite3"))
    env.pop("SAFETRAJ_DB",None)
    cfg=read_json(cfg_path)
    with socket.socket() as busy:
        busy.bind(("127.0.0.1",0));busy.listen();taken=busy.getsockname()[1]
        flags=(["bash",str(ROOT/"start.sh")] if launcher else [sys.executable,str(ROOT/"scripts/start_local.py"),"--serve"])
        log=work/"server.log"
        with log.open("w",encoding="utf-8") as output:
            process=subprocess.Popen(flags+["en","--no-browser","--port",str(taken)],cwd=ROOT,env=env,stdout=output,stderr=output)
            try:
                for _ in range(400):
                    text=log.read_text(encoding="utf-8",errors="replace")
                    ready=next((l.split("ready at ",1)[1] for l in text.splitlines() if "SafeTraj-SQL ready at " in l),None)
                    if ready:break
                    if process.poll() is not None:raise RuntimeError(text[-1600:])
                    time.sleep(.15)
                else:raise RuntimeError("Local server startup timed out")
                with httpx.Client(base_url=ready.split("/?")[0],trust_env=False,timeout=15) as client:
                    assert client.get("/").status_code==200
                    meta=client.get("/api/meta").json()
                    assert meta["source_dataset"]["inventory_sha256"]==cfg["inventory_sha256"] and meta["source_dataset"]["episode_count"]==1693
                    head={}
                    for endpoint in ("panda.glb","kinematics"):
                        u="/api/robot/"+endpoint
                        resp=client.get(u,headers={"Range":"bytes=0-11"})
                        assert resp.status_code==206 and len(resp.content)==12 and resp.headers["content-range"].startswith("bytes 0-11/")
                        tag=resp.headers["etag"]
                        assert client.get(u,headers={"If-None-Match":tag}).status_code==304
                        head[endpoint]=[resp.status_code,resp.headers["content-type"],tag]
                    with duckdb.connect(str(data/"current/safetraj.duckdb"),read_only=True) as db:
                        eid,total=db.execute("SELECT episode_id,num_frames FROM episodes WHERE has_video ORDER BY episode_id LIMIT 1").fetchone()
                    episode=client.get("/api/episode/"+quote(eid,safe="/")).json()
                    assert len(episode["frames"])==total and all(len(f["joint_angles"])==7 and abs(f["gripper_width"]-f["finger_l"]+f["finger_r"])<1e-8 for f in episode["frames"])
                    assert client.get(episode["video_url"],headers={"Range":"bytes=0-23"}).status_code==206
                    return dict(episodes=1693,port=int(ready.split(":")[2].split("/")[0]),occupied=taken,resources=head)
            finally:
                process.terminate()
                try:process.wait(timeout=10)
                except subprocess.TimeoutExpired:process.kill();process.wait()


def verify(a):
    cfg=read_json(a.config);report=verify_directory(a.release,cfg);old=verify_directory(a.previous)
    assert report["parent_inventory_sha256"]==old["inventory_sha256"]
    assert report["media"]==old["media"] and report["scenes"]==old["scenes"]
    with duckdb.connect(str(a.release/"safetraj.duckdb"),read_only=True,config={"threads":"1"}) as db:
        cases,l2=actual_matrix(db)
        assert len(cases)==80 and not any(c["full_minus_pruned"] or c["pruned_minus_full"] or c["oracle_difference"] for c in cases)
        types=db.execute("DESCRIBE frame_joints").fetchall()
        assert len([r for r in types if r[1]=="SMALLINT"])==7
        count=db.execute("SELECT count(*) FROM frame_joints").fetchone()[0];assert count==273465
    result=dict(inventory_sha256=cfg["inventory_sha256"],fk=report["robot"]["fk"],numeric_frames=count,full_matrix=cases,l2_candidates=l2,
                directed=directed_tests(),size_bytes=report["bytes"],release_id=cfg["release_id"])
    with tempfile.TemporaryDirectory(prefix="safetraj-install-") as d:
        temp=Path(d)
        for method in ("offline","online"):
            folder=temp/method;folder.mkdir();data=folder/"data"
            cmd=[sys.executable,str(ROOT/"scripts/fetch_data.py"),"--config",str(a.config),"--data-dir",str(data)]
            if method=="offline":
                subprocess.run(cmd+["--local-zip",str(a.archive)],check=True)
            else:
                data.mkdir()
                with a.archive.open("rb") as src:
                    (data/("."+a.archive.name+".part")).write_bytes(src.read(65536))
                with release_http(a.archive) as (url,requests):
                    env=dict(os.environ,SAFETRAJ_DATA_URL=url)
                    subprocess.run(cmd,env=env,check=True)
                    assert len(requests)==2 and requests[0]==65536 and requests[1]>65536,requests
                    result["resume_offsets"]=requests
            assert not (data/"current").is_symlink()
            verify_directory(data/"current",cfg)
            before=time.perf_counter()
            subprocess.run(cmd,env=dict(os.environ,SAFETRAJ_DATA_URL="http://127.0.0.1:1/unreachable"),check=True)
            quick=time.perf_counter()-before
            result[method]=smoke(data,a.config,folder,launcher=method=="offline")
            result[method]["warm_process_seconds"]=quick
    result["status"]="passed"
    a.output.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print("Offline + HTTP installations, Range, cold startup, 80 task/mode checks passed.",flush=True)


def clean_launch(config,archive,dist,output):
    """Start a fresh checkout through start.sh without the development venv or node_modules."""
    with tempfile.TemporaryDirectory(prefix="safetraj-first-run-") as name:
        folder=Path(name)
        for filename in ("requirements.txt","requirements-demo.txt","start.sh","run_demo.py"):
            shutil.copy2(ROOT/filename,folder/filename)
        shutil.copy2(config,folder/"data_release.json")
        shutil.copytree(ROOT/"safetraj",folder/"safetraj",ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(dist,folder/"frontend/dist")
        (folder/"scripts").mkdir()
        for script in ("fetch_data.py","start_local.py"):
            shutil.copy2(ROOT/"scripts"/script,folder/"scripts"/script)
        env={k:v for k,v in os.environ.items() if not k.startswith("SAFETRAJ_") and k not in ("PYTHONPATH","VIRTUAL_ENV","PYTHONHOME")}
        env.update(BASE_PYTHON=sys._base_executable,PYTHONNOUSERSITE="1",PIP_DISABLE_PIP_VERSION_CHECK="1")
        log=folder/"first-run.log";started=time.perf_counter()
        with log.open("w",encoding="utf-8") as handle:
            cmd=["bash","start.sh","en","--no-browser","--port","0","--local-zip",str(archive.resolve())]
            server=subprocess.Popen(cmd,cwd=folder,env=env,stdout=handle,stderr=handle)
            try:
                deadline=started+270
                while time.perf_counter()<deadline:
                    text=log.read_text(encoding="utf-8",errors="replace")
                    url=next((line.split("ready at ",1)[1] for line in text.splitlines() if "SafeTraj-SQL ready at " in line),None)
                    if url:break
                    if server.poll() is not None:raise RuntimeError(text[-1800:])
                    time.sleep(.25)
                else:raise RuntimeError("Fresh launcher timed out")
                with httpx.Client(base_url=url.split("/?")[0],trust_env=False) as client:
                    assert client.get("/").status_code==200
                    assert client.get("/api/meta").json()["source_dataset"]["inventory_sha256"]==read_json(config)["inventory_sha256"]
                stamp=folder/".venv/.safetraj-requirements.sha256"
                assert stamp.read_text(encoding="utf-8").strip()==sha256_file(folder/"requirements-demo.txt")
                assert (folder/".cache/pip").is_dir() and (folder/"var/curation.sqlite3").is_file()
                result=dict(status="passed",seconds=time.perf_counter()-started,local_regular_current=not (folder/"data/current").is_symlink(),frontend_http=200,locale="en")
                output.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
            finally:
                server.terminate()
                try:server.wait(timeout=12)
                except subprocess.TimeoutExpired:server.kill();server.wait()


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for k in ("config","archive","output"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--release",type=Path);p.add_argument("--previous",type=Path)
    p.add_argument("--fresh-launch",type=Path,metavar="FRONTEND_DIST",
                   help="Exercise the public launcher in a checkout with no preinstalled packages")
    args=p.parse_args()
    if args.fresh_launch:clean_launch(args.config,args.archive,args.fresh_launch,args.output)
    elif args.previous and args.release:verify(args)
    else:p.error("Use --release and --previous, or --fresh-launch FRONTEND_DIST")
