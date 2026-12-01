"""Matched diagnostics for the candidate ID round trip and the scope of an interactive query."""
import importlib.util
import random
import shutil
import time

from safetraj.query_model import BOUND_KEYS
from stage3_catalog import SEED
from stage3_workload import STRATEGIES, exact, measure, profile, quant, validate


def archived_code(path):
    spec=importlib.util.spec_from_file_location("archived_stage3_workload",path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def old_service_root(archive,scratch,root):
    """Only the test server imports the archived engine. It uses the same deployed API and DB."""
    where=scratch/"previous"
    shutil.copytree(root/"safetraj",where/"safetraj",ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(archive/"rule_engine.py",where/"safetraj/rule_engine.py")
    return where


def diagnose(conn, old, cfg):
    # The comparison deliberately reproduces the old list in the archived code only.
    ids=old.candidates(conn,cfg["boxes"])
    oracle=exact(conn,cfg,"full_scan")
    assert oracle==old.exact(conn,cfg["boxes"],cfg["mode"],ids)==exact(conn,cfg,"summary_pruned")
    timings=[]
    rng=random.Random(f"{SEED}:diagnosis:{cfg['id']}")
    for rep in range(-3,10):
        tests=["old","fixed","bound_length","bound_unnest"]
        rng.shuffle(tests)
        record={"id":cfg["id"],"rep":rep+1,"C":len(ids)}
        for side in tests:
            start=time.perf_counter_ns()
            if side=="old":
                old_ids=old.candidates(conn,cfg["boxes"])
                split=time.perf_counter_ns()
                out=old.exact(conn,cfg["boxes"],cfg["mode"],old_ids)
                end=time.perf_counter_ns()
                assert len(out)==len(oracle)
                record["fetch_ids_ms"]=(split-start)/1e6
                record["legacy_exact_ms"]=(end-split)/1e6
            elif side=="fixed":
                out=exact(conn,cfg,"summary_pruned")
                end=time.perf_counter_ns()
                assert len(out)==len(oracle)
            else:
                sql=("SELECT array_length(?::VARCHAR[])" if side=="bound_length"
                     else "SELECT count(*) FROM unnest(?::VARCHAR[])")
                n=conn.execute(sql,[ids]).fetchall()[0][0]
                end=time.perf_counter_ns()
                assert n==len(ids)
            record[side+"_ms"]=(end-start)/1e6
        if rep>=0:
            timings.append(record)
    fields=("old_ms","fixed_ms","fetch_ids_ms","legacy_exact_ms","bound_length_ms","bound_unnest_ms")
    median={key:quant([r[key] for r in timings],.50) for key in fields}
    return {"id":cfg["id"],"size":cfg["size"],"target_pct":cfg["target_pct"],"C":len(ids),
            "H":len({row[0] for row in oracle}),"ordered_triples":len(oracle),**median},timings


def measure_scopes(db,preset,output):
    scope={"suite":preset["suite"],"task_id":preset["task_id"]}
    runs=[];raw=[];plans=[]
    rng=random.Random(SEED)
    configs=[]
    for key in (None,scope):
        condition=" WHERE suite=? AND task_id=?" if key else ""
        values=[scope["suite"],scope["task_id"]] if key else []
        count,frames=db.execute("SELECT count(*),sum(num_frames) FROM episodes"+condition,values).fetchone()
        for mode in ("point","segment"):
            for k in (1,2,3):
                name="task" if key else "catalogue"
                cfg=dict(id=f"scope-{name}-k{k}-{mode}",size=10000,k=k,mode=mode,threads=1,scope=key,
                         eligible_episodes=count,scope_frames=frames,
                         boxes=[[z["bounds"][axis] for axis in BOUND_KEYS] for z in preset["zones"][:k]])
                configs.append(cfg)
    rng.shuffle(configs)
    for cfg in configs:
        verified=validate(db,cfg)
        timed=measure(db,cfg,raw)
        for strategy in STRATEGIES:
            plan=profile(db,cfg,strategy,output/"profiles")
            plans.append(plan)
            joins=[op["join_type"] for op in plan["operators"] if op.get("join_type")]
            runs.append(dict(id=cfg["id"],scope="task" if cfg["scope"] else "catalogue",
                       task=scope["suite"]+"/"+scope["task_id"] if cfg["scope"] else "",
                       k=cfg["k"],mode=cfg["mode"],threads=1,scope_frames=cfg["scope_frames"],**verified,
                       strategy=strategy,**timed[strategy],frame_rows_scanned=plan["frame_rows_scanned"],
                       summary_rows_scanned=sum(op["rows"] for op in plan["operators"] if op["phase"]=="strategy"
                           and (op["table"] or "").split(".")[-1]=="traj_index" and op["type"]=="TABLE_SCAN"),
                       strategy_joins=", ".join(joins)))
    return runs,raw,plans


def paired_http_statistics(samples):
    """Percentile bootstrap by paired trial, with endpoints stratified by rule."""
    result=[]
    for key in sorted({r["id"] for r in samples}):
        group=sorted((r for r in samples if r["id"]==key),key=lambda r:r["rep"])
        assert len(group)==30
        rng=random.Random(f"{SEED}/http-delta/{key}")
        old=[r["old_http_ms"] for r in group];new=[r["fixed_http_ms"] for r in group]
        draws=[]
        for _ in range(2000):
            pairs=rng.choices(range(len(group)),k=len(group))
            draws.append(quant([new[i] for i in pairs],.95)-quant([old[i] for i in pairs],.95))
        result.append(dict(id=key,paired_trials=len(group),old_http_p95=quant(old,.95),fixed_http_p95=quant(new,.95),
                     old_sql_p95=quant([r["old_sql_ms"] for r in group],.95),
                     fixed_sql_p95=quant([r["fixed_sql_ms"] for r in group],.95),
                     delta_p95=quant(new,.95)-quant(old,.95),delta_ci_low=quant(draws,.025),delta_ci_high=quant(draws,.975)))
    return result
