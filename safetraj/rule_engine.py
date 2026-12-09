"""Task-scoped exact and summary-pruned DuckDB execution for the production catalogue."""
from __future__ import annotations

import json
import time

from .clause_logic import declarations, evaluate_episode, sparse_truth, force_truth
from .catalog import dataset, task_record
from .query_model import BOUND_KEYS, PolicyQuery, snapshot_hash


# 这里的合成 ID 属于全局条款，与用户可创建的空间区 ID 分开。
DISP_ID = "__global_disp__"
JERK_ID = "__global_jerk__"
RULE_COLUMNS = "zone_id,kind,x0,x1,y0,y1,z0,z1,dlim,jlim"
BOUND_PARAMS = ", ".join(["?::VARCHAR"] * 2 + ["?::DOUBLE"] * 8)


def resolve_task(conn, suite: str, task_id: str, dataset_id=None) -> dict:
    return task_record(conn, dataset(conn, dataset_id), suite, task_id)


def _rules(rule):
    """每个元组一项可观测条款，供两条路径绑定同一类型、同一边界。"""
    rows, names = [], {}
    for zone in sorted(rule.zones, key=lambda z: z.zone_id):
        if not zone.enabled:
            continue
        bounds = [getattr(zone.bounds, k) for k in BOUND_KEYS]
        rows.append((zone.zone_id, zone.type, *bounds, zone.max_disp, zone.max_jerk))
        names[zone.zone_id] = zone.name
    g = rule.global_constraints
    if g.max_disp is not None:
        rows.append((DISP_ID, "global_disp", *([None] * 6), g.max_disp, None))
        names[DISP_ID] = "Global step displacement"
    if g.max_jerk is not None:
        rows.append((JERK_ID, "global_jerk", *([None] * 6), None, g.max_jerk))
        names[JERK_ID] = "Global third difference"
    return rows, names


def _rules_cte(rules):
    values = ", ".join(f"({BOUND_PARAMS})" for _ in rules)
    return f"rules({RULE_COLUMNS}) AS (VALUES {values})"


def _box_overlap():
    """Closed episode AABB against one rule box (table aliases t and r)."""
    return " AND ".join(f"t.min_{axis} <= r.{axis}1 AND t.max_{axis} >= r.{axis}0" for axis in "xyz")


def _point(prefix):
    return " AND ".join(f"f.{prefix}{ax} BETWEEN r.{ax}0 AND r.{ax}1" for ax in "xyz")


def _segment():
    """闭线段/闭盒的 Slab 检验。平行轴先过 AABB，再贡献整个 [0,1]。"""
    aabb, lower, upper = [], [], []
    for ax in "xyz":
        start, end = f"f.prev_{ax}", f"f.ee_{ax}"
        aabb.extend([f"least({start},{end}) <= r.{ax}1", f"greatest({start},{end}) >= r.{ax}0"])
        delta = f"({end} - {start})"
        left = f"((r.{ax}0 - {start}) / nullif({delta}, 0.0::DOUBLE))"
        right = f"((r.{ax}1 - {start}) / nullif({delta}, 0.0::DOUBLE))"
        lower.append(f"CASE WHEN {end}={start} THEN 0.0::DOUBLE ELSE least({left},{right}) END")
        upper.append(f"CASE WHEN {end}={start} THEN 1.0::DOUBLE ELSE greatest({left},{right}) END")
    enter = "greatest(0.0::DOUBLE, " + ", ".join(lower) + ")"
    leave = "least(1.0::DOUBLE, " + ", ".join(upper) + ")"
    has_prev = " AND ".join(f"f.prev_{ax} IS NOT NULL" for ax in "xyz")
    # CASE 避免对与盒不相交的线段进行除法；首步单独以实际端点判定。
    return (f"CASE WHEN f.step = 0 THEN ({_point('ee_')}) "
            f"WHEN ({has_prev}) AND ({' AND '.join(aabb)}) THEN {enter} <= {leave} ELSE FALSE END")


def _sql_quote(value):
    return "'" + value.replace("'", "''") + "'"


def _safety_sql(rule, task, rules):
    """只读呈现声明式 Safety-SQL；实际执行的值全部通过 DuckDB 参数绑定。"""
    conditions = []
    names = {z.zone_id: z.name for z in rule.zones}
    for zone_id, kind, *rest in rules:
        bounds, disp, jerk = rest[:6], rest[6], rest[7]
        if kind == "global_disp":
            condition = f"step_disp > {disp}"
        elif kind == "global_jerk":
            condition = f"jerk_step > {jerk}"
        else:
            operator = "POINT_IN_CLOSED_BOX(ee_xyz" if rule.geometry_mode == "point" else "SEGMENT_INTERSECTS_CLOSED_BOX(prev_xyz, ee_xyz"
            box = ", ".join(map(str, bounds))
            condition = f"{operator}, BOX3D({box}))"
            if kind == "speed_zone":
                terms = [f"step_disp > {disp}"]
                if jerk is not None:
                    terms.append(f"jerk_step > {jerk}")
                condition += " AND (" + " OR ".join(terms) + ")"
        label = _sql_quote(names.get(zone_id, zone_id))
        conditions.append(f"RULE({_sql_quote(zone_id)}, {label}, {condition})")
    for signal in sorted(rule.physical_signals()):
        clause_id = _sql_quote(f"__{signal}__" if signal in names else signal)
        predicate = (f"contact_force > {rule.force_limit}" if signal == "contact_force"
                     else f"OBSERVED_PREDICATE_OR_NULL({_sql_quote(signal)})")
        conditions.append(f"CLAUSE({clause_id}, {predicate})")
    if rule.combinator == "AND":
        joint = "\n        AND ".join(f"({term})" for term in conditions)
        expression = f"EXISTS_STEP_3VL(\n        {joint})" if conditions else "FALSE"
    else:
        expression = "\n        OR ".join(f"EXISTS_STEP_3VL({term})" for term in conditions) or "FALSE"
    lines = [
        "-- Strong Kleene evaluation; TRUE or UNKNOWN = TRUE, FALSE and UNKNOWN = FALSE.",
        "-- EXISTS_STEP_3VL: a true step wins; otherwise an unknown step leaves UNKNOWN.",
        "SELECT episode_id,",
        f"  CASE ({expression})",
        "    WHEN TRUE THEN 'H' WHEN FALSE THEN 'S' ELSE 'U' END AS rule_verdict",
        "FROM retained_steps",
        f"WHERE dataset_id = {_sql_quote(task['dataset_id'])} AND suite = {_sql_quote(task['suite'])} AND task_id = {_sql_quote(task['task_id'])}",
        "GROUP BY episode_id;",
    ]
    if rule.geometry_mode == "segment":
        lines.append("-- The initial sample is a point. Other segments are linear interpolations.")
    if rule.l2_high_release.enabled:
        lines.append(f"-- REVIEW ONLY: closed <= 0.040, open >= 0.060, z - table_z >= {rule.l2_high_release.min_height} m.")
    return "\n".join(lines)


def _release_candidates(fetch, task, min_height, ds):
    # 忽略两阈之间的不定宽度。首个确定状态是开时，不会凭空产生开沿。
    rows = fetch(
        f"""WITH states AS (
               SELECT episode_id, step, ee_x, ee_y, ee_z, gripper_width,
                      CASE WHEN gripper_width <= 0.040::DOUBLE THEN 'closed'
                           WHEN gripper_width >= 0.060::DOUBLE THEN 'open' END AS state
               FROM frames WHERE {ds.task_filter()}
           ), edges AS (
               SELECT *, last_value(state IGNORE NULLS) OVER (
                   PARTITION BY episode_id ORDER BY step
                   ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
               ) AS prior_state FROM states
           )
           SELECT episode_id, step, ee_x, ee_y, ee_z, gripper_width, ee_z - ?::DOUBLE AS relative_z
             FROM edges WHERE state='open' AND prior_state='closed'
               AND ee_z - ?::DOUBLE >= ?::DOUBLE ORDER BY episode_id, step""",
        ds.args + [task["suite"], task["task_id"], task["table_z"], task["table_z"], min_height],
    )
    fields = ("episode_id", "step", "ee_x", "ee_y", "ee_z", "gripper_width", "relative_z")
    return [dict(zip(fields, row)) for row in rows]


def _union_steps(intervals):
    """输入按起步排列；不同规则在同一步重合时只算一个复核帧。"""
    merged = []
    for interval in intervals:
        first, last = interval["start_step"], interval["end_step"]
        if merged and first <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], last)
        else:
            merged.append([first, last])
    return merged


def run_query(conn, rule: PolicyQuery | dict) -> dict:
    rule = PolicyQuery.model_validate(rule)
    sql_time = 0.0

    def fetch(sql, params=()):
        nonlocal sql_time
        start = time.perf_counter()
        rows = conn.execute(sql, params).fetchall()
        sql_time += (time.perf_counter() - start) * 1000
        return rows

    start = time.perf_counter()
    ds = dataset(conn, rule.dataset_id)
    task = task_record(conn, ds, rule.suite, rule.task_id)
    sql_time += (time.perf_counter() - start) * 1000
    source_key = "source_key" if ds.modern else "episode_id"
    episodes = fetch(
        f"SELECT episode_id,num_frames,has_video,{source_key} FROM episodes WHERE {ds.task_filter()} ORDER BY episode_id",
        ds.args + [task["suite"], task["task_id"]])
    sig_sql = ("SELECT signal_name,available FROM dataset_capabilities WHERE dataset_id=?" if ds.modern
               else "SELECT signal,available FROM dataset_capabilities")
    available = {signal for signal,present in fetch(sig_sql,ds.args) if present}
    required = rule.required_signals()
    missing = sorted(set(required) - available)
    no_evaluator = sorted((rule.physical_signals() & available) - ({"contact_force"} if ds.modern else set()))
    rules, names = _rules(rule)
    clauses = declarations(rule, rules, names, available, numeric_force=ds.modern)
    evaluable = {c.key for c in clauses if not c.absent and not c.unavailable}
    parameters = [row for row in rules if row[0] in evaluable]
    observations, candidates = sparse_truth(fetch, rule, task, parameters, _rules_cte, _point, _segment, _box_overlap, ds)
    force_clause = next((c for c in clauses if c.kind == "force"), None)
    if force_clause is not None:
        candidates.update(force_truth(fetch, rule, ds, task, force_clause, observations))

    compliant, violating, undecidable, false_positives = [], [], [], []
    partitions = {"H": violating, "S": compliant, "U": undecidable}
    full_obs = hit_frames = video_hits = unknown_frames = unknown_video_frames = 0
    fast_passes = 0
    for eid, nsteps, video, src in episodes:
        verdict, clause_results, intervals = evaluate_episode(
            eid, nsteps, clauses, observations, rule.combinator,
        )
        fully_observed = all(c["is_observable"] for c in clause_results)
        full_obs += int(fully_observed)
        local_missing = sorted({s for c in clause_results for s in c["missing_signals"]})
        reasons = [c["reason"] for c in clause_results if not c["is_observable"]]
        item = {
            "episode_id": eid, "source_key": src, "dataset_id": ds.id, "suite": task["suite"], "task_id": task["task_id"],
            "task_prompt": task["task_prompt"], "num_frames": nsteps, "has_video": video,
            "intervals": intervals, "missing_signals": local_missing, "rule_verdict": verdict,
            "clause_results": clause_results,
        }
        if force_clause is not None:
            forces = [i["peak_contact_force_n"] for i in intervals if "peak_contact_force_n" in i]
            item["hit_peak_contact_force_n"] = max(forces, default=None)
        partitions[verdict].append(item)
        if verdict == "U":
            item["reasons"] = reasons
            unknown_frames += nsteps
            if video:
                unknown_video_frames += nsteps
        elif verdict == "H":
            merged = _union_steps(intervals)
            n = sum(last - first + 1 for first, last in merged)
            item.update(hit_intervals=merged, hit_frames=n, zone_ids=sorted({r["zone_id"] for r in intervals}))
            hit_frames += n
            if video:
                video_hits += n
        else:
            candidate = eid in candidates
            item.update(via_fast_path=not candidate, was_false_positive=candidate)
            if candidate:
                false_positives.append(eid)
            else:
                fast_passes += 1

    l2_candidates, l2_missing = [], []
    before_l2 = sql_time
    if rule.l2_high_release.enabled:
        l2_missing = sorted({"ee_pos_3d", "gripper_width"} - available)
        if task["table_z"] is None:
            l2_missing.append("table_z")
        if not l2_missing:
            l2_candidates = _release_candidates(fetch, task, rule.l2_high_release.min_height, ds)
    l2_ms = sql_time - before_l2

    classified = len(compliant) + len(violating)
    total_frames = sum(row[1] for row in episodes)
    video_frames = sum(row[1] for row in episodes if row[2])
    eligible_frames = total_frames - unknown_frames
    # Unknown episodes have no certified frame reduction and retain their whole review budget.
    reduction = 1 - (hit_frames + unknown_frames) / total_frames if total_frames else None
    video_reduction = 1 - (video_hits + unknown_video_frames) / video_frames if video_frames else None
    exact_count = (len(candidates) if rule.strategy == "summary_pruned" else len(episodes)) if parameters or force_clause is not None else 0
    # WHERE keeps true witnesses. Labeling its complement pass silently clears U.
    sql_where = {"H": len(violating), "U": 0, "S": len(episodes)-len(violating)}
    naive = ({"H":0,"U":len(episodes),"S":0} if full_obs != len(episodes) else
             {"H":len(violating),"U":len(undecidable),"S":len(compliant)})
    recovery = {
        "prevented_silent_passes": sql_where["S"]-len(compliant),
        "recovered_hits": max(0, len(violating) - naive["H"]),
        "recovered_passes": max(0, len(compliant) - naive["S"]),
        "recovered_total": classified - (naive["H"] + naive["S"]),
    }
    snapshot = rule.snapshot(task["task_id"], ds.id if ds.modern else None)
    fingerprint = snapshot_hash(snapshot)
    safety_sql = _safety_sql(rule, task, rules)
    return {
        "scope": {**task, "language_instruction": task["task_prompt"], "total_episodes": len(episodes)},
        "combinator": rule.combinator, "classified_count": classified, "full_obs_episodes": full_obs,
        "sql_where_baseline_summary": sql_where, "naive_baseline_summary": naive, "baseline_comparison": recovery, "safety_sql_text": safety_sql,
        "rule_snapshot": snapshot, "rule_version_hash": fingerprint, "safety_sql": safety_sql, "sql_ms": sql_time,
        "query_meta": {"rule_version_hash": fingerprint, "strategy": rule.strategy, "geometry_mode": rule.geometry_mode,
                       "strategy_sql_ms": max(0.0, sql_time - l2_ms), "combinator": rule.combinator,
                       "funnel_diagnostic_sql_ms": 0.0, "l2_sql_ms": l2_ms,
                       "sql_ms": sql_time, "safety_sql_text": safety_sql, "required_signals": required,
                       "missing_signals": missing, "unavailable_evaluators": no_evaluator,
                       "funnel_semantics": "S_fast and C describe the same summary test in both strategies. "
                                           "C counts episodes with a candidate numeric clause. E_elig aliases classified_count. Unknown episodes retain their full review-frame budget."},
        "funnel": {"E": len(episodes), "E_elig": classified, "classified_count": classified, "full_obs_episodes": full_obs, "S": len(compliant), "H": len(violating), "U": len(undecidable),
                   "S_fast": fast_passes, "C": len(candidates), "fp_eliminated_count": len(false_positives),
                   "false_positives": false_positives,
                   "logical_exact_episodes": exact_count, "hit_frames": hit_frames, "total_frames": total_frames,
                   "eligible_frames": eligible_frames, "unknown_frames": total_frames - eligible_frames,
                   "review_frame_reduction_ratio": reduction, "video_frame_pruning_ratio": reduction,
                   "exported_video_frames": video_frames, "exported_video_hit_frames": video_hits,
                   "exported_video_review_reduction_ratio": video_reduction},
        "partitions": {"compliant": compliant, "violating": violating, "unknown": undecidable},
        "false_positives": false_positives, "l2_candidates": l2_candidates,
        "l2_review": {"enabled": rule.l2_high_release.enabled, "min_height": rule.l2_high_release.min_height,
                      "closed_width": 0.040, "open_width": 0.060, "missing_signals": l2_missing,
                      "candidate_count": len(l2_candidates), "changes_verdict": False},
    }


def task_statistics(conn, suite, task_id, dataset_id=None):
    ds = dataset(conn, dataset_id)
    task = task_record(conn, ds, suite, task_id)
    force = "contact_force" if ds.modern else "NULL::DOUBLE"
    qs = "[0.50, 0.90, 0.95, 0.99, 1.0]"
    row = conn.execute(
        f"""SELECT count(*), count(DISTINCT episode_id), count(step_disp), count(jerk_step),
                   quantile_cont(step_disp,{qs}), quantile_cont(jerk_step,{qs}), count({force}), quantile_cont({force},{qs})
            FROM frames WHERE {ds.task_filter()}""", ds.args + [suite, task["task_id"]]
    ).fetchone()
    names = ("p50", "p90", "p95", "p99", "max")
    def quantiles(values):
        return dict(zip(names, values if values is not None else [None] * len(names)))
    return {**task, "frame_count": row[0], "episode_count": row[1],
            "eligible_frames": {"step_disp": row[2], "jerk": row[3], "contact_force":row[6]},
            "quantiles": {"step_disp": quantiles(row[4]), "jerk": quantiles(row[5]),"contact_force":quantiles(row[7])}}


def reference_paths(conn, suite, task_id, exclude_episode_id=None, limit=8, dataset_id=None):
    if not 0 <= limit <= 8:
        raise ValueError("reference path limit must be between 0 and 8")
    ds = dataset(conn, dataset_id)
    task = task_record(conn, ds, suite, task_id)
    params = ds.args + [suite, task["task_id"]]
    where = ""
    if exclude_episode_id is not None:
        where = " AND episode_id <> ?"
        params.append(exclude_episode_id)
    params.extend([limit, *ds.args, suite, task["task_id"]])
    rows = conn.execute(
        f"""WITH refs AS (
                SELECT episode_id, num_frames FROM episodes
                WHERE {ds.task_filter()} {where} ORDER BY episode_id LIMIT ?
            )
            SELECT f.episode_id, r.num_frames, f.step, f.ee_x, f.ee_y, f.ee_z
            FROM frames f JOIN refs r USING (episode_id)
            WHERE {ds.task_filter("f.")} AND (
                f.step=r.num_frames-1 OR f.step % greatest(1, ceil((r.num_frames-1)/63.0)::INTEGER)=0)
            ORDER BY f.episode_id, f.step""", params,
    ).fetchall()
    paths = {}
    for eid, count, step, x, y, z in rows:
        item = paths.setdefault(eid, {"episode_id": eid, "num_frames": count, "points": []})
        item["points"].append({"step": step, "ee_x": x, "ee_y": y, "ee_z": z})
    return {**task, "references": list(paths.values())}


def golden_presets(conn, dataset_id=None):
    ds = dataset(conn, dataset_id)
    join = "dataset_id,suite,task_id" if ds.modern else "suite,task_id"
    priority = "p.priority"
    if not ds.modern:
        terms = [f"WHEN {_sql_quote(suite)} THEN {i}" for i,suite in enumerate(ds.record["preset_suite_order"])]
        priority = "CASE p.suite " + " ".join(terms) + " ELSE 99 END"
    limit_sql = "p.force_threshold" if ds.modern else "NULL::DOUBLE"
    rows = conn.execute(f"""SELECT p.suite,p.task_id,t.task_prompt,p.boxes_json,{limit_sql}
        FROM presets p JOIN tasks t USING ({join}) WHERE {ds.predicate("p.")}
        ORDER BY {priority},p.task_id""", ds.args).fetchall()
    result = []
    for suite, task_id, prompt, boxes_json, limit in rows:
        zones = []
        for i, coordinates in enumerate(json.loads(boxes_json), 1):
            zones.append({"zone_id": f"zone-{i}", "name": f"禁区 {i}", "type": "keep_out",
                          "enabled": True, "bounds": dict(zip(BOUND_KEYS, coordinates)),
                          "max_disp": None, "max_jerk": None})
        result.append({"dataset_id":ds.id, "suite": suite, "task_id": task_id, "task_prompt": prompt, "zones": zones,
                       "geometry_mode": "point", "strategy": "full_scan", "prefixes": list(range(1, len(zones) + 1))})
        if limit is not None:
            result[-1].update(combinator="AND", global_constraints={"require_contact_force":True,
                              "contact_force_threshold_n":limit})
    return result
