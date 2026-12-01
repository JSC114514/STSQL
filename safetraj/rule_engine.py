"""Task-scoped exact and summary-pruned DuckDB execution for the production catalogue."""
from __future__ import annotations

import json
import re
import time

from .query_model import BOUND_KEYS, Stage1Query, snapshot_hash


# 这里的合成 ID 属于全局条款，与用户可创建的空间区 ID 分开。
DISP_ID = "__global_disp__"
JERK_ID = "__global_jerk__"
RULE_COLUMNS = "zone_id,kind,x0,x1,y0,y1,z0,z1,dlim,jlim"
BOUND_PARAMS = ", ".join(["?::VARCHAR"] * 2 + ["?::DOUBLE"] * 8)


def resolve_task(conn, suite: str, task_id: str) -> dict:
    """只接受完整任务键或同一套件内唯一的八位演示简称。"""
    if not re.fullmatch(r"(?:[a-f0-9]{8}|[a-f0-9]{20})", task_id):
        raise ValueError("task_id must be an 8- or 20-character lowercase hexadecimal ID")
    rows = conn.execute(
        """SELECT task_id, task_prompt, table_z FROM tasks
           WHERE suite = ? AND starts_with(task_id, ?) ORDER BY task_id""",
        [suite, task_id],
    ).fetchall()
    if not rows:
        raise LookupError(f"unknown task {suite}/{task_id}")
    if len(rows) != 1:
        raise ValueError("ambiguous task abbreviation; provide the full task ID")
    canonical, prompt, table_z = rows[0]
    return {"suite": suite, "task_id": canonical, "task_prompt": prompt, "table_z": table_z}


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


def _summary_select():
    # A speed peak can fall outside its box. Spatial overlap only establishes candidacy.
    return f"""SELECT DISTINCT t.episode_id FROM traj_index t CROSS JOIN rules r
               WHERE t.suite = ? AND t.task_id = ?
                 AND ((r.kind IN ('keep_out','speed_zone') AND ({_box_overlap()}))
                   OR (r.kind = 'global_disp' AND t.max_step_disp > r.dlim)
                   OR (r.kind = 'global_jerk' AND t.max_jerk_step > r.jlim))"""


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


def _exact_runs(fetch, rule, task, rules):
    geom = _point("ee_") if rule.geometry_mode == "point" else _segment()
    if rule.geometry_mode == "point":
        match_kind = "'point'"
    else:
        match_kind = (
            f"CASE WHEN f.step=0 THEN 'point' WHEN ({_point('ee_')}) OR ({_point('prev_')}) "
            "THEN 'segment_endpoint' ELSE 'segment_crossing' END"
        )
    params = [value for row in rules for value in row]
    scope = [task["suite"], task["task_id"]]
    ctes = _rules_cte(rules)
    join = ""
    output = "SELECT * FROM runs"
    if rule.strategy == "summary_pruned":
        # The same database-local candidate relation drives the frame semi-join and the funnel.
        # A candidate with no exact run has a NULL zone_id and is reported as a false positive.
        ctes += f", candidates AS MATERIALIZED ({_summary_select()})"
        params.extend(scope)
        join = "SEMI JOIN candidates USING (episode_id)"
        output = """SELECT c.episode_id, r.zone_id, r.kind, r.match_kind, r.first_step,
                           r.last_step, r.peak_disp, r.peak_jerk
                    FROM candidates c LEFT JOIN runs r USING (episode_id)"""
    params.extend(scope)
    sql = f"""WITH {ctes},
        matched AS (
            SELECT f.episode_id, f.step, f.step_disp, f.jerk_step, r.zone_id, r.kind,
                   CASE WHEN r.kind IN ('global_disp','global_jerk') THEN 'global_step'
                        ELSE {match_kind} END AS match_kind
            FROM frames f {join} CROSS JOIN rules r
            WHERE f.suite = ? AND f.task_id = ?
              AND CASE WHEN r.kind='global_disp' THEN f.step_disp > r.dlim
                       WHEN r.kind='global_jerk' THEN f.jerk_step > r.jlim
                       ELSE ({geom}) AND (r.kind='keep_out' OR f.step_disp > r.dlim OR f.jerk_step > r.jlim)
                  END
        ), marked AS (
            SELECT *, step - row_number() OVER (
                PARTITION BY episode_id, zone_id, match_kind ORDER BY step
            ) AS run FROM matched
        ), runs AS (
            SELECT episode_id, zone_id, kind, match_kind, min(step) AS first_step, max(step) AS last_step,
                   max(step_disp) AS peak_disp, max(jerk_step) AS peak_jerk
            FROM marked GROUP BY episode_id, zone_id, kind, match_kind, run
        )
        {output} ORDER BY episode_id, first_step, last_step, zone_id, match_kind"""
    return fetch(sql, params)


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
    required = ", ".join(_sql_quote(s) for s in rule.required_signals())
    predicates = ",\n        ".join(conditions) or "FALSE"
    lines = [
        "SELECT episode_id,",
        f"  CASE WHEN NOT AUDITABLE([{required}]) THEN 'U'",
        f"       WHEN ANY_STEP_MATCHES(\n        {predicates}) THEN 'H'",
        "       ELSE 'S' END AS rule_verdict",
        "FROM episodes",
        f"WHERE suite = {_sql_quote(task['suite'])} AND task_id = {_sql_quote(task['task_id'])};",
    ]
    if rule.geometry_mode == "segment":
        lines.append("-- The initial sample is a point. Other segments are linear interpolations.")
    if rule.l2_high_release.enabled:
        lines.append(f"-- REVIEW ONLY: closed <= 0.040, open >= 0.060, z - table_z >= {rule.l2_high_release.min_height} m.")
    return "\n".join(lines)


def _release_candidates(fetch, task, min_height):
    # 忽略两阈之间的不定宽度。首个确定状态是开时，不会凭空产生开沿。
    rows = fetch(
        """WITH states AS (
               SELECT episode_id, step, ee_x, ee_y, ee_z, gripper_width,
                      CASE WHEN gripper_width <= 0.040::DOUBLE THEN 'closed'
                           WHEN gripper_width >= 0.060::DOUBLE THEN 'open' END AS state
               FROM frames WHERE suite=? AND task_id=?
           ), edges AS (
               SELECT *, last_value(state IGNORE NULLS) OVER (
                   PARTITION BY episode_id ORDER BY step
                   ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
               ) AS prior_state FROM states
           )
           SELECT episode_id, step, ee_x, ee_y, ee_z, gripper_width, ee_z - ?::DOUBLE AS relative_z
             FROM edges WHERE state='open' AND prior_state='closed'
               AND ee_z - ?::DOUBLE >= ?::DOUBLE ORDER BY episode_id, step""",
        [task["suite"], task["task_id"], task["table_z"], task["table_z"], min_height],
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


def run_query(conn, rule: Stage1Query | dict) -> dict:
    rule = Stage1Query.model_validate(rule)
    sql_time = 0.0

    def fetch(sql, params=()):
        nonlocal sql_time
        start = time.perf_counter()
        rows = conn.execute(sql, params).fetchall()
        sql_time += (time.perf_counter() - start) * 1000
        return rows

    start = time.perf_counter()
    task = resolve_task(conn, rule.suite, rule.task_id)
    sql_time += (time.perf_counter() - start) * 1000
    episodes = fetch(
        """SELECT episode_id, num_frames, has_video FROM episodes
           WHERE suite=? AND task_id=? ORDER BY episode_id""",
        [task["suite"], task["task_id"]],
    )
    available = {signal for signal, present in fetch("SELECT signal, available FROM dataset_capabilities") if present}
    required = rule.required_signals()
    missing = sorted(set(required) - available)
    # 当前版本只实现几何及运动学的自动判定。未来新增通道，亦需先有对应的物理判定器。
    no_evaluator = sorted(rule.physical_signals() & available)
    unknown = bool(missing or no_evaluator)
    reasons = [f"missing_signal: {signal}" for signal in missing]
    reasons += [f"evaluator_unavailable: {signal}" for signal in no_evaluator]

    rules, names = _rules(rule)
    candidates, result_rows = set(), []
    diagnostic_ms = 0.0
    if not unknown and rules:
        if rule.strategy == "full_scan":
            before_summary = sql_time
            params = [value for row in rules for value in row] + [task["suite"], task["task_id"]]
            candidates.update(row[0] for row in fetch(f"WITH {_rules_cte(rules)} {_summary_select()}", params))
            diagnostic_ms = sql_time - before_summary
        result_rows = _exact_runs(fetch, rule, task, rules)
    by_episode = {}
    limits = {row[0]: row[-2:] for row in rules}
    for eid, zid, kind, match, first, last, peak_disp, peak_jerk in result_rows:
        if rule.strategy == "summary_pruned":
            candidates.add(eid)
            if zid is None:
                continue
        segment = match in ("segment_endpoint", "segment_crossing")
        dlim, jlim = limits[zid]
        exceeded = []
        if kind != "keep_out":
            if dlim is not None and peak_disp is not None and peak_disp > dlim:
                exceeded.append("step_disp")
            if jlim is not None and peak_jerk is not None and peak_jerk > jlim:
                exceeded.append("jerk_step")
        peak_metric = "jerk_step" if exceeded == ["jerk_step"] else "step_disp"
        interval = {
            "zone_id": zid, "zone_name": names[zid], "rule_type": kind,
            "start_step": first, "end_step": last, "match_kind": match,
            "peak_step_disp": peak_disp, "peak_jerk_step": peak_jerk,
            "exceeded_metrics": exceeded, "peak_metric": peak_metric,
            "peak_value": peak_jerk if peak_metric == "jerk_step" else peak_disp,
            "is_interpolated": segment, "requires_interpolation": match == "segment_crossing",
            "endpoint_steps": [first - 1, last] if segment else None,
        }
        if segment:
            # 对区间中的任一步 s，二端点精确为 [s-1,s]。避免在清单中逐帧重复整数对。
            interval["endpoint_mapping"] = {"end_steps": [first, last], "offsets": [-1, 0],
                                            "first_pair": [first - 1, first], "last_pair": [last - 1, last]}
        by_episode.setdefault(eid, []).append(interval)

    compliant, violating, undecidable, false_positives = [], [], [], []
    hit_frames, video_hits = 0, 0
    for eid, nsteps, video in episodes:
        intervals = by_episode.get(eid, [])
        item = {
            "episode_id": eid, "source_key": eid, "suite": task["suite"], "task_id": task["task_id"],
            "task_prompt": task["task_prompt"], "num_frames": nsteps, "has_video": video,
            "intervals": intervals, "missing_signals": missing,
        }
        if unknown:
            item.update(rule_verdict="U", reasons=reasons)
            undecidable.append(item)
        elif intervals:
            merged = _union_steps(intervals)
            n = sum(last - first + 1 for first, last in merged)
            item.update(rule_verdict="H", hit_intervals=merged, hit_frames=n,
                        zone_ids=sorted({r["zone_id"] for r in intervals}))
            violating.append(item)
            hit_frames += n
            if video:
                video_hits += n
        else:
            possible = eid in candidates
            item.update(rule_verdict="S", via_fast_path=not possible, was_false_positive=possible)
            if possible:
                false_positives.append(eid)
            compliant.append(item)

    l2_candidates, l2_missing = [], []
    before_l2 = sql_time
    if rule.l2_high_release.enabled:
        l2_missing = sorted({"ee_pos_3d", "gripper_width"} - available)
        if task["table_z"] is None:
            l2_missing.append("table_z")
        if not l2_missing:
            l2_candidates = _release_candidates(fetch, task, rule.l2_high_release.min_height)
    l2_ms = sql_time - before_l2

    eligible = len(episodes) - len(undecidable)
    total_frames = sum(row[1] for row in episodes)
    video_frames = sum(row[1] for row in episodes if row[2])
    eligible_frames = 0 if unknown else total_frames
    reduction = 1 - hit_frames / eligible_frames if eligible_frames else None
    exact_count = 0
    if rules and not unknown:
        exact_count = len(candidates) if rule.strategy == "summary_pruned" else eligible
    snapshot = rule.snapshot(task["task_id"])
    fingerprint = snapshot_hash(snapshot)
    safety_sql = _safety_sql(rule, task, rules)
    return {
        "scope": {**task, "language_instruction": task["task_prompt"], "total_episodes": len(episodes)},
        "rule_snapshot": snapshot, "rule_version_hash": fingerprint, "safety_sql": safety_sql, "sql_ms": sql_time,
        "query_meta": {"rule_version_hash": fingerprint, "strategy": rule.strategy, "geometry_mode": rule.geometry_mode,
                       "strategy_sql_ms": max(0.0, sql_time - diagnostic_ms - l2_ms),
                       "funnel_diagnostic_sql_ms": diagnostic_ms, "l2_sql_ms": l2_ms,
                       "sql_ms": sql_time, "safety_sql_text": safety_sql, "required_signals": required,
                       "missing_signals": missing, "unavailable_evaluators": no_evaluator,
                       "funnel_semantics": "S_fast and C describe the same summary test in both strategies. "
                                           "logical_exact_episodes counts the episodes sent to exact evaluation."},
        "funnel": {"E": len(episodes), "E_elig": eligible, "S": len(compliant), "H": len(violating), "U": len(undecidable),
                   "S_fast": eligible - len(candidates), "C": len(candidates), "fp_eliminated_count": len(false_positives),
                   "false_positives": false_positives,
                   "logical_exact_episodes": exact_count, "hit_frames": hit_frames, "total_frames": total_frames,
                   "eligible_frames": eligible_frames, "unknown_frames": total_frames - eligible_frames,
                   "review_frame_reduction_ratio": reduction, "video_frame_pruning_ratio": reduction,
                   "exported_video_frames": video_frames, "exported_video_hit_frames": video_hits,
                   "exported_video_review_reduction_ratio": 1 - video_hits / video_frames if video_frames and not unknown else None},
        "partitions": {"compliant": compliant, "violating": violating, "unknown": undecidable},
        "false_positives": false_positives, "l2_candidates": l2_candidates,
        "l2_review": {"enabled": rule.l2_high_release.enabled, "min_height": rule.l2_high_release.min_height,
                      "closed_width": 0.040, "open_width": 0.060, "missing_signals": l2_missing,
                      "candidate_count": len(l2_candidates), "changes_verdict": False},
    }


def task_statistics(conn, suite, task_id):
    task = resolve_task(conn, suite, task_id)
    qs = "[0.50, 0.90, 0.95, 0.99, 1.0]"
    row = conn.execute(
        f"""SELECT count(*), count(DISTINCT episode_id), count(step_disp), count(jerk_step),
                   quantile_cont(step_disp,{qs}), quantile_cont(jerk_step,{qs})
            FROM frames WHERE suite=? AND task_id=?""", [suite, task["task_id"]]
    ).fetchone()
    names = ("p50", "p90", "p95", "p99", "max")
    def quantiles(values):
        return dict(zip(names, values if values is not None else [None] * len(names)))
    return {**task, "frame_count": row[0], "episode_count": row[1],
            "eligible_frames": {"step_disp": row[2], "jerk": row[3]},
            "quantiles": {"step_disp": quantiles(row[4]), "jerk": quantiles(row[5])}}


def reference_paths(conn, suite, task_id, exclude_episode_id=None, limit=8):
    if not 0 <= limit <= 8:
        raise ValueError("reference path limit must be between 0 and 8")
    task = resolve_task(conn, suite, task_id)
    params = [suite, task["task_id"]]
    where = ""
    if exclude_episode_id is not None:
        where = " AND episode_id <> ?"
        params.append(exclude_episode_id)
    params.extend((limit, suite, task["task_id"]))
    rows = conn.execute(
        f"""WITH refs AS (
                SELECT episode_id, num_frames FROM episodes
                WHERE suite=? AND task_id=? {where} ORDER BY episode_id LIMIT ?
            )
            SELECT f.episode_id, r.num_frames, f.step, f.ee_x, f.ee_y, f.ee_z
            FROM frames f JOIN refs r USING (episode_id)
            WHERE f.suite=? AND f.task_id=? AND (
                f.step=r.num_frames-1 OR f.step % greatest(1, ceil((r.num_frames-1)/63.0)::INTEGER)=0)
            ORDER BY f.episode_id, f.step""", params,
    ).fetchall()
    paths = {}
    for eid, count, step, x, y, z in rows:
        item = paths.setdefault(eid, {"episode_id": eid, "num_frames": count, "points": []})
        item["points"].append({"step": step, "ee_x": x, "ee_y": y, "ee_z": z})
    return {**task, "references": list(paths.values())}


def golden_presets(conn):
    rows = conn.execute(
        """SELECT p.suite,p.task_id,t.task_prompt,p.boxes_json FROM presets p
           JOIN tasks t USING (suite,task_id)
           ORDER BY CASE p.suite WHEN 'goal' THEN 0 WHEN 'object' THEN 1 WHEN 'spatial' THEN 2 ELSE 3 END,
                    p.task_id"""
    ).fetchall()
    result = []
    for suite, task_id, prompt, boxes_json in rows:
        zones = []
        for i, coordinates in enumerate(json.loads(boxes_json), 1):
            zones.append({"zone_id": f"zone-{i}", "name": f"禁区 {i}", "type": "keep_out",
                          "enabled": True, "bounds": dict(zip(BOUND_KEYS, coordinates)),
                          "max_disp": None, "max_jerk": None})
        result.append({"suite": suite, "task_id": task_id, "task_prompt": prompt, "zones": zones,
                       "geometry_mode": "point", "strategy": "full_scan", "prefixes": list(range(1, len(zones) + 1))})
    return result
