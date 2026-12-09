"""Independent scalar checks and controlled missing-observation fixtures for the public archives."""
import math
from collections import Counter

import duckdb

from safetraj.adapters.base import sql_text
from safetraj.query_model import PolicyQuery
from safetraj.rule_engine import run_query

DEMO = ("board_1", "object-3-assembly")
PATHS = ("full_scan", "summary_pruned")
MODES = ("point", "segment")
OPS = ("OR", "AND")
FORCE = {"require_contact_force": True, "contact_force_threshold_n": 15.0}
GROUPS = ("compliant", "violating", "unknown")


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def counts(result):
    return {k:result["funnel"][k] for k in ("H","U","S")}


def rows_for(result):
    return {r["episode_id"]:r for group in result["partitions"].values() for r in group}


def paired(db, query):
    a,b = [run_query(db,dict(query,strategy=strategy)) for strategy in PATHS]
    for key in ("partitions","sql_where_baseline_summary","naive_baseline_summary","baseline_comparison","rule_version_hash"):
        check(a[key]==b[key],f"Strategy changed {key}: {query}")
    check(sum(counts(a).values())==a["funnel"]["E"]==len(rows_for(a)),"Partition conservation")
    return a

def zone(label, bounds, max_disp=None, **extra):
    result = {"zone_id": label, "name": label, "enabled": True, "bounds": bounds,
              "type": "keep_out" if max_disp is None else "speed_zone"}
    if max_disp is not None:
        result["max_disp"] = max_disp
    return {**result, **extra}


def evidence(result):
    parts = result["partitions"]
    f = result["funnel"]
    ids = {name: [row["episode_id"] for row in parts[name]] for name in GROUPS}
    for name, group in zip(GROUPS, "SHU", strict=True):
        check(ids[name] == sorted(set(ids[name])) and len(ids[name]) == f[group], f"membership {name}")
    all_ids = sum(ids.values(), [])
    check(len(set(all_ids)) == len(all_ids) == f["E"], "overlapping or missing partitions")
    check(f["E"] == f["S"] + f["H"] + f["U"] and f["E_elig"] == f["S"] + f["H"], "E conservation")
    check(f["S_fast"] + f["C"] == f["E_elig"] and f["S"] == f["S_fast"] + len(result["false_positives"]),
            "candidate conservation")
    check(set(result["false_positives"]) <= set(ids["compliant"]), "false-positive leaked into H/U")
    triples = set()
    for row in parts["violating"]:
        produced_zones = set()
        for interval in row["intervals"]:
            z = interval["zone_id"]
            start, end = interval["start_step"], interval["end_step"]
            check(0 <= start <= end < row["num_frames"], f"bad interval {interval}")
            if interval["match_kind"] == "segment_crossing":
                check(interval["is_interpolated"] and start > 0 and
                        interval["endpoint_steps"] == [start - 1, end], "lost segment endpoints")
            if interval["is_interpolated"]:
                geometry = interval["endpoint_mapping"]
                check(geometry["end_steps"] == [start, end] and geometry["offsets"] == [-1, 0]
                        and geometry["first_pair"] == [start-1, start]
                        and geometry["last_pair"] == [end-1, end], "invalid compressed step pairs")
            for step in range(start, end + 1):
                item = (row["episode_id"], step, z)
                check(item not in triples, f"duplicate evidence {item}")
                triples.add(item)
            produced_zones.add(z)
        check(sorted(produced_zones) == sorted(row["zone_ids"]), "zone attribution")
    unique_steps = {(eid, step) for eid, step, _ in triples}
    check(f["hit_frames"] == len(unique_steps), "overlapping zones counted frames twice")
    return ids, triples


def compare(conn, rule, expected=None):
    results = [run_query(conn, PolicyQuery.model_validate({**rule, "strategy": path}))
               for path in ("full_scan", "summary_pruned")]
    ids_a, a = evidence(results[0])
    ids_b, b = evidence(results[1])
    check(not (a - b or b - a) and ids_a == ids_b, f"dual-path differences: {list(a ^ b)[:4]}")
    check(results[0]["partitions"] == results[1]["partitions"], "partition ordering or bound evidence differs")
    check(results[0]["false_positives"] == results[1]["false_positives"] and
            results[0]["query_meta"]["rule_version_hash"] == results[1]["query_meta"]["rule_version_hash"],
            "strategy altered semantic identity or false positives")
    if expected is not None:
        check(a == expected, f"independent oracle difference {list(a ^ expected)[:6]}")
    return results[0], a


def intersects(p, q, bounds, use_segment):
    """与引擎独立的 Python 标量真值：先验点或逐轴裁剪闭线段。"""
    if not use_segment:
        return all(bounds[2*i] <= q[i] <= bounds[2*i+1] for i in range(3))
    low, high = 0.0, 1.0
    for i, (start, stop) in enumerate(zip(p, q, strict=True)):
        lo, hi = bounds[2*i:2*i+2]
        delta = stop - start
        if delta == 0:
            if not lo <= start <= hi:
                return False
            continue
        left, right = sorted(((lo - start) / delta, (hi - start) / delta))
        low, high = max(low, left), min(high, right)
        if low > high:
            return False
    return True


def truth(rows, zones, mode):
    triples = set()
    for eid, step, x, y, z, px, py, pz, disp, jerk in rows:
        cur = (x, y, z)
        prev = (px, py, pz) if step else cur
        for area in zones:
            if not area.get("enabled", True):
                continue
            if area["type"] == "speed_zone":
                exceeds = disp is not None and disp > area["max_disp"]
                if area.get("max_jerk") is not None:
                    exceeds |= jerk is not None and jerk > area["max_jerk"]
                if not exceeds:
                    continue
            if intersects(prev, cur, area["bounds"], mode == "segment"):
                triples.add((eid, step, area["zone_id"]))
    return triples

def combine(a,b,op):
    if op=="AND":
        return False if False in (a,b) else None if None in (a,b) else True
    return True if True in (a,b) else None if None in (a,b) else False


def scalar_record(samples, bounds, threshold, mode, op):
    previous=None;steps=[];true=set();inside_forces=[];cells=Counter();force_hits={};certain=set()
    for step,(p,f) in enumerate(samples):
        geom=None if p is None or (mode=="segment" and step and previous is None) else intersects(
            previous if step else p,p,bounds,mode=="segment")
        high=None if f is None else f>threshold
        joint=combine(geom,high,op); steps.append(joint)
        cells[(geom,high)]+=1
        if geom is True and f is not None:inside_forces.append((step,f))
        if high is True:force_hits[step]=f
        if joint is True:
            certain.add(step)
            if geom is True:true.add((step,"zone-1"))
            if high is True:true.add((step,"contact_force"))
        previous=p
    return ("H" if True in steps else "U" if None in steps or not steps else "S",
            true,inside_forces,cells,force_hits,certain)


def check_scalar(db, scope, samples, bounds, threshold, mode, op):
    g=dict(require_contact_force=True,contact_force_threshold_n=threshold)
    q=dict(**scope,zones=[zone("zone-1",bounds)],global_constraints=g,geometry_mode=mode,combinator=op)
    r=paired(db,q);machine=rows_for(r);where_hits=0
    check(set(machine)==set(samples),"Source/scope membership")
    checked={}
    for eid,src in samples.items():
        reference=scalar_record(src,bounds,threshold,mode,op)
        verdict,expected,_,_,force_hits,certain=reference
        row=machine[eid]; check(row["rule_verdict"]==verdict,f"{eid}/{mode}/{op}: expected {verdict}")
        actual={(s,i['zone_id']) for i in row["intervals"] for s in range(i["start_step"],i["end_step"]+1)}
        check(actual==expected,f"Bidirectional scalar evidence difference {eid}: {len(actual^expected)}")
        force_clause=next(c for c in row["clause_results"] if c["clause_id"]=="contact_force")
        for intervals,allowed in [(force_clause["hit_intervals"],set(force_hits)),
                ([i for i in row["intervals"] if i["zone_id"]=="contact_force"],set(force_hits)&certain)]:
            flattened=set()
            for iv in intervals:
                run=range(iv["start_step"],iv["end_step"]+1);flattened.update(run)
                check(math.isclose(iv["peak_contact_force_n"],max(force_hits[k] for k in run),abs_tol=1e-11),
                      "Interval peak not bound to its measured samples")
            check(flattened==allowed,"Force interval endpoints differ")
        checked[eid]=reference;where_hits+=bool(certain)
    check(r["sql_where_baseline_summary"]=={"H":where_hits,"U":0,"S":len(samples)-where_hits},"WHERE control")
    return r,checked


def libero_matrix(db):
    matrix=[]
    for suite,task in db.sql("SELECT suite,task_id FROM tasks WHERE dataset_id='libero' ORDER BY 1,2").fetchall():
        rows=db.execute("""SELECT episode_id,step,ee_x,ee_y,ee_z,prev_x,prev_y,prev_z,step_disp,jerk_step
            FROM frames WHERE dataset_id='libero' AND suite=? AND task_id=? ORDER BY 1,2""",[suite,task]).fetchall()
        core=[]
        for j in range(2,5):
            vs=sorted(r[j] for r in rows);core.extend([vs[len(vs)//4],vs[3*len(vs)//4]])
        narrow=core.copy(); mid=sum(core[:2])/2; narrow[:2]=[mid-.005,mid+.005]
        areas=[zone("core",core),zone("speed",narrow,.010,max_jerk=.004),zone("duplicate",narrow),
               zone("dormant",[-10,10]*3,enabled=False),zone("outside",[9,10]*3)]
        for mode in MODES:
            _, got=compare(db,dict(dataset_id="libero",suite=suite,task_id=task,zones=areas,geometry_mode=mode),
                           truth(rows,areas,mode))
            matrix.append(dict(suite=suite,task_id=task,geometry=mode,triples=len(got),
                               full_minus_pruned=0,pruned_minus_full=0,against_scalar=0))
    check(len(matrix)==80,"Incomplete geometric regression")
    return matrix

def single_clause(c,scope,data,bounds,force_only):
    rule=dict(**scope,zones=[] if force_only else [zone("zone-1",bounds)],global_constraints=FORCE if force_only else {},
              geometry_mode="point",combinator="OR")
    result=paired(c,rule);rows=rows_for(result)
    check(set(rows)==set(data),"Single-clause membership")
    for eid,samples in data.items():
        hits=set();unknown=False
        for k,(pos,f) in enumerate(samples):
            value=(None if f is None else f>15) if force_only else (None if pos is None else all(bounds[2*i]<=v<=bounds[2*i+1] for i,v in enumerate(pos)))
            if value is None:unknown=True
            elif value:hits.add((k,"contact_force" if force_only else "zone-1"))
        verdict="H" if hits else "U" if unknown else "S"
        row=rows[eid];actual={(k,s["zone_id"]) for s in row["intervals"] for k in range(s["start_step"],s["end_step"]+1)}
        check(actual==hits and row["rule_verdict"]==verdict,"Single-clause evidence symmetric difference: "+eid)
    return result

def sampled_episodes(db,ds,suite,task):
    length=db.execute("SELECT episode_id,num_frames FROM episodes WHERE dataset_id=? AND suite=? AND task_id=? ORDER BY 1",[ds,suite,task]).fetchall()
    records={eid:[(None,None)]*n for eid,n in length}
    for eid,k,x,y,z,f in db.execute("SELECT episode_id,step,ee_x,ee_y,ee_z,contact_force FROM frames WHERE dataset_id=? AND suite=? AND task_id=? ORDER BY 1,2",[ds,suite,task]).fetchall():
        records[eid][k]=(None if None in (x,y,z) else (x,y,z),f)
    return records


def mixed_real(database, bounds, demo):
    # All positions, forces and episode IDs are copied from real board-1 recordings.
    # Only visibility is varied. The source connection and release DB stay read-only.
    ids=[demo["hit"]["episode_id"],demo["low"]["episode_id"],demo["another_hit"],demo["around"]]
    check(len(set(ids))==4,"Mixed-control roles overlap")
    with duckdb.connect(config={"threads":1}) as c:
        c.execute(f"ATTACH {sql_text(database)} AS src (READ_ONLY)")
        for table in ("datasets","dataset_capabilities","tasks","episodes","frames","traj_index"):
            if table in ("datasets","dataset_capabilities"):where=" WHERE dataset_id='fmb'";args=[]
            elif table=="tasks":where=" WHERE dataset_id='fmb' AND suite=? AND task_id=?";args=list(DEMO)
            else:where=" WHERE dataset_id='fmb' AND episode_id=ANY(?)";args=[ids]
            c.execute(f"CREATE TABLE {table} AS SELECT * FROM src.{table}"+where,args)
        scope=dict(dataset_id="fmb",suite=DEMO[0],task_id=DEMO[1])
        c.execute("UPDATE frames SET force_xyz=NULL,contact_force=NULL WHERE episode_id IN (?,?)",ids[2:])
        subcases={}
        for label in ("two_hidden","within_episode_mask","missing_sample"):
            if label=="within_episode_mask":
                c.execute("UPDATE frames SET force_xyz=NULL,contact_force=NULL WHERE episode_id=? AND step=?",[ids[1],demo["low"]["step"]])
            if label=="missing_sample":
                k=demo["hit"]["peak_step"]
                c.execute("DELETE FROM frames WHERE episode_id=? AND step=?",[ids[0],k])
                c.execute("UPDATE frames SET prev_x=NULL,prev_y=NULL,prev_z=NULL,prev_xyz=NULL,step_disp=NULL WHERE episode_id=? AND step=?",[ids[0],k+1])
            samples=sampled_episodes(c,"fmb",*DEMO)
            for mode in MODES:
                for op in OPS:
                    res,ref=check_scalar(c,scope,samples,bounds,15.,mode,op)
                    if mode=="point" and op=="AND":
                        check(ref[ids[0]][0]=="H" and ref[ids[1]][0]==("S" if label=="two_hidden" else "U")
                               and ref[ids[2]][0]=="U" and ref[ids[3]][0]=="S","Mixed controls do not discriminate")
                    subcases["/".join([label,mode,op])]={k:res["funnel"][k] for k in ("H","U","S")}
        return dict(source_episode_ids=ids,source="Actual board1/object3 trajectories; only masked observations and one withheld sample in an isolated memory database",
                    cases=subcases,configurations=len(subcases),bidirectional_differences=0)
