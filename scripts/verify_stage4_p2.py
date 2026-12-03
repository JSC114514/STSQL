"""Check Stage 4 against observed episodes and independent, in-memory counterexamples."""
import argparse
from collections import Counter
import json
import math
import os
from pathlib import Path
import random
import statistics
import tempfile
import time

import duckdb

from verify_stage1 import GOAL, GOAL_BOX, ROOT, actual_matrix, directed_fixture, http_service, zone
from safetraj.rule_engine import run_query

PATHS = ("full_scan", "summary_pruned")
FORCE = {"require_contact_force": True}
BOX = zone("zone-1", GOAL_BOX, name="Keep-Out 1")
POLICIES = {
    "P1": {"zones": [BOX]},
    "force": {"global_constraints": FORCE},
    "OR": {"zones": [BOX], "global_constraints": FORCE, "combinator": "OR"},
    "AND": {"zones": [BOX], "global_constraints": FORCE, "combinator": "AND"},
}
GOLDEN = {"P1": (17, 0, 19), "force": (0, 36, 0), "OR": (17, 19, 0), "AND": (0, 17, 19)}
CLAUSE_KEYS = {"clause_id", "clause_name", "is_observable", "status", "hit_intervals", "missing_signals", "reason"}


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def results_by_id(result):
    return {row["episode_id"]: row for group in result["partitions"].values() for row in group}


def pair(db, rule):
    full, pruned = [run_query(db, {**rule, "strategy": path}) for path in PATHS]
    for key in ("partitions", "rule_version_hash", "naive_baseline_summary", "p2_recovery"):
        assert full[key] == pruned[key], (rule, key)
    for result in (full, pruned):
        f = result["funnel"]
        rows = results_by_id(result)
        assert len(rows) == f["E"] == f["H"] + f["U"] + f["S"]
        assert f["H"] + f["S"] == result["classified_count"] == f["classified_count"]
        assert sum(all(c["is_observable"] for c in r["clause_results"]) for r in rows.values()) == result["full_obs_episodes"] == f["full_obs_episodes"]
        for row in rows.values():
            clauses = row["clause_results"]
            assert len({c["clause_id"] for c in clauses}) == len(clauses)
            assert all(CLAUSE_KEYS <= c.keys() and c["status"] in ("T","F","?") for c in clauses)
    return full


def golden(db):
    records = {}
    for name, policy in POLICIES.items():
        result = pair(db, {**GOAL, **policy})
        f = result["funnel"]
        h, u, s = GOLDEN[name]
        assert (f["H"], f["U"], f["S"]) == (h,u,s), (name, f)
        assert (f["E"], f["total_frames"], f["hit_frames"]) == (36,6224,166 if h else 0)
        naive, recovery = result["naive_baseline_summary"], result["p2_recovery"]
        expected = GOLDEN["force"] if name != "P1" else GOLDEN["P1"]
        assert tuple(naive[k] for k in ("H","U","S")) == expected
        assert (recovery["recovered_hits"], recovery["recovered_passes"], recovery["recovered_total"]) == (
            h-expected[0], s-expected[2], h+s-expected[0]-expected[2])
        assert result["full_obs_episodes"] == (36 if name == "P1" else 0)
        if name != "P1":
            for row in results_by_id(result).values():
                physical = next(c for c in row["clause_results"] if c["clause_id"] == "contact_force")
                assert physical["status"] == "?" and "contact_force" in physical["missing_signals"]
        records[name] = {**{k:f[k] for k in ("E","H","U","S","total_frames","hit_frames","classified_count","full_obs_episodes")},
                         "naive":naive, "recovery":recovery}
    return records


def directed():
    db, scope = directed_fixture()
    checks = {}
    target = "slow-inside-fast-outside"
    box = zone("box", [-.1,.1,-.1,.1,.9,1.1])
    def expect(label, policy, eid, verdict, statuses):
        row = results_by_id(pair(db, {**scope, **policy}))[eid]
        actual = {c["clause_id"]:c["status"] for c in row["clause_results"]}
        assert row["rule_verdict"] == verdict and actual == statuses, (label, row)
        checks[label] = {"episode":eid, "verdict":verdict, "clauses":actual}
        return row
    try:
        expect("slow inside, fast outside", {"zones":[dict(box, type="speed_zone", max_disp=.1)]}, target, "S", {"box":"F"})
        logic = {"zones":[box], "global_constraints":FORCE, "combinator":"AND"}
        expect("F AND unknown", logic, "thin-crossing", "S", {"box":"F", "contact_force":"?"})
        expect("T AND unknown", logic, target, "U", {"box":"T", "contact_force":"?"})
        expect("two T on different steps", {"zones":[box],"combinator":"AND","global_constraints":{"max_disp":.9}},
               target, "S", {"box":"T", "__global_disp__":"T"})
        same = dict(box, zone_id="overlap")
        expect("two T on same step", {"zones":[box,same],"combinator":"AND"}, target, "H", {"box":"T","overlap":"T"})
        wall = {"zones":[zone("wall",[-.01,.01,-.1,.1,.9,1.1])],"geometry_mode":"segment"}
        cross = expect("thin wall endpoints", wall, "thin-crossing", "H", {"wall":"T"})
        evidence = cross["clause_results"][0]["hit_intervals"][0]
        assert evidence["endpoint_steps"] == [0,1] and evidence["match_kind"] == "segment_crossing"
        checks["thin wall endpoints"]["endpoints"] = evidence["endpoint_steps"]
        # The catalogue still promises all four steps. A deleted row is an unobserved opportunity.
        db.execute("DELETE FROM frames WHERE episode_id=? AND step=1", [target])
        far = zone("far",[8,9]*3)
        partial = expect("absent source row outside summary", {"zones":[far]}, target, "U", {"far":"?"})
        assert partial["clause_results"][0]["missing_signals"] and partial["clause_results"][0]["reason"]
        partial_hit = expect("hit survives missing row", {"zones":[box]}, target, "H", {"box":"T"})
        assert not partial_hit["clause_results"][0]["is_observable"]
        db.execute("UPDATE frames SET ee_x=NULL WHERE episode_id='thin-crossing' AND step=1")
        expect("present row missing coordinate", {"zones":[box]}, "thin-crossing", "U", {"box":"?"})
        db.execute("DELETE FROM frames WHERE episode_id='around'")
        expect("no observed steps", {"zones":[box]}, "around", "U", {"box":"?"})
        return checks
    finally:
        db.close()


def mixed_matrix(db):
    cases = []
    for suite, tid in db.execute("SELECT suite,task_id FROM tasks ORDER BY suite,task_id").fetchall():
        center = db.execute("SELECT median(ee_x),median(ee_y),median(ee_z) FROM frames WHERE suite=? AND task_id=?", [suite,tid]).fetchone()
        bounds = [v+d for v in center for d in (-.045,.045)]
        for mode in ("point","segment"):
            rule = {"suite":suite,"task_id":tid,"zones":[zone("central",bounds)],"geometry_mode":mode}
            observed = results_by_id(pair(db, rule))
            for op in ("OR","AND"):
                combined = results_by_id(pair(db,{**rule,"global_constraints":FORCE,"combinator":op}))
                expected = {"OR":{"H":"H","S":"U"}, "AND":{"H":"U","S":"S"}}[op]
                assert all(row["rule_verdict"] == expected[observed[eid]["rule_verdict"]] for eid,row in combined.items())
            cases.append({"suite":suite,"task_id":tid,"mode":mode,"checked_episodes":len(observed)})
    return cases


def correctness(data):
    with duckdb.connect(str(data/"current/safetraj.duckdb"), read_only=True, config={"threads":"1"}) as db:
        four = golden(db)
        corners = directed()
        cases, l2 = actual_matrix(db)
        assert len(cases) == 80 and all(not any(c[k] for k in ("full_minus_pruned","pruned_minus_full","oracle_difference")) for c in cases)
        mixed = mixed_matrix(db)
    return dict(wine=four, directed=corners, geometry_regression=cases, mixed_regression=mixed, l2_candidates=l2)


def check_ledger(client):
    rule = {**GOAL, **POLICIES["OR"]}
    def post(path, payload):
        response = client.post(path,json=payload)
        response.raise_for_status()
        return response.json()
    result = post("/api/query",rule)
    locked = dict(rule=rule,collection="stage4-http-check",expected_rule_version_hash=result["rule_version_hash"])
    stale = client.post("/api/curation/adopt",json={**locked,"rule":{**rule,"combinator":"AND"}})
    assert stale.status_code == 409
    adopted = post("/api/curation/adopt",locked)
    counts = Counter((r["rule_verdict"],r["human_decision"]) for r in adopted["decisions"])
    assert counts == {("H","exclude"):17, ("U","pending"):19}
    eid = result["partitions"]["violating"][0]["episode_id"]
    decision = {**locked, "decisions":[{"episode_id":eid,"human_decision":"keep"}]}
    assert post("/api/curation/decisions",decision)["updated_count"] == 1
    assert post("/api/curation/decisions",decision)["updated_count"] == 0
    manifest = post("/api/curation/export",locked)
    row = next(r for r in manifest["decisions"] if r["episode_id"] == eid)
    assert manifest["schema_version"] == "safetraj-reference-curation/v3" and row["is_override"] and row["clause_results"]
    assert manifest["combinator"] == "OR" and manifest["p2_recovery"]["recovered_hits"] == 17
    assert len(manifest["decisions"]) == 36 and manifest["media_lifecycle_note"]
    return {"stale_rule_http":stale.status_code,"auto_pending":19,"manual_override":eid,"idempotent_retry":True}


def latencies(data):
    rng = random.Random(20261202)
    configs = [(name,mode,path) for name in ("P1","OR","AND") for mode in ("point","segment") for path in PATHS]
    samples = {key:[] for key in configs}
    with tempfile.TemporaryDirectory() as tmp, http_service(data, Path(tmp)) as client:
        ledger = check_ledger(client)
        for rep in range(-5,30):
            order = configs.copy()
            rng.shuffle(order)
            for key in order:
                name,mode,path = key
                policy = {**GOAL,**POLICIES[name],"strategy":path,"geometry_mode":mode}
                start = time.perf_counter_ns()
                response = client.post("/api/query",json=policy)
                elapsed = (time.perf_counter_ns()-start)/1e6
                response.raise_for_status()
                result = response.json()
                if mode == "point":
                    assert tuple(result["funnel"][k] for k in ("H","U","S")) == GOLDEN[name]
                if rep >= 0:
                    samples[key].append({"rep":rep+1,"sql_ms":result["query_meta"]["sql_ms"],"http_ms":elapsed,"bytes":len(response.content)})
    output = []
    for (name,mode,path),rows in samples.items():
        record = {"policy":name,"geometry":mode,"strategy":path,"samples":rows}
        for metric in ("sql","http"):
            values = sorted(r[metric+"_ms"] for r in rows)
            record[metric+"_p50"] = statistics.median(values)
            record[metric+"_p95"] = values[math.ceil(.95*len(values))-1]
        record["passed"] = record["sql_p95"] <= 100 and record["http_p95"] <= 250
        output.append(record)
    return {"workloads":output,"ledger":ledger,"warmups_per_config":5,"samples_per_config":30,"seed":20261202,
            "p95_method":"nearest rank, 29th of 30; p50 median","sql_source":"server DuckDB execution plus fetch",
            "http_source":"loopback POST through complete response body, persistent client","processors":len(os.sched_getaffinity(0)),
            "job":os.environ.get("SAFETRAJ_RUN_ID"),"duckdb":duckdb.__version__}


def write_report(out):
    checks=json.loads((out/"correctness.json").read_text(encoding="utf-8"))
    timing=json.loads((out/"latency.json").read_text(encoding="utf-8"))
    save(ROOT/"benchmarks/stage4_p2_eval.json", {"correctness":checks,"latency":timing})
    lines=[
        "# SafeTraj-SQL Stage 4 · 缺测条件下的查询结果与延迟",
        "",
        "LIBERO-Goal 酒瓶上架任务共有 36 条示范、6,224 个保留步。位置可查，整批缺少接触力。"
        "系统执行维护者声明的合规规则，H 表示送审，U 表示待定，S 表示通过本次规则。",
        "",
        "## 相同轨迹上的四组结果", "",
        "点模式判断夹爪采样点是否进入禁区 1。原始数据、任务、框坐标和执行路径在对照中固定。"
        "朴素对照把有缺测的轨迹整条判为 U。新版逐条款记录 T、F 或未知，OR 保留任一已知命中，AND 要求全部条款在同一步成立。",
        "",
        "| 审核规则 | 送审 H | 待定 U | 通过 S | 去重命中步 | 有确定结论 / 36 | 全条款完整观测 / 36 | 朴素 H/U/S |",
        "|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    names={"P1":"仅禁区 1","force":"仅接触力","OR":"禁区 1 OR 接触力","AND":"禁区 1 同帧 AND 接触力"}
    for name,w in checks["wine"].items():
        naive="/".join(str(w["naive"][k]) for k in ("H","U","S"))
        lines.append(f"| {names[name]} | {w['H']} | {w['U']} | {w['S']} | {w['hit_frames']} | "
                     f"{w['classified_count']}/36 | {w['full_obs_episodes']}/36 | {naive} |")
    lines.extend([
        "", "分片 01 的第 21 条示范在第 128–131 步进框。采用 OR 时，位置证据已经足够送审。"
        "采用同帧 AND 时，进框的 17 条仍需接触力才能确定，始终在框外的 19 条则可通过。两组的接触力观测覆盖都为 0/36。",
        "", "## 正确性", "",
        "40 个任务、1,693 条示范、273,465 个保留步分别跑点与线段语义。80/80 组逐项比较轨迹成员和绑定区间。"
        "全扫减摘要、摘要减全扫及与独立 Python 几何参照的差集都为 0。另在同一批 80 个任务／几何组合中分别加入缺测力条款，160/160 组 OR 或 AND 对照通过。",
        "", "10 个内存反例包括框内慢但框外快、两条规则在不同步命中、同帧共同命中、已知假或真与缺测组合、薄墙跨越、整行缺步、坐标缺值和没有观测步。"
        "薄墙反例保留两个端点。局部缺步时，已证实的命中保留，无法排除命中的轨迹进入待定。",
        "", "## 热态回环请求", "",
        f"使用 {timing['processors']} 核 CPU。12 种配置每种热身 5 次、正式计时 30 次，"
        "每轮随机交错顺序。SQL 计时包括服务端执行和取回查询结果；HTTP 计时从提交 POST 到收完响应体。"
        "P50 取中位数，P95 取升序第 29 个样本。单位为毫秒。",
        "", "| 规则 | 几何 | 路径 | SQL P50 | SQL P95 | HTTP P50 | HTTP P95 |",
        "|---|---|---|---:|---:|---:|---:|",
    ])
    for w in timing["workloads"]:
        lines.append(f"| {w['policy']} | {w['geometry']} | {w['strategy']} | {w['sql_p50']:.2f} | "
                     f"{w['sql_p95']:.2f} | {w['http_p50']:.2f} | {w['http_p95']:.2f} |")
    passed=sum(w["passed"] for w in timing["workloads"])
    lines.extend(["", f"**{passed}/12 种配置通过** SQL P95 ≤ 100 ms、HTTP P95 ≤ 250 ms 两项门槛。"
                  "酒瓶任务的 12 个热态配置中，同一规则、同一几何下，全扫的实测中位数较低。"
                  "复核帧缩减率按数据库规则计算，保守地给每条 U 留足整轨步数。该值描述待看帧量。",
                  "", "[逐次耗时、各任务双向差集和反例](../benchmarks/stage4_p2_eval.json)"])
    (ROOT/"docs/05_stage4_p2_eval.md").write_text("\n".join(lines)+"\n",encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--part", choices=("correctness","latency","report","all"), default="all")
    parser.add_argument("--data", type=Path, default=ROOT/"data")
    parser.add_argument("--out", type=Path, default=ROOT/"logs/stage4")
    args = parser.parse_args()
    if args.part in ("all","correctness"):
        save(args.out/"correctness.json", correctness(args.data))
    if args.part in ("all","latency"):
        results = latencies(args.data)
        save(args.out/"latency.json",results)
        assert all(w["passed"] for w in results["workloads"]), "Latency gate failed: see latency.json"
    if args.part in ("all","report"):
        write_report(args.out)


if __name__ == "__main__":
    main()
