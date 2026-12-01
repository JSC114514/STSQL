"""Cross-task SQL microbenchmark. Task-bound user queries are measured separately over HTTP."""
from pathlib import Path
import json
import math
import random
import time

from safetraj.rule_engine import _box_overlap, _point, _segment
from stage3_catalog import SEED

CENTERS=((-0.19,-0.08,0.98),(-0.04,0.14,1.10),(0.10,-0.12,1.02),(0.00,0.03,0.91),(-0.15,0.04,1.19))
HALF=(.080,.080,.055)
TARGETS=(0,1,5,20,50)
STRATEGIES=("full_scan","summary_pruned")


def boxes(centers,scale):
    return [[float(c+sign*h*scale) for c,h in zip(center,HALF) for sign in (-1,1)] for center in centers]


def calibrate(conn, size):
    """Order statistic of each episode's closest sample; no timing enters workload selection."""
    workload=[]
    for k in (1,3,5):
        distances=[]
        for center in CENTERS[:k]:
            terms=[f"abs((ee_{a}-{v!r})/{h})".replace("--","- -") for a,v,h in zip("xyz",center,HALF)]
            distances.append("greatest("+",".join(terms)+")")
        expr=distances[0] if k==1 else "least("+",".join(distances)+")"
        ordered=[r[0] for r in conn.execute(f"SELECT min({expr}) radius FROM frames GROUP BY episode_id ORDER BY radius").fetchall()]
        assert len(ordered)==size
        for target in TARGETS:
            if target==0:
                coords=boxes([(2+i,2,2) for i in range(k)],1)
            else:
                rank=max(1,round(size*target/100))
                radius=(ordered[rank-1]+ordered[rank])/2+1e-12
                coords=boxes(CENTERS[:k],radius)
            workload.append(dict(size=size,k=k,target_pct=target,case="matrix",boxes=coords))
    # Separate adversarial case: fixed 2 mm cubes, chosen by candidate/hit counts alone.
    choices=[]
    for x in (-.23,-.12,-.01,.10):
        for y in (-.12,.02,.16):
            for z in (.93,1.08):
                coords=[[x-.001,x+.001,y-.001,y+.001,z-.001,z+.001]]
                cfg={"boxes":coords,"mode":"point"}
                count=candidate_count(conn,cfg)
                if not count: continue
                hits=exact(conn,cfg,"full_scan")
                h=len({r[0] for r in hits})
                choices.append(((h==0,(count-h)/count,count),coords))
    assert choices
    coords=max(choices,key=lambda item:item[0])[1]
    workload.append(dict(size=size,k=1,target_pct=None,case="false_positive",boxes=coords))
    return workload


def rule_cte(zones):
    fields="zone_id,x0,x1,y0,y1,z0,z1"
    row="(?::VARCHAR,"+",".join(["?::DOUBLE"]*6)+")"
    sql="WITH zones("+fields+") AS (VALUES "+",".join([row]*len(zones))+") "
    params=[v for i,z in enumerate(zones,1) for v in (f"zone-{i}",*z)]
    return sql,params


def scope_filter(config, alias, params):
    scope=config.get("scope")
    if scope is None:
        return ""
    params.extend([scope["suite"],scope["task_id"]])
    return f"{alias}.suite=? AND {alias}.task_id=? AND "


def summary_relation(config, params):
    predicate=scope_filter(config,"t",params)+_box_overlap()
    return "SELECT DISTINCT t.episode_id FROM traj_index t CROSS JOIN zones r WHERE "+predicate


def candidate_count(conn, config):
    prefix,params=rule_cte(config["boxes"])
    relation=summary_relation(config,params)
    return conn.execute(prefix+"SELECT count(*) FROM ("+relation+") AS possible",params).fetchall()[0][0]


def exact(conn, config, strategy):
    prefix,params=rule_cte(config["boxes"])
    join=""
    if strategy=="summary_pruned":
        prefix+=", candidates AS MATERIALIZED ("+summary_relation(config,params)+") "
        join=" SEMI JOIN candidates USING (episode_id) "
    geom=_point("ee_") if config["mode"]=="point" else _segment()
    where=scope_filter(config,"f",params)
    sql=(prefix+"SELECT f.episode_id,f.step,r.zone_id FROM frames f"+join+
         " CROSS JOIN zones r WHERE "+where+geom+" ORDER BY f.episode_id,f.step,r.zone_id")
    return conn.execute(sql,params).fetchall()


def execute(conn,config,strategy):
    # Both paths pay for the identical scalar funnel diagnostic in total SQL. Strategy
    # time covers the entire exact statement including the pruning CTE and fetchall.
    start=time.perf_counter_ns()
    count=candidate_count(conn,config)
    after_diagnostic=time.perf_counter_ns()
    hits=exact(conn,config,strategy)
    end=time.perf_counter_ns()
    return hits,count,(end-after_diagnostic)/1e6,(end-start)/1e6


def validate(conn,config):
    full,count,*_=execute(conn,config,"full_scan")
    pruned,other,*_=execute(conn,config,"summary_pruned")
    assert count==other
    a,b=set(full),set(pruned)
    assert a==b and len(a)==len(full) and full==pruned
    e=config.get("eligible_episodes",config["size"])
    h=len({r[0] for r in full})
    assert 0<=h<=count<=e
    return dict(E=e,C=count,H=h,S=e-h,S_fast=e-count,U=0,triples=len(full),full_minus_pruned=len(a-b),
                pruned_minus_full=len(b-a),actual_hit_rate=h/e,candidate_rate=count/e,fast_rate=(e-count)/e,
                fp_exclusion_rate=(count-h)/count if count else None)


def quant(values,p):
    ordered=sorted(values)
    x=(len(ordered)-1)*p
    lo=math.floor(x)
    return ordered[lo]+(x-lo)*(ordered[math.ceil(x)]-ordered[lo])


def measure(conn,config,raw):
    rng=random.Random(f"{SEED}/{config['id']}")
    by={s:[] for s in STRATEGIES}
    # Randomized paired blocks keep cache state and thermal drift comparable.
    for i in range(-5,30):
        order=list(STRATEGIES)
        rng.shuffle(order)
        for slot,s in enumerate(order):
            hits,_,strategy_ms,sql_ms=execute(conn,config,s)
            if i>=0:
                row=dict(id=config["id"],rep=i+1,slot=slot+1,strategy=s,
                         strategy_sql_ms=strategy_ms,sql_ms=sql_ms,n_triples=len(hits))
                by[s].append(row)
                raw.append(row)
    return {s:{key+"_"+q:quant([v[key] for v in by[s]],prob)
               for key in ("strategy_sql_ms","sql_ms") for q,prob in (("p50",.5),("p95",.95))}
            for s in STRATEGIES}


def profile(conn,config,strategy,directory):
    directory.mkdir(parents=True,exist_ok=True)
    operators=[]
    def capture(phase,func):
        path=directory/(config["id"]+"-"+strategy+"-"+phase+".json")
        safe=str(path.resolve()).replace("'","''")
        conn.execute(f"SET profiling_output='{safe}'")
        conn.execute("PRAGMA enable_profiling='json'")
        try: rows=func()
        finally: conn.execute("PRAGMA disable_profiling")
        def walk(node):
            if "operator_type" in node:
                operators.append(dict(phase=phase,type=node["operator_type"],name=node["operator_name"].strip(),
                                      table=node.get("extra_info",{}).get("Table"),
                                      join_type=node.get("extra_info",{}).get("Join Type"),rows=node["operator_rows_scanned"],
                                      output_rows=node["operator_cardinality"],ms=node["operator_timing"]*1000))
            for child in node.get("children",[]): walk(child)
        walk(json.loads(path.read_text(encoding="utf-8")))
        return rows
    capture("diagnostic",lambda:candidate_count(conn,config))
    capture("strategy",lambda:exact(conn,config,strategy))
    frames=sum(o["rows"] for o in operators if o["type"]=="TABLE_SCAN" and (o["table"] or "").split(".")[-1]=="frames")
    return {"id":config["id"],"strategy":strategy,"frame_rows_scanned":frames,"operators":operators}
