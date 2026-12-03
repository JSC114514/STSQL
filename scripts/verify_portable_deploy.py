"""Check the portable bundle in disposable independent Git clones using stdlib only."""
import argparse
import contextlib
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
from threading import Thread
import time
import traceback
from urllib.parse import quote, urlsplit
from urllib.request import ProxyHandler, Request, build_opener
from urllib.error import URLError


def run(argv, cwd, env, acceptable=(0,), timeout=240):
    result = subprocess.run(list(map(str, argv)), cwd=cwd, env=env, capture_output=True,
                            encoding="utf-8", errors="replace", timeout=timeout)
    if result.returncode not in acceptable:
        raise RuntimeError(f"{Path(str(argv[0])).name} {str(argv[1])} exited {result.returncode}\n"
                           f"{(result.stdout+result.stderr)[-3500:]}")
    return result


@contextlib.contextmanager
def server(py, clone, args, foreign_cwd, env, port, *, wrapper=False):
    # Holding a free-port check avoids accidentally accepting an already-running unrelated service.
    with socket.socket() as probe:
        probe.bind(("127.0.0.1",port))
    base = f"http://127.0.0.1:{port}"
    http = build_opener(ProxyHandler({}))
    def get(path, payload=None, headers=None):
        request_headers = dict(headers or {})
        data = None
        if payload is not None:
            data=json.dumps(payload).encode("utf-8")
            request_headers["Content-Type"]="application/json"
        req=Request(base+path,data=data,headers=request_headers)
        with http.open(req,timeout=25) as response:
            return response.status,response.headers,response.read()
    with (foreign_cwd/f"service-{port}.log").open("w+",encoding="utf-8") as log:
        entry=[str(clone/"start.sh")] if wrapper else [str(py),str(clone/"run_demo.py")]
        proc=subprocess.Popen([*entry,*args,"--host","127.0.0.1","--port",str(port)],
                              cwd=foreign_cwd,env=env,stdout=log,stderr=subprocess.STDOUT)
        try:
            deadline=time.monotonic()+180
            while time.monotonic()<deadline:
                if proc.poll() is not None:
                    break
                try:
                    ready=get("/api/meta")[0]==200
                except URLError:
                    if proc.poll() is None:
                        time.sleep(.25)
                        continue
                    break
                if ready:
                    yield get
                    return
            log.flush()
            log.seek(0)
            raise RuntimeError("Service startup failed: "+log.read()[-2500:])
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=12)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


@contextlib.contextmanager
def download_origin(bundle):
    accounting={"get_requests":0,"bytes_sent":0}
    endpoint="/releases/download/v1/"+quote(bundle.name)
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path!=endpoint:
                self.send_error(404)
                return
            size=bundle.stat().st_size
            start=0
            if self.headers.get("Range"):
                start=int(self.headers["Range"].removeprefix("bytes=").split("-")[0])
            self.send_response(206 if start else 200)
            if start:
                self.send_header("Content-Range",f"bytes {start}-{size-1}/{size}")
            self.send_header("Content-Type","application/zip")
            self.send_header("Content-Length",str(size-start))
            self.end_headers()
            with bundle.open("rb") as source:
                source.seek(start)
                shutil.copyfileobj(source,self.wfile,1024*512)
            accounting["get_requests"]+=1
            accounting["bytes_sent"]+=size-start
        def log_message(self,*args):
            pass
    with ThreadingHTTPServer(("127.0.0.1",0),Handler) as srv:
        t=Thread(target=srv.serve_forever,daemon=True)
        t.start()
        try:
            yield f"http://127.0.0.1:{srv.server_port}{endpoint}",accounting
        finally:
            srv.shutdown()
            t.join()


def api_checks(get):
    def api(path,body=None):
        status,headers,raw=get(path,body)
        assert status==200,(path,status)
        return json.loads(raw)
    status,headers,html=get("/")
    assert status==200 and b'<html' in html.lower() and b'type="module"' in html,html[:300]
    import re
    script=re.search(rb'<script[^>]*\bsrc="([^"]+)"',html)
    assert script,html[:500]
    asset=script.group(1).decode("utf-8")
    asset_status,_,compiled=get("/"+asset.lstrip("/"))
    assert asset_status==200 and len(compiled)>1000
    meta=api("/api/meta")
    tasks={(s["suite"],s["task_id"]) for s in meta["scenes"]}
    count=meta["source_dataset"]["episode_count"]
    assert len(tasks)==40 and count==1693,(len(tasks),count)
    task=next(t for s,t in tasks if s=="goal" and t.startswith("37a511c6"))
    scene=api("/api/scene/goal/"+task)
    gold={"suite":"goal","task_id":"37a511c6","geometry_mode":"point","zones":[{
        "zone_id":"zone-1","name":"Keep-Out 1","type":"keep_out","enabled":True,
        "bounds":[-.18,-.06,-.20,-.08,1.22,1.34]}]}
    by_policy={}
    for policy,counts in (("P1",(17,0,19)),("OR",(17,19,0)),("AND",(0,17,19))):
        request=dict(gold)
        if policy!="P1":
            request.update(combinator=policy,global_constraints={"require_contact_force":True})
        result=api("/api/query",request)
        f=result["funnel"]
        measured=tuple(f[k] for k in ("H","U","S"))
        assert measured==counts and f["E"]==36 and f["total_frames"]==6224,(policy,f)
        by_policy[policy]=dict(zip(("H","U","S"),measured))
        if policy=="OR":
            episode=next(r["episode_id"] for r in result["partitions"]["violating"] if r["has_video"])
            locked={"rule":request,"collection":"portable-check","expected_rule_version_hash":result["rule_version_hash"]}
    detail=api("/api/episode/"+quote(episode,safe="/"))
    media_types={}
    for typ,path in (("glb",scene["glb_url"]),("mp4",detail["video_url"])):
        assert path.startswith("/") and urlsplit(path).path.endswith("."+typ)
        status,h,body=get(path,headers={"Range":"bytes=0-1023"})
        assert status==206 and len(body)==1024 and h.get("Content-Range","").startswith("bytes 0-1023/"),(typ,status,h,len(body))
        if typ=="glb":
            assert body.startswith(b"glTF")
        else:
            assert b"ftyp" in body[:32]
        media_types[typ]={"status":status,"bytes":len(body),"content_range":h["Content-Range"]}
    saved=api("/api/curation/decisions",{**locked,"decisions":[{"episode_id":episode,"human_decision":"keep"}]})
    assert saved["updated_count"]==1 and saved["decisions"][0]["is_override"]
    status,h,raw=get("/api/curation/export",locked)
    doc=json.loads(raw)
    assert status==200 and "attachment" in h.get("Content-Disposition","")
    item=next(row for row in doc["decisions"] if row["episode_id"]==episode)
    assert doc["schema_version"]=="safetraj-reference-curation/v3" and doc["combinator"]=="OR"
    assert len(doc["decisions"])==36 and item["rule_verdict"]=="H" and item["human_decision"]=="keep" and item["is_override"] is True
    assert {c["status"] for c in item["clause_results"]}=={"T","?"}
    return {"entry_http":200,"entry_asset":asset,"compiled_asset_bytes":len(compiled),"tasks":len(tasks),"episodes":count,
            "queries":by_policy,"range":media_types,"override_episode":episode,"manifest_schema":doc["schema_version"],
            "manifest_bytes":len(raw),"manifest_rows":len(doc["decisions"]),"manifest_sha256":hashlib.sha256(raw).hexdigest()}


def shell_wrapper(a, sandbox, foreign, env):
    wrapper_clone=sandbox/"shell wrapper"
    run(["git","clone","--no-local","--quiet",a.repo,wrapper_clone],foreign,env)
    commit=run(["git","rev-parse","HEAD"],wrapper_clone,env).stdout.strip()
    wrapper_env={k:v for k,v in env.items() if not k.startswith(("SAFETRAJ_","PIP_"))
                 and k not in ("VIRTUAL_ENV","PYTHONPATH","PYTHONHOME")}
    wrapper_env.update(BASE_PYTHON=sys._base_executable, PIP_NO_INDEX="1",
                       PIP_CONFIG_FILE=os.devnull, PIP_FIND_LINKS=a.wheelhouse.as_uri(),
                       NO_PROXY="127.0.0.1,localhost", PYTHONDONTWRITEBYTECODE="1")
    assert not (wrapper_clone/".venv").exists()
    with server(None,wrapper_clone,["--bundle",str(a.bundle),"--lang","en"],foreign,wrapper_env,18090,wrapper=True) as get:
        assert get("/?lang=en")[0]==200
        meta=json.loads(get("/api/meta")[2])
        assert len(meta["scenes"])==40 and meta["source_dataset"]["episode_count"]==1693
    return {"commit":commit,"entry_http":200,"created_venv":(wrapper_clone/".venv/bin/python").is_file(),
            "tasks":len(meta["scenes"]),"episodes":meta["source_dataset"]["episode_count"]}


def exercise(a,report):
    env={k:v for k,v in os.environ.items() if not k.startswith(("SAFETRAJ_","CONDA_","PIP_"))
         and k not in ("PYTHONPATH","PYTHONHOME","VIRTUAL_ENV","NODE_PATH")}
    env.update(PIP_CONFIG_FILE=os.devnull,PIP_DISABLE_PIP_VERSION_CHECK="1",PYTHONNOUSERSITE="1",PYTHONDONTWRITEBYTECODE="1",
               PYTHONIOENCODING="utf-8",NO_PROXY="127.0.0.1,localhost",no_proxy="127.0.0.1,localhost")
    with tempfile.TemporaryDirectory(prefix="safetraj clean deploy ") as tmp:
        sandbox=Path(tmp)
        clone=sandbox/"fresh Git clone"
        foreign=sandbox/"independent cwd"
        foreign.mkdir()
        def git_clone(target):
            run(["git","clone","--no-local","--quiet",a.repo,target],foreign,env)
            return run(["git","rev-parse","HEAD"],target,env).stdout.strip()
        commit=git_clone(clone)
        assert commit==run(["git","rev-parse","HEAD"],a.repo,env).stdout.strip()
        assert not (clone/"data/current").exists() and not (clone/"frontend/node_modules").exists()
        assert (clone/"frontend/dist/index.html").is_file()
        tracked=run(["git","ls-files","-z"],clone,env).stdout.rstrip("\0").split("\0")
        report["clone"]={"commit":commit,"tracked_files":len(tracked),
                         "tracked_worktree_bytes":sum((clone/item).stat().st_size for item in tracked),
                         "contains_node_modules":False}
        venv=clone/".venv"
        run([sys._base_executable,"-m","venv",venv],foreign,env)
        py=venv/("Scripts/python.exe" if os.name=="nt" else "bin/python")
        before=time.perf_counter()
        run([py,"-m","pip","install","--no-index","--find-links",a.wheelhouse,"-r",clone/"requirements-demo.txt"],foreign,env)
        report["pip_install_seconds"]=round(time.perf_counter()-before,3)
        packages=json.loads(run([py,"-m","pip","list","--format=json"],foreign,env).stdout)
        names={p["name"].lower() for p in packages}
        assert {"fastapi","uvicorn","duckdb","pydantic"}<=names and not names.intersection({"torch","tensorflow","playwright","mujoco","libero"})
        report["installed_packages"]=packages
        serve_env=dict(env,PATH=str(py.parent))
        hint=run([py,clone/"run_demo.py"],foreign,serve_env,acceptable=(0,1,2),timeout=10)
        assert "--bundle" in hint.stdout+hint.stderr and "Traceback" not in hint.stderr,(hint.stdout,hint.stderr)
        corrupt=sandbox/"broken.zip"
        corrupt.write_bytes(b"damaged download")
        bad=run([py,clone/"run_demo.py","--bundle",corrupt],foreign,serve_env,acceptable=(1,2),timeout=20)
        assert not (clone/"data/current").exists()
        report["missing_data_hint"]=(hint.stdout+hint.stderr).strip()
        report["bad_bundle"]={"exit_code":bad.returncode,"current_absent":True}
        with server(py,clone,["--bundle",str(a.bundle)],foreign,serve_env,18088) as get:
            report["http"]=api_checks(get)
        ledger=clone/"var/curation.sqlite3"
        assert ledger.is_file() and not (foreign/"var").exists()
        with contextlib.closing(sqlite3.connect(ledger.as_uri()+"?mode=ro",uri=True)) as db:
            count=db.execute("SELECT COUNT(*) FROM decision_events WHERE collection='portable-check'").fetchone()[0]
        assert count==1
        report["ledger"]={"path":"var/curation.sqlite3","persisted_events":count}
        def check(target):
            status=run([py,target/"run_demo.py","--check-only"],foreign,serve_env)
            files=[p for p in (target/"data/current").rglob("*") if p.is_file()]
            size=sum(p.stat().st_size for p in files)
            assert len(files)==384 and size==298995108
            return {"files":len(files),"bytes":size,"exit_code":status.returncode}
        report["local_bundle"]=check(clone)
        member=next((clone/"data/current").rglob("*.glb"))
        with member.open("r+b") as stream:
            first=stream.read(1)
            stream.seek(0)
            stream.write(bytes([first[0]^1]))
        rejected=run([py,clone/"run_demo.py","--check-only"],foreign,serve_env,acceptable=(1,2))
        assert member.name in rejected.stderr
        report["check_only_detected_same_length_damage"]=True
        second=sandbox/"fresh download clone"
        assert git_clone(second)==commit
        with download_origin(a.bundle) as (url,accounting):
            with server(py,second,["--download-url",url],foreign,serve_env,18089) as get:
                assert get("/")[0]==200
        assert accounting["get_requests"]>=1 and accounting["bytes_sent"]==a.bundle.stat().st_size,accounting
        report["download_url"]={**accounting,**check(second),"origin":"loopback HTTP, actual streaming fetch"}
        assert run(["git","status","--porcelain"],clone,env).stdout=="" and run(["git","status","--porcelain"],second,env).stdout==""
        if os.name=="posix":
            report["shell_wrapper"]=shell_wrapper(a, sandbox, foreign, env)
    report["scratch_removed"]=not sandbox.exists()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for opt in ("repo","bundle","wheelhouse","out"):
        p.add_argument("--"+opt,type=lambda value:Path(value).resolve(),required=True)
    a=p.parse_args()
    report={}
    try:
        exercise(a,report)
        report["status"]="passed"
    except Exception:
        report["status"]="failed"
        report["error"]=traceback.format_exc()
        raise
    finally:
        a.out.parent.mkdir(parents=True,exist_ok=True)
        a.out.write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")


if __name__=="__main__":
    main()
