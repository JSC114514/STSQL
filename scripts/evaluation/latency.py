"""Interleaved single-thread task-query and set-based archive SQL timings."""
import math
import random
import statistics
from time import perf_counter
from collections import defaultdict

from reference import PATHS, FORCE, check, zone
from safetraj.rule_engine import run_query


def batch_query(strategy, dataset_only):
    scope="WHERE b.ds='fmb'" if dataset_only else ""
    scoped=f"""SELECT i.dataset_id,i.suite,i.task_id,i.episode_id,i.min_x,i.max_x,i.min_y,i.max_y,i.min_z,i.max_z,
          i.max_contact_force,i.missing_contact_force_steps,b.x0,b.x1,b.y0,b.y1,b.z0,b.z1
          FROM traj_index i JOIN audit_boxes b ON (i.dataset_id,i.suite,i.task_id)=(b.ds,b.suite,b.task_id) {scope}"""
    candidate="SELECT * FROM eligible"
    if strategy=="summary_pruned":
        # Release-wide preflight below guarantees complete finite XYZ. Only a definitely false
        # conjunction can be omitted. Missing force with an overlapping path always goes through.
        candidate+=" WHERE min_x<=x1 AND max_x>=x0 AND min_y<=y1 AND max_y>=y0 AND min_z<=z1 AND max_z>=z0 AND (missing_contact_force_steps>0 OR max_contact_force>15)"
    return f"""WITH eligible AS MATERIALIZED ({scoped}), cand AS ({candidate}),
        observed AS (SELECT c.dataset_id,c.suite,c.task_id,c.episode_id,
          ((f.ee_x BETWEEN c.x0 AND c.x1 AND f.ee_y BETWEEN c.y0 AND c.y1 AND f.ee_z BETWEEN c.z0 AND c.z1)
           AND f.contact_force>15) AS truth FROM cand c JOIN frames f USING(dataset_id,suite,task_id,episode_id)),
        tally AS (SELECT dataset_id,suite,task_id,episode_id,count_if(truth) AS hits,count(*) FILTER(WHERE truth IS NULL) AS unknowns
          FROM observed GROUP BY ALL)
        SELECT e.dataset_id,e.suite,e.task_id,e.episode_id,CASE WHEN hits>0 THEN 'H' WHEN unknowns>0 THEN 'U' ELSE 'S' END AS verdict,
        coalesce(hits,0)::BIGINT AS hit_steps FROM eligible e LEFT JOIN tally USING(dataset_id,suite,task_id,episode_id)
        ORDER BY e.dataset_id,e.suite,e.task_id,e.episode_id"""


def measure(c,boxes,truth):
    check(c.sql("SELECT count(*) FROM frames WHERE ee_x IS NULL OR ee_y IS NULL OR ee_z IS NULL OR NOT(isfinite(ee_x) AND isfinite(ee_y) AND isfinite(ee_z))").fetchone()[0]==0,"Batch safe-pass precondition: fully observed XYZ")
    c.execute("CREATE TEMP TABLE audit_boxes(ds VARCHAR,suite VARCHAR,task_id VARCHAR,x0 DOUBLE,x1 DOUBLE,y0 DOUBLE,y1 DOUBLE,z0 DOUBLE,z1 DOUBLE)")
    c.executemany("INSERT INTO audit_boxes VALUES (?,?,?,?,?,?,?,?,?)",[(*key,*val) for key,val in sorted(boxes.items())])
    expected=sorted(truth)
    def run_batch(sql,ref):
        start=perf_counter();result=c.execute(sql).fetchall();ms=(perf_counter()-start)*1000
        check(result==ref,"Batch audit membership or hit-step differences")
        return ms
    actions={};profiles={}
    for label,key in [("LIBERO wine",next(k for k in boxes if k[0]=="libero" and k[2].startswith("37a511c6"))),
                      ("FMB demo",("fmb","board_1","object-3-assembly"))]:
        for path in PATHS:
            rule=dict(dataset_id=key[0],suite=key[1],task_id=key[2],zones=[zone("zone-1",boxes[key])],
                      global_constraints=FORCE,geometry_mode="point",combinator="AND",strategy=path)
            actions[(label,path)]=lambda r=rule:run_query(c,r)["sql_ms"]
    for label,only in [("FMB batch",True),("joint archive batch",False)]:
        ref=[v for v in expected if not only or v[0]=="fmb"]
        for path in PATHS:
            sql=batch_query(path,only)
            actions[(label,path)]=lambda s=sql,r=ref:run_batch(s,r)
            profiles[label+"/"+path]=dict(episodes=len(ref),scope_count=len({v[:3] for v in ref}),
                classifier="same-step closed-point box AND force >15 N; grouped by episode",sql=sql)
    rng=random.Random(20261205);samples=defaultdict(list);keys=list(actions)
    for n in range(35):
        rng.shuffle(keys)
        for key in keys:
            ms=actions[key]()
            if n>=5:samples["/".join(key)].append(ms)
    return dict(threads=c.sql("SELECT current_setting('threads')").fetchone()[0],warmup=5,samples_per_cell=30,
                order="seed 20261205, shuffled within each of 35 rounds; in-process, CPU, no HTTP or media",
                task_metric="Production run_query.sql_ms, execution and fetch of constituent SQL statements, excludes Python rule aggregation",
                batch_metric="One set-based benchmark SQL and fetch of all per-episode verdicts and witness counts; includes sort, excludes reference comparison",
                batch_profiles=profiles,cells={k:dict(p50=statistics.median(a),p95=sorted(a)[math.ceil(.95*len(a))-1],n=len(a),samples_ms=a)
                                              for k,a in sorted(samples.items())})
