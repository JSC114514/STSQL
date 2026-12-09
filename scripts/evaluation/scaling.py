"""Rebuild the 10,000-episode translated LIBERO benchmark in a temporary directory."""
from collections import defaultdict
from pathlib import Path
import json
import random
import statistics
import tempfile
import time

import duckdb
from safetraj.adapters.base import sql_text
from safetraj.rule_engine import _box_overlap, _point, _segment

SEED = 20261130


def derivations(rows):
    """Largest remainders across tasks, shuffled without replacement within each parent cycle."""
    groups=defaultdict(list)
    for row in rows:
        groups[row[:2]].append(row)
    count=8307
    quotas={key:len(group)*count//len(rows) for key,group in groups.items()}
    ranking=sorted(groups,key=lambda key:(-(len(groups[key])*count % len(rows)),key))
    for key in ranking[:count-sum(quotas.values())]:
        quotas[key]+=1
    rng=random.Random(SEED)
    output=[]
    for key,parents in sorted(groups.items()):
        low=[min(row[3+2*a] for row in parents) for a in range(3)]
        high=[max(row[4+2*a] for row in parents) for a in range(3)]
        pool=[]
        for _ in range(quotas[key]):
            if not pool:
                pool=parents.copy()
                rng.shuffle(pool)
            row=pool.pop()
            delta=[rng.uniform(max(-.15,low[a]-row[3+2*a]),min(.15,high[a]-row[4+2*a])) for a in range(3)]
            output.append((f"derived/{len(output)+1:05d}",row[2],True,*delta))
    return output


def rule_cte(zones):
    fields="zone_id,x0,x1,y0,y1,z0,z1"
    row="(?::VARCHAR,"+",".join(["?::DOUBLE"]*6)+")"
    sql="WITH zones("+fields+") AS (VALUES "+",".join([row]*len(zones))+") "
    params=[v for i,z in enumerate(zones,1) for v in (f"zone-{i}",*z)]
    return sql,params


def build_catalog(db, source, path):
    db.execute(f"ATTACH {sql_text(source)} AS prod (READ_ONLY)")
    parents = db.sql("""SELECT suite, task_id, episode_id, min_x, max_x, min_y, max_y, min_z, max_z
                        FROM prod.traj_index WHERE dataset_id='libero' ORDER BY 1,2,3""").fetchall()
    if len(parents) != 1693:
        raise ValueError("The scaling experiment requires the 1,693 recorded LIBERO episodes")
    db.execute("""CREATE TEMP TABLE mapping(episode_id VARCHAR, parent_episode_id VARCHAR,
                derived BOOLEAN, dx DOUBLE, dy DOUBLE, dz DOUBLE)""")
    db.execute("""INSERT INTO mapping SELECT episode_id, episode_id, false, 0, 0, 0
                  FROM prod.episodes WHERE dataset_id='libero'""")
    db.executemany("INSERT INTO mapping VALUES (?,?,?,?,?,?)", derivations(parents))
    db.execute("""CREATE TABLE episodes AS SELECT e.suite, e.task_id, m.*, e.num_frames
                  FROM mapping m JOIN prod.episodes e ON e.episode_id=m.parent_episode_id
                  WHERE e.dataset_id='libero' ORDER BY e.suite,e.task_id,m.episode_id""")
    coordinates = ", ".join(f"f.{prefix}{axis}+m.d{axis} AS {prefix}{axis}"
                            for prefix in ("ee_", "prev_") for axis in "xyz")
    db.execute(f"""CREATE TABLE frames AS SELECT f.suite, f.task_id, m.episode_id, f.step,
                 {coordinates}, f.step_disp, f.jerk_step, f.finger_l, f.finger_r, f.gripper_width
                 FROM prod.frames f JOIN mapping m ON m.parent_episode_id=f.episode_id
                 WHERE f.dataset_id='libero' ORDER BY f.suite,f.task_id,m.episode_id,f.step""")
    db.execute("CHECKPOINT")
    before = path.stat().st_size
    start = time.perf_counter()
    db.execute("""CREATE TABLE traj_index AS SELECT suite,task_id,episode_id,
                min(ee_x) min_x, max(ee_x) max_x, min(ee_y) min_y, max(ee_y) max_y,
                min(ee_z) min_z, max(ee_z) max_z, max(step_disp) max_step_disp,
                max(jerk_step) max_jerk_step FROM frames GROUP BY ALL ORDER BY suite,task_id,episode_id""")
    db.execute("CHECKPOINT")
    return {"index_seconds": time.perf_counter() - start, "index_bytes": path.stat().st_size - before}


def trial(db, boxes, mode, method):
    prefix, params = rule_cte(boxes)
    candidates = "SELECT DISTINCT t.episode_id FROM traj_index t CROSS JOIN zones r WHERE " + _box_overlap()
    join = ""
    if method == "python_ids":
        ids = db.execute(prefix + candidates + " ORDER BY t.episode_id", params).fetchall()
        join = " SEMI JOIN unnest(?::VARCHAR[]) candidate(episode_id) USING (episode_id) "
        params.append([row[0] for row in ids])
    elif method == "summary_pruned":
        prefix += ", candidates AS MATERIALIZED (" + candidates + ") "
        join = " SEMI JOIN candidates USING (episode_id) "
    predicate = _point("ee_") if mode == "point" else _segment()
    sql = (prefix + "SELECT f.episode_id, f.step, r.zone_id FROM frames f" + join +
           " CROSS JOIN zones r WHERE " + predicate + " ORDER BY f.episode_id, f.step, r.zone_id")
    return db.execute(sql, params).fetchall()


def compare(db, boxes, mode, methods, warmups, repetitions, expected_hits):
    reference = trial(db, boxes, mode, "full_scan")
    hit_episodes = len({row[0] for row in reference})
    if hit_episodes != expected_hits:
        raise AssertionError(f"{mode}: unexpected hit count {hit_episodes}")
    samples = defaultdict(list)
    cte, params = rule_cte(boxes)
    candidates = "SELECT DISTINCT t.episode_id FROM traj_index t CROSS JOIN zones r WHERE " + _box_overlap()
    ids = [row[0] for row in db.execute(cte + candidates + " ORDER BY t.episode_id", params).fetchall()]
    diagnostic = cte + "SELECT count(*) FROM (" + candidates + ") AS possible"
    controls = {"bound_length": "SELECT array_length(?::VARCHAR[])",
                "bound_unnest": "SELECT count(*) FROM unnest(?::VARCHAR[])"}
    seed = (f"{SEED}:diagnosis:n10000-k1-t20-point-j1" if mode == "point"
            else f"{SEED}/scope-catalogue-k2-segment")
    rng = random.Random(seed)
    for i in range(warmups + repetitions):
        order = list(methods)
        if mode == "point":
            order.extend(controls)
        rng.shuffle(order)
        for method in order:
            if method in controls:
                count = db.execute(controls[method], [ids]).fetchone()[0]
                if count != len(ids):
                    raise AssertionError("Incomplete candidate list in the binding control")
                continue
            # In the segment experiment both paths pay the same funnel diagnostic.
            # The published strategy-only timer starts immediately after this query.
            if mode == "segment":
                db.execute(diagnostic, params).fetchone()
            start = time.perf_counter()
            rows = trial(db, boxes, mode, method)
            elapsed = (time.perf_counter() - start) * 1000
            if rows != reference:
                raise AssertionError(f"{mode}: ordered evidence differs for {method}")
            if i >= warmups:
                samples[method].append(elapsed)
    return {"hit_episodes": hit_episodes, "candidates": len(ids), "ordered_triples": len(reference),
            "samples_ms": samples,
            "p50_ms": {k: statistics.median(values) for k, values in samples.items()}}



def benchmark(source):
    # The single-box bounds are the frozen 20% calibration from the recorded workload.
    point = [[-0.3238650928863106, -0.05613490711368943, -0.21386509288631056,
              0.05386509288631057, 0.8879677486406614, 1.0720322513593386]]
    with tempfile.TemporaryDirectory(prefix="stsql-scaling-") as folder:
        path = Path(folder) / "scaling.duckdb"
        with duckdb.connect(str(path), config={"threads": 1}) as db:
            output = build_catalog(db, source, path)
            output["episodes"], output["steps"] = db.sql("SELECT count(*), sum(num_frames) FROM episodes").fetchone()
            if (output["episodes"], output["steps"]) != (10000, 1615438):
                raise AssertionError("Scaling inventory differs from the published workload")
            preset, = db.sql("""SELECT boxes_json FROM prod.presets WHERE dataset_id='libero'
                                AND suite='goal' AND starts_with(task_id, '37a511c6')""").fetchone()
            output["point"] = compare(db, point, "point", ["python_ids", "summary_pruned"], 3, 10, 2000)
            output["segment"] = compare(db, json.loads(preset)[:2], "segment",
                                        ["full_scan", "summary_pruned"], 5, 30, 653)
    return output
