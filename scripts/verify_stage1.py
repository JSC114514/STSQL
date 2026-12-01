"""Stage 1 校验入口。生产库始终只读，反例在内存库，人工裁定写临时账本。"""
import argparse
from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

import duckdb
import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from check_stage1_assets import require, verify_assets
from safetraj.release_io import current_root
from safetraj.engine import run_query
from safetraj.query_model import Stage1Query

GOLD = {"goal": ((19, 17), (8, 28), (6, 30)), "spatial": ((24, 20), (7, 37)),
        "object": ((26, 18), (7, 37)), "10": ((17, 17), (6, 28))}
GOAL_BOX = [-0.18, -0.06, -0.20, -0.08, 1.22, 1.34]
GOAL = {"suite": "goal", "task_id": "37a511c6"}
GROUPS = ("compliant", "violating", "unknown")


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
        require(ids[name] == sorted(set(ids[name])) and len(ids[name]) == f[group], f"membership {name}")
    all_ids = sum(ids.values(), [])
    require(len(set(all_ids)) == len(all_ids) == f["E"], "overlapping or missing partitions")
    require(f["E"] == f["S"] + f["H"] + f["U"] and f["E_elig"] == f["S"] + f["H"], "E conservation")
    require(f["S_fast"] + f["C"] == f["E_elig"] and f["S"] == f["S_fast"] + len(result["false_positives"]),
            "candidate conservation")
    require(set(result["false_positives"]) <= set(ids["compliant"]), "false-positive leaked into H/U")
    triples = set()
    for row in parts["violating"]:
        produced_zones = set()
        for interval in row["intervals"]:
            z = interval["zone_id"]
            start, end = interval["start_step"], interval["end_step"]
            require(0 <= start <= end < row["num_frames"], f"bad interval {interval}")
            if interval["match_kind"] == "segment_crossing":
                require(interval["is_interpolated"] and start > 0 and
                        interval["endpoint_steps"] == [start - 1, end], "lost segment endpoints")
            if interval["is_interpolated"]:
                geometry = interval["endpoint_mapping"]
                require(geometry["end_steps"] == [start, end] and geometry["offsets"] == [-1, 0]
                        and geometry["first_pair"] == [start-1, start]
                        and geometry["last_pair"] == [end-1, end], "invalid compressed step pairs")
            for step in range(start, end + 1):
                item = (row["episode_id"], step, z)
                require(item not in triples, f"duplicate evidence {item}")
                triples.add(item)
            produced_zones.add(z)
        require(sorted(produced_zones) == sorted(row["zone_ids"]), "zone attribution")
    unique_steps = {(eid, step) for eid, step, _ in triples}
    require(f["hit_frames"] == len(unique_steps), "overlapping zones counted frames twice")
    return ids, triples


def compare(conn, rule, expected=None):
    results = [run_query(conn, Stage1Query.model_validate({**rule, "strategy": path}))
               for path in ("full_scan", "summary_pruned")]
    ids_a, a = evidence(results[0])
    ids_b, b = evidence(results[1])
    require(not (a - b or b - a) and ids_a == ids_b, f"dual-path differences: {list(a ^ b)[:4]}")
    require(results[0]["partitions"] == results[1]["partitions"], "partition ordering or bound evidence differs")
    require(results[0]["false_positives"] == results[1]["false_positives"] and
            results[0]["query_meta"]["rule_version_hash"] == results[1]["query_meta"]["rule_version_hash"],
            "strategy altered semantic identity or false positives")
    if expected is not None:
        require(a == expected, f"independent oracle difference {list(a ^ expected)[:6]}")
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


FRAME_SQL = """SELECT episode_id,step,ee_x,ee_y,ee_z,prev_x,prev_y,prev_z,step_disp,jerk_step
               FROM frames WHERE suite=? AND task_id=? ORDER BY episode_id,step"""


def inventory(conn):
    counts = conn.execute("""
        SELECT (SELECT count(*) FROM episodes), count(*),count(step_disp),count(jerk_step),
               (SELECT count(*) FROM tasks),(SELECT count(*) FROM traj_index) FROM frames
    """).fetchone()
    require(counts == (1693, 273465, 271772, 268386, 40, 1693), f"table counts {counts}")
    require(not conn.execute("SELECT 1 FROM information_schema.tables WHERE table_name='traj_chunks'").fetchall(),
            "chunk summaries are outside Stage 1")
    bad = conn.execute("""
        WITH ordered AS (SELECT *, lag(ee_x) OVER w AS x0,lag(ee_y) OVER w AS y0,lag(ee_z) OVER w AS z0,
              row_number() OVER w - 1 AS local_step FROM frames WINDOW w AS (PARTITION BY episode_id ORDER BY step))
        SELECT count(*) FROM ordered WHERE step!=local_step OR (step=0)!=(step_disp IS NULL)
        OR (step<3)!=(jerk_step IS NULL) OR prev_x IS DISTINCT FROM x0
        OR prev_y IS DISTINCT FROM y0 OR prev_z IS DISTINCT FROM z0
    """).fetchone()[0]
    require(bad == 0, f"predecessors or NULL boundaries: {bad}")
    bad_order = conn.execute("""
        SELECT count(*) FROM (SELECT rowid, row_number() OVER(ORDER BY suite,task_id,episode_id,step)-1 AS expected
        FROM frames) t WHERE rowid != expected
    """).fetchone()[0]
    require(bad_order == 0, f"physical clustering mismatches {bad_order}")
    caps = dict(conn.execute("SELECT signal,available FROM dataset_capabilities").fetchall())
    require(all(caps.get(k) is True for k in ("ee_pos_3d","step_disp","jerk","gripper_width","dual_rgb_video"))
            and all(caps.get(k) is False for k in ("contact_force","joint_torque","object_6dof_pose","held_object_truth")),
            "channel inventory")


def actual_matrix(conn):
    """四十任务分别运行 2 种几何语义，所有真实数据参加独立真值和双路径比较。"""
    inventory(conn)
    cases = []
    l2_count = 0
    tasks = conn.execute("SELECT suite,task_id FROM tasks ORDER BY suite,task_id").fetchall()
    for suite, tid in tasks:
        rows = conn.execute(FRAME_SQL, [suite, tid]).fetchall()
        limits = []
        for axis in range(2, 5):
            values = sorted(r[axis] for r in rows)
            limits.append([values[len(values)//4], values[3*len(values)//4]])
        core = [n for span in limits for n in span]
        narrow = list(core)
        middle = sum(core[:2]) / 2
        narrow[:2] = [middle - 0.005, middle + 0.005]
        zones = [zone("core", core), zone("speed", narrow, 0.010, max_jerk=0.004),
                 zone("duplicate-geometry", narrow), zone("dormant", [-10,10]*3, enabled=False),
                 zone("outside", [9,10]*3)]
        for mode in ("point", "segment"):
            rule = {"suite": suite, "task_id": tid, "zones": zones, "geometry_mode": mode}
            result, triples = compare(conn, rule, truth(rows, zones, mode))
            cases.append({"suite":suite,"task_id":tid,"mode":mode,"triples":len(triples),
                          "full_minus_pruned":0,"pruned_minus_full":0,
                          "oracle_difference":0,"funnel":result["funnel"]})
        base = {"suite":suite,"task_id":tid}
        no_zones, _ = compare(conn, base)
        require(no_zones["funnel"]["S"] == no_zones["funnel"]["E"] and not no_zones["l2_candidates"],
                "default/empty rule")
        release, _ = compare(conn, {**base,"l2_high_release":True})
        require(release["partitions"] == no_zones["partitions"], "L2 modified automatic verdict")
        l2_count += len(release["l2_candidates"])
    require(l2_count == 180, f"Stage 0 L2 replay: {l2_count} != 180")
    return cases, l2_count


def directed_fixture():
    """只在内存放入明确标作反例的点，生产表与真实样本分母不受影响。"""
    c = duckdb.connect(":memory:")
    task = "a" * 20
    c.execute("CREATE TABLE tasks(suite VARCHAR,task_id VARCHAR,task_prompt VARCHAR,table_z DOUBLE)")
    c.execute("INSERT INTO tasks VALUES ('goal',?,'directed test',0.0)", [task])
    c.execute("CREATE TABLE episodes(episode_id VARCHAR,suite VARCHAR,task_id VARCHAR,num_frames INTEGER,has_video BOOLEAN)")
    c.execute("""CREATE TABLE frames(episode_id VARCHAR,suite VARCHAR,task_id VARCHAR,step INTEGER,
        ee_x DOUBLE,ee_y DOUBLE,ee_z DOUBLE,prev_x DOUBLE,prev_y DOUBLE,prev_z DOUBLE,
        step_disp DOUBLE,jerk_step DOUBLE,gripper_width DOUBLE)""")
    c.execute("CREATE TABLE dataset_capabilities(signal VARCHAR,available BOOLEAN)")
    c.executemany("INSERT INTO dataset_capabilities VALUES (?,?)",
                  [(k,True) for k in ("ee_pos_3d","step_disp","jerk","gripper_width","dual_rgb_video")] +
                  [(k,False) for k in ("contact_force","joint_torque","object_6dof_pose","held_object_truth")])
    paths = {"slow-inside-fast-outside":[(0,0),(0.02,0),(1.02,0),(1.04,0)],
             "thin-crossing":[(-1,0),(1,0)],"tangent":[(-1,0.1),(1,0.1)],
             "outside-one-ulp":[(-1,math.nextafter(.1, math.inf)),(1,math.nextafter(.1, math.inf))],
             "around":[(-1,0),(-1,1),(1,1),(1,0)],"point-on-face":[(0,.1),(0,.1)]}
    for eid, coords in paths.items():
        p = [(float(x),float(y),1.) for x,y in coords]
        c.execute("INSERT INTO episodes VALUES (?,'goal',?,?,false)",[eid,task,len(p)])
        for i,cur in enumerate(p):
            old = p[i-1] if i else (None,None,None)
            disp = math.dist(cur,old) if i else None
            jerk = math.sqrt(sum((cur[k]-3*p[i-1][k]+3*p[i-2][k]-p[i-3][k])**2 for k in range(3))) if i>=3 else None
            c.execute("INSERT INTO frames VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      [eid,"goal",task,i,*cur,*old,disp,jerk,0.04])
    c.execute("""CREATE TABLE traj_index AS SELECT episode_id,suite,task_id,'directed test' AS task_prompt,
              min(ee_x) AS min_x,max(ee_x) AS max_x,min(ee_y) AS min_y,max(ee_y) AS max_y,
              min(ee_z) AS min_z,max(ee_z) AS max_z,max(step_disp) AS max_step_disp,
              max(jerk_step) AS max_jerk_step FROM frames GROUP BY ALL""")
    return c, {"suite":"goal","task_id":task}


def directed_tests():
    c, scope = directed_fixture()
    try:
        rows = c.execute(FRAME_SQL, list(scope.values())).fetchall()
        narrow = [-0.01,0.01,-.1,.1,.9,1.1]
        solid = zone("thin", narrow)
        speed = zone("buffer",[-.1,.1,-.1,.1,.9,1.1],.1)
        output = {}
        for mode in ("point","segment"):
            for kind,zones in (("thin",[solid]),("mixed",[solid,speed]),("speed",[speed]),
                               ("all",[zone("all",[-2,2]*3)]),("zero",[zone("far",[8,9]*3)])):
                r,t = compare(c,{**scope,"zones":zones,"geometry_mode":mode},truth(rows,zones,mode))
                output[f"{mode}-{kind}"] = {k:r["funnel"][k] for k in ("E","S","H","U","C","S_fast")}
                if kind == "thin":
                    require(("thin-crossing",1,"thin") in t if mode=="segment" else ("thin-crossing",1,"thin") not in t, mode)
                    require("around" in r["false_positives"], "missing actual bypass")
                    require(("point-on-face",0,"thin") in t, "closed face / degenerate first step")
                    require(not any(ep=="outside-one-ulp" for ep,_,_ in t), "binary64 boundary rounded")
                if kind=="speed" and mode=="point":
                    require("slow-inside-fast-outside" in r["false_positives"], "coupled per-step threshold")
                if kind in {"zero","all"}:
                    require(r["funnel"]["H"] == (0 if kind=="zero" else r["funnel"]["E"]), kind)
        constrained,t = compare(c,{**scope,"global_constraints":{"max_disp":.9,"max_jerk":5}})
        require("thin-crossing" in {eid for eid,_,_ in t} and not any(step==0 for _,step,_ in t),
                "zero boxes, global violation and NULL-first-step")
        strict,t = compare(c,{**scope,"zones":[zone("equal",[-3,3]*3,2.0)]})
        require(not t, "equal displacement should not exceed a bound")
        for extension,signal in (("require_contact_force","contact_force"),
                                 ("require_non_target_displacement","object_6dof_pose")):
            unknown,_ = compare(c,{**scope,"zones":[solid],"global_constraints":{extension:True}})
            f=unknown["funnel"]
            require(f["U"]==f["E"] and f["S"]==f["H"]==f["E_elig"]==0, "Unknown precedence")
            require(all(signal in item["missing_signals"] for item in unknown["partitions"]["unknown"]),
                    f"no missing-channel explanation for {signal}")
        return output
    finally:
        c.close()


@contextmanager
def http_service(data, scratch, *, code_root=ROOT):
    """通过真实 TCP 测单端口 API 与 Range，临时数据库隔离验收产生的人工决定。"""
    env = dict(os.environ, SAFETRAJ_DB=str(current_root(data)/"safetraj.duckdb"),
               SAFETRAJ_SCENES_DIR=str((current_root(data)/"safetraj.duckdb").resolve().parent/"scenes"),
               SAFETRAJ_CURATION_DB=str(scratch/"review.sqlite3"), CUDA_VISIBLE_DEVICES="")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        flags = [sys.executable,"-m","uvicorn","safetraj.api:app","--app-dir",str(code_root),"--fd",str(listener.fileno()),
                 "--log-level","warning","--no-access-log"]
        with (scratch/"http.log").open("w+", encoding="utf-8") as log:
            process = subprocess.Popen(flags,cwd=code_root,env=env,pass_fds=(listener.fileno(),),stdout=log,stderr=log)
            try:
                with httpx.Client(base_url=f"http://127.0.0.1:{port}",timeout=20,trust_env=False) as client:
                    for _ in range(100):
                        if process.poll() is not None:
                            break
                        try:
                            if client.get("/api/meta",timeout=1).status_code == 200:
                                break
                        except httpx.TransportError:
                            pass
                        time.sleep(.1)
                    require(process.poll() is None, "Stage 1 service failed to start")
                    yield client
            except Exception:
                log.flush()
                log.seek(0)
                print(log.read()[-6000:], file=sys.stderr, flush=True)
                raise
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()


def post(client, path, payload):
    response=client.post(path,json=payload)
    require(response.is_success, f"{path}: {response.status_code} {response.text[:1200]}")
    return response.json()


def api_checks(client, conn):
    meta = client.get("/api/meta").json()
    require(meta.get("stage1") and meta.get("dataset_capabilities"), "production API metadata")
    records = client.get("/api/presets").json()["presets"]
    require(len(records)==4 and records[0]["task_id"].startswith(GOAL["task_id"]), "golden presets")
    examples={}
    for item in records:
        suite,tid = item["suite"],item["task_id"]
        expected = GOLD[suite]
        require(len(item["zones"]) == len(expected), f"preset lengths {suite}")
        stats = client.get(f"/api/tasks/{suite}/{tid}/statistics").json()
        for key,col in (("step_disp","step_disp"),("jerk","jerk_step")):
            numeric=stats["quantiles"][key]
            truth_q=conn.execute(f"SELECT quantile_cont({col},[.5,.90,.95,.99,1.0]) FROM frames WHERE suite=? AND task_id=?",
                                 [suite,tid]).fetchone()[0]
            require(all(math.isclose(numeric[k],n,rel_tol=1e-11,abs_tol=1e-15)
                        for k,n in zip(("p50","p90","p95","p99","max"),truth_q,strict=True)),
                    f"quantiles {suite}/{tid} {key}")
        examples[suite]=[]
        for count,(safe,hits) in enumerate(expected,1):
            rule={"suite":suite,"task_id":tid,"zones":item["zones"][:count]}
            full=post(client,"/api/query",rule)
            pruned=post(client,"/api/query",{**rule,"strategy":"summary_pruned"})
            require(evidence(full)==evidence(pruned) and full["partitions"] == pruned["partitions"], "HTTP A/B")
            f=full["funnel"]
            require((f["S"],f["H"],f["U"])==(safe,hits,0), f"{suite} {count}: {f}")
            require(full["query_meta"]["strategy"]=="full_scan" and full["query_meta"]["geometry_mode"]=="point",
                    "defaults")
            require(bool(full["query_meta"]["safety_sql_text"].strip()), "missing query compilation")
            examples[suite].append({k:f[k] for k in ("E","E_elig","S_fast","C","H","S","U","hit_frames",
                                                    "review_frame_reduction_ratio")})
    base={**GOAL,"zones":[zone("bottle",GOAL_BOX)]}
    first=post(client,"/api/query",base)
    hash1=first["query_meta"]["rule_version_hash"]
    target=first["partitions"]["violating"][0]["episode_id"]
    refs=client.get("/api/tasks/goal/37a511c6/references",params={"limit":8,"exclude_episode_id":target}).json()["references"]
    require(len(refs)==8 and len({r["episode_id"] for r in refs})==8 and
            all(r["episode_id"]!=target and 0<len(r["points"])<=64 for r in refs), "reference cap/identity")
    for row in refs:
        require(row["points"][0]["step"]==0 and row["points"][-1]["step"]==row["num_frames"]-1,
                "reference endpoints")
    over=client.get("/api/tasks/goal/37a511c6/references",params={"limit":9})
    require(over.status_code==422 or (over.is_success and len(over.json()["references"])<=8),"reference cap 9")
    require(client.post("/api/query",json={**base,"zones":[zone(str(n),GOAL_BOX) for n in range(6)]}).status_code==422,
            "zone cap 6")
    require(client.post("/api/query",json={**base,"zones":base["zones"]*2}).status_code==422,"duplicate zone ids")
    require(client.post("/api/query",json={**base,"task_id":"deadbeef"}).status_code in (404,422),"invalid scope")
    coll={"collection":"verify-s1","rule":base}
    post(client,"/api/curation/adopt",coll)
    post(client,"/api/curation/decisions",{**coll,"expected_rule_version_hash":hash1,
         "decisions":[{"episode_id":target,"human_decision":"keep","note":"frame evidence reviewed"}]})
    export=client.post("/api/export",json=coll)
    require(export.is_success and "attachment" in export.headers.get("content-disposition",""),"download JSON")
    saved=export.json()
    rows={r["episode_id"]:r for r in saved["decisions"]}
    r=rows[target]
    require(r["rule_verdict"]=="H" and r["is_override"] is True and r["human_decision"]=="keep"
            and r["rule_version_hash"]==hash1 and r["decided_at"] and r["evidence_intervals"]
            ==next(x["intervals"] for x in first["partitions"]["violating"] if x["episode_id"]==target),
            "unbound override")
    require(saved["source_dataset"]["inventory_sha256"]==conn.execute("SELECT inventory_sha256 FROM dataset_info").fetchone()[0]
            and saved["source_dataset"]["media_lifecycle_note"], "missing manifest source provenance")
    require(len(rows)==36 and hash1 in saved["rule_snapshots"]
            and math.isclose(saved["curation_summary"]["final_retention_rate"],20/36), "retention rate")
    changed={**GOAL,"zones":[]}
    newer=post(client,"/api/curation/export",{"rule":changed,"collection":"verify-s1"})
    retained=next(d for d in newer["decisions"] if d["episode_id"]==target)
    require(retained["rule_verdict"]=="H" and retained["rule_version_hash"]==hash1 and retained["is_override"]
            and retained["decided_at"]==r["decided_at"] and retained["evidence_intervals"]==r["evidence_intervals"],
            "rule change relabelled historical verdict")
    stale=client.post("/api/curation/decisions",json={"collection":"verify-s1","rule":changed,
                      "expected_rule_version_hash":hash1,"decisions":[{"episode_id":target,"human_decision":"exclude"}]})
    require(stale.status_code==409,"stale rule accepted")
    unknown={**base,"global_constraints":{"require_contact_force":True}}
    u=post(client,"/api/query",unknown)
    require(u["funnel"]["U"]==36 and u["funnel"]["S"]==u["funnel"]["H"]==0,"Unknown API")
    post(client,"/api/curation/adopt",{"rule":unknown,"collection":"verify-unknown"})
    um=post(client,"/api/curation/export",{"rule":unknown,"collection":"verify-unknown"})
    require(all(d["human_decision"]=="pending" and "contact_force" in d["missing_signals"]
                for d in um["decisions"]),"Unknown auto-adopted as keep or lacks provenance")
    wide={"suite":"10","task_id":"28f14f4b","geometry_mode":"segment",
          "zones":[zone(f"wide-{j}",[-5,5]*3) for j in range(5)]}
    wide_result=post(client,"/api/query",wide)
    evidence(wide_result)
    require(wide_result["funnel"]["hit_frames"]==11808 and wide_result["funnel"]["S"]==0,"five wide boxes")
    wide_payload={"rule":wide,"collection":"verify-wide"}
    post(client,"/api/curation/adopt",wide_payload)
    wide_export=client.post("/api/curation/export",json=wide_payload)
    require(wide_export.is_success and len(wide_export.content)<200_000,"segment manifest must stay compact")
    classic=post(client,"/api/query",{"suite":"spatial","zone":[-.25,.05,-.15,.15,.85,1.10],
                                     "min_step_disp":.010,"use_pruning":False})
    classic_id="spatial/1.0.0/train/libero_spatial-train.tfrecord-00000-of-00016/0"
    require(next(h for h in classic["hits"] if h["episode_id"]==classic_id)["intervals"]==[[20,26]],
            "legacy Spatial query")
    for video in (True,False):
        eid=conn.execute("SELECT episode_id FROM episodes WHERE has_video=? ORDER BY episode_id LIMIT 1",[video]).fetchone()[0]
        detail=client.get("/api/episode/"+eid)
        detail.raise_for_status()
        ep=detail.json()
        require(bool(ep.get("video_url"))==video and ep.get("frames"),f"episode detail {video}")
    return {"golden":examples,"unknown":u["funnel"],"override":{k:r[k] for k in
             ("episode_id","rule_verdict","human_decision","is_override","rule_version_hash","decided_at")},
            "retained":saved["curation_summary"],"manifest_bytes":len(export.content),
            "preserved_after_rule_edit":True,"references":len(refs),"legacy_spatial":[20,26],
            "five_zone_segment_manifest_bytes":len(wide_export.content)}


def browser_entry(url, scratch):
    """在生产库上走一次当前 React 界面：经典样例、视频跳帧、点击决定、下载绑定清单。"""
    import shutil
    from playwright.sync_api import sync_playwright
    executable = os.environ.get("CHROME_BIN") or shutil.which("google-chrome") or shutil.which("chromium")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=executable, args=[
            "--use-gl=angle","--use-angle=swiftshader","--enable-unsafe-swiftshader",
            "--disable-dev-shm-usage","--no-sandbox","--no-proxy-server"])
        try:
            page = browser.new_page(viewport={"width":1440,"height":1000},accept_downloads=True)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(url)
            page.get_by_test_id("preset-select").select_option("classic")
            page.get_by_test_id("hit-interval").filter(has_text="20–26").first.click()
            page.wait_for_function("()=>{const v=document.querySelector('video');return v?.readyState>=2 && !v.seeking && Math.abs(v.currentTime-1)<.002}")
            with page.expect_response(lambda r:r.url.endswith("/api/curation/decisions") and r.request.method=="POST") as response:
                page.get_by_test_id("decide-keep").click()
            require(response.value.ok, "React failed to bind manual review")
            page.get_by_test_id("export-open").click()
            with page.expect_download() as download:
                page.get_by_test_id("manifest-download").click()
            output=scratch/"ui-manifest.json"
            download.value.save_as(output)
            actual=json.loads(output.read_text(encoding="utf-8"))
            classic_id="spatial/1.0.0/train/libero_spatial-train.tfrecord-00000-of-00016/0"
            item=next(x for x in actual["decisions"] if x["episode_id"]==classic_id)
            require(item["human_decision"]=="keep" and item["rule_verdict"]=="H" and item["is_override"], "UI export binding")
            require(not errors, str(errors))
            return {"classic_step":20,"seek_seconds":1,"bound_decision":"H→keep",
                    "browser":browser.version,"page_errors":errors}
        finally:
            browser.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir",type=Path,default=ROOT/"data")
    parser.add_argument("--preflight-dir",type=Path,help="optional independent Stage 0 selection/hash reference")
    parser.add_argument("--rlds-dir",type=Path,default=os.environ.get("SAFETRAJ_RLDS_DIR"),
                        help="source for deterministic dual-view frame checks")
    parser.add_argument("--output",type=Path,help="machine-readable verification results outside release")
    parser.add_argument("--browser",action="store_true",help="also verify the existing React entry with CPU Chrome")
    args=parser.parse_args()
    data=args.data_dir.resolve()
    ref=args.preflight_dir
    if ref and (ref/"measurements").is_dir():
        ref=ref/"measurements"
    start=time.monotonic()
    report={}
    with tempfile.TemporaryDirectory(prefix="safetraj-qa-") as scratch:
        with duckdb.connect(str((data/"safetraj.duckdb").resolve()),read_only=True) as conn:
            conn.execute("SET threads=1")
            report["directed"]=directed_tests()
            report["all_tasks"],report["l2_candidates"]=actual_matrix(conn)
            with http_service(data,Path(scratch)) as client:
                report["api"]=api_checks(client,conn)
                report["assets"]=verify_assets(data,conn,client,ref,args.rlds_dir)
                if args.browser:
                    report["browser"]=browser_entry(str(client.base_url),Path(scratch))
    report.update(status="passed",wall_seconds=time.monotonic()-start,duckdb=duckdb.__version__,
                  query_qa_threads=1,full_minus_pruned=0,pruned_minus_full=0)
    if args.output:
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False)+"\n", encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k not in {"all_tasks","directed"}},ensure_ascii=False))


if __name__=="__main__":
    main()
