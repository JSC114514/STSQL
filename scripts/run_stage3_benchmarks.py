#!/usr/bin/env python3
"""Reproduce Stage 3 with the project Python; output and all scratch databases are outside the release."""
import argparse
import csv
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import subprocess
import sys
from contextlib import ExitStack
from tempfile import TemporaryDirectory
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import duckdb
from safetraj.build_production import verify_release
from stage3_catalog import SIZES,SEED,build_catalog,connect,file_sha
from stage3_workload import STRATEGIES,calibrate,execute,measure,profile,validate
from stage3_audit import audit,http_measure,fidelity
from verify_stage1 import actual_matrix,directed_tests,http_service
from stage3_pruning import archived_code,diagnose,measure_scopes,old_service_root,paired_http_statistics


def dump(path,value):
    temp=path.with_suffix(path.suffix+".tmp")
    temp.write_text(json.dumps(value,ensure_ascii=False,allow_nan=False,indent=2)+"\n", encoding="utf-8")
    temp.replace(path)


def csv_out(path,rows):
    if not rows: raise ValueError(f"Empty output: {path}")
    with path.open("w",newline="", encoding="utf-8") as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def release_mark(directory):
    report=verify_release(directory)
    mark={"release":directory.resolve().name,"inventory":report["inventory_sha256"],"bytes":report["bytes"]["total"],
          "report_sha256":file_sha(directory/"build_report.json")}
    assert mark["bytes"]==293241950
    return report,mark


def asset_digest(report,mark):
    pairs={"safetraj.duckdb":report["database_sha256"], "build_report.json":mark["report_sha256"]}
    for item in report["media"]+report["scenes"]:
        pairs[item["path"]]=item["sha256"]
        if "layout_path" in item:
            pairs[item["layout_path"]]=item["layout_sha256"]
    digests="".join(f"{path}\t{pairs[path]}\n" for path in sorted(pairs))
    return dict(files=len(pairs),bytes=mark["bytes"],database_sha256=report["database_sha256"],
                file_ledger_sha256=hashlib.sha256(digests.encode()).hexdigest())


def configs_for(directory):
    configs=[]
    for size in SIZES:
        with connect(directory/f"episodes-{size}.duckdb") as db:
            base=calibrate(db,size)
        for cell in base:
            k,t=cell["k"],cell["target_pct"]
            plans=[("point",1)]
            if k in (1,3) and t in (1,5,20) or (size==10000 and k==1 and t in (0,50)):
                plans.append(("segment",1))
            if size==10000 and k in (1,5) and t in (1,5,20,50):
                plans.append(("point",4))
            for mode,threads in plans:
                label="fp" if t is None else str(t)
                configs.append(dict(**cell,mode=mode,threads=threads,id=f"n{size}-k{k}-t{label}-{mode}-j{threads}"))
    return configs


def run(args):
    out=args.out.resolve();out.mkdir(parents=True,exist_ok=True)
    source=args.data.resolve(); release=(source/"safetraj.duckdb").resolve().parent
    if out.is_relative_to(source) or source.is_relative_to(out): raise ValueError("Separate benchmark and production directories")
    report,origin=release_mark(release)
    results={"started_utc":datetime.now(timezone.utc).isoformat(),"release_before":origin,"seed":SEED,
             "host":platform.node(),"duckdb":duckdb.__version__,"python":platform.python_version(),
             "job":os.environ.get("SAFETRAJ_RUN_ID"),"cpu_affinity":sorted(os.sched_getaffinity(0)),
             "protocol":{"warmups":5,"paired_reps":30,"cold_process_reps":3,"scope":"whole catalogue; golden and HTTP use exact tasks",
                         "timing":"Both strategies return the same sorted triples. Total SQL includes an identical scalar C diagnostic; strategy SQL excludes it. The pruned strategy includes its entire in-database candidate relation and semi-join.",
                         "cold":"fresh process and DuckDB connection; OS file cache unconstrained"}}
    directory=(args.db_dir or out/"dbs").resolve()
    archive=args.baseline_dir.resolve() if args.baseline_dir else None
    previous=None
    if archive:
        previous=json.loads((archive/"stage3_results.json").read_text(encoding="utf-8"))
        assert previous["status"]=="passed" and previous["release_after"]==origin
        results["catalogs"]=previous["catalogs"]
        for catalog in results["catalogs"]:
            assert file_sha(directory/catalog["path"])==catalog["sha256"]
        configs=json.loads((archive/"workload.json").read_text(encoding="utf-8"))
        assert len(configs)==76 and len({cfg["id"] for cfg in configs})==76
        results["baseline"]={"job":previous["job"],"results_sha256":file_sha(archive/"stage3_results.json"),
                 "workload_sha256":file_sha(archive/"workload.json"),
                 "previous_engine_sha256":file_sha(archive/"rule_engine.py"),
                 "previous_microbenchmark_sha256":file_sha(archive/"stage3_workload.py"),
                 "engine_sha256":file_sha(ROOT/"safetraj/rule_engine.py"),
                 "reused":["catalogs","golden","sweep","audit_presets","fidelity"]}
    else:
        results["catalogs"]=[build_catalog(release/"safetraj.duckdb",directory,n,origin["inventory"]) for n in SIZES]
        configs=configs_for(directory)
    dump(out/"workload.json",configs)
    reference=json.loads(args.stage1_report.read_text(encoding="utf-8"))
    assert reference["status"]=="passed" and len(reference["all_tasks"])==80
    assert all(r["full_minus_pruned"]==r["pruned_minus_full"]==r["oracle_difference"]==0 for r in reference["all_tasks"])
    assert reference["assets"]["inventory_sha256"]==origin["inventory"]
    assert reference["api"]["unknown"]["S"]==0 and reference["api"]["unknown"]["U"]==36
    results["stage1_correctness"]={"all_tasks":len(reference["all_tasks"]),"directed":directed_tests(),
               "missing_force":reference["api"]["unknown"],"report_sha256":file_sha(args.stage1_report)}
    assert results["stage1_correctness"]["directed"]==reference["directed"]
    with connect(release/"safetraj.duckdb") as prod:
        live_cases,l2_count=actual_matrix(prod)
    assert len(live_cases)==80 and live_cases==reference["all_tasks"]
    results["stage1_correctness"].update(reran_all_tasks=True,oracle_mismatches=0,
                                         full_minus_pruned=0,pruned_minus_full=0,l2_candidates=l2_count)
    dump(out/"production_correctness_80.json",live_cases)
    verified={}
    for size in SIZES:
        for threads in (1,4) if size==10000 else (1,):
            with connect(directory/f"episodes-{size}.duckdb",threads) as db:
                for cfg in configs:
                    if (cfg["size"],cfg["threads"])==(size,threads):
                        verified[cfg["id"]]=validate(db,cfg)
    if archive:
        assert verified==json.loads((archive/"correctness.json").read_text(encoding="utf-8")),"Frozen workload counts changed"
    print(f"Both directed differences zero for all {len(verified)} workloads",flush=True)
    dump(out/"correctness.json",verified)
    # Checkpoint completed pairs across scheduler interruptions. Invalidate on code, engine or host change.
    source_files=[Path(__file__),Path(__file__).with_name("stage3_workload.py"),ROOT/"safetraj/rule_engine.py"]
    code="".join(file_sha(f) for f in source_files)+duckdb.__version__+platform.node()
    cache=out/"measurements";cache.mkdir(exist_ok=True)
    raw=[];hot=[];profs=[]
    shuffled=configs.copy();random.Random(SEED).shuffle(shuffled)
    for i,cfg in enumerate(shuffled,1):
        idx=SIZES.index(cfg["size"]); cfg_id=cfg["id"]
        stamp=hashlib.sha256((code+results["catalogs"][idx]["sha256"]+json.dumps(cfg,sort_keys=True)).encode()).hexdigest()
        saved=cache/(cfg_id+".json")
        entry=json.loads(saved.read_text(encoding="utf-8")) if saved.is_file() else {}
        if entry.get("signature")!=stamp:
            ticks=[]
            with connect(directory/results["catalogs"][idx]["path"],cfg["threads"]) as db:
                timings=measure(db,cfg,ticks)
                profiles=[]
                if cfg["threads"]==1 and cfg["mode"]=="point" and cfg["target_pct"] in (1,20):
                    profiles=[profile(db,cfg,s,out/"profiles") for s in STRATEGIES]
            entry=dict(signature=stamp,raw=ticks,timings=timings,profiles=profiles)
            dump(saved,entry)
        raw.extend(entry["raw"]);profs.extend(entry["profiles"])
        for strategy in STRATEGIES:
            hot.append(dict(**{k:v for k,v in cfg.items() if k!="boxes"},strategy=strategy,
                            **verified[cfg_id],**entry["timings"][strategy]))
        if i%10==0: print(f"Hot workloads {i}/{len(configs)}",flush=True)
    csv_out(out/"hot_raw.csv",raw);csv_out(out/"hot_summary.csv",hot)
    results["hot"]=hot;results["profiles"]=profs
    cold=[]
    for cfg in configs:
        if cfg["size"] not in (1693,10000) or cfg["k"] not in (1,5) or cfg["target_pct"] not in (1,20) or (cfg["threads"],cfg["mode"])!=(1,"point"): continue
        for rep in range(1,4):
            order=list(STRATEGIES);random.Random(f"{SEED}/{rep}/{cfg['id']}").shuffle(order)
            for strategy in order:
                call=[sys.executable,__file__,"--cold",json.dumps(cfg),"--db-dir",str(directory),"--strategy",strategy]
                item=json.loads(subprocess.check_output(call,text=True))
                cold.append(dict(id=cfg["id"],rep=rep,strategy=strategy,**item))
    csv_out(out/"cold_raw.csv",cold);results["cold"]=cold
    with connect(release/"safetraj.duckdb") as db:
        if previous:
            for key in ("golden","sweep","audit_presets","fidelity"):
                results[key]=previous[key]
        else:
            gold,sweep,presets=audit(db)
            results.update(golden=gold,sweep=sweep,audit_presets=presets)
            csv_out(out/"golden.csv",gold);csv_out(out/"tradeoff.csv",sweep)
        with TemporaryDirectory() as temp, ExitStack() as services:
            scratch=Path(temp)
            client=services.enter_context(http_service(source,scratch))
            old_client=None
            if archive:
                old_root=old_service_root(archive,scratch,ROOT)
                old_client=services.enter_context(http_service(source,old_root,code_root=old_root))
            http,requests,paired=http_measure(client,results["audit_presets"][0],old_client)
            csv_out(out/"http_raw.csv",requests);csv_out(out/"http_summary.csv",http)
            results["http"]=http
            if paired:
                results["paired_http"]=paired_http_statistics(paired)
                results["historical_http"]=previous["http"]
                csv_out(out/"http_before_after.csv",results["paired_http"])
                csv_out(out/"http_before_after_raw.csv",paired)
            if not previous:
                results["fidelity"]=fidelity(client,db,release,report,reference,args.rlds_dir,args.build_start)
    with connect(directory/"episodes-10000.duckdb") as db:
        scoped,ticks,plans=measure_scopes(db,results["audit_presets"][0],out)
    results["scoped"]=scoped;results["scoped_profiles"]=plans
    csv_out(out/"scope_summary.csv",scoped);csv_out(out/"scope_raw.csv",ticks)
    if archive:
        old=archived_code(archive/"stage3_workload.py")
        diagnostics=[];observations=[]
        for cfg in configs:
            if (cfg["k"],cfg["mode"],cfg["threads"])!=(1,"point",1): continue
            if not ((cfg["size"]==1693 and cfg["target_pct"]==20) or
                    (cfg["size"]==10000 and cfg["target_pct"] in (0,1,5,20,50))): continue
            with connect(directory/f"episodes-{cfg['size']}.duckdb") as db:
                record,ticks=diagnose(db,old,cfg)
            diagnostics.append(record);observations.extend(ticks)
        results["ablation"]=diagnostics
        csv_out(out/"binding_ablation.csv",diagnostics);csv_out(out/"binding_ablation_raw.csv",observations)
    end_report,end=release_mark((source/"safetraj.duckdb").resolve().parent)
    after_digest=asset_digest(end_report,end)
    before_digest=asset_digest(report,origin)
    assert end==origin and after_digest==before_digest
    results["production_check"]={"before":before_digest,"after":after_digest}
    results["release_after"]=end;results["finished_utc"]=datetime.now(timezone.utc).isoformat()
    results["status"]="passed"
    dump(out/"stage3_results.json",results)
    print("Benchmark complete",len(raw),"hot timings;",len(requests),"HTTP timings;",len(cold),"cold timings",flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=ROOT/"benchmarks")
    parser.add_argument("--baseline-dir",type=Path,help="Replay frozen workloads and reuse accepted trade-off and fidelity evidence")
    parser.add_argument("--db-dir",type=Path,help="Existing clustered benchmark databases (read-only in replay mode)")
    parser.add_argument("--data",type=Path,default=ROOT/"data")
    parser.add_argument("--rlds-dir",type=Path,default=os.getenv("SAFETRAJ_RLDS_DIR"))
    parser.add_argument("--stage1-report",type=Path,default=ROOT/"logs/stage1-local/verification.json")
    parser.add_argument("--build-start",default="2026-11-30T14:27:26+08:00",help="Archived Stage 1 CPU allocation start, with timezone")
    parser.add_argument("--cold",help=argparse.SUPPRESS)
    parser.add_argument("--strategy",choices=STRATEGIES,help=argparse.SUPPRESS)
    args=parser.parse_args()
    if args.cold:
        cell=json.loads(args.cold)
        started=time.perf_counter_ns()
        with connect((args.db_dir or args.out/"dbs")/f"episodes-{cell['size']}.duckdb",1) as db:
            _,_,strategy_ms,sql_ms=execute(db,cell,args.strategy)
            print(json.dumps(dict(strategy_sql_ms=strategy_ms,sql_ms=sql_ms,open_and_query_ms=(time.perf_counter_ns()-started)/1e6)))
    else:
        if not args.baseline_dir and args.rlds_dir is None: parser.error("Supply --rlds-dir or SAFETRAJ_RLDS_DIR for independent RGB seek checks")
        run(args)
