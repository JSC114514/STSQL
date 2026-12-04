"""Per-step, nullable clause predicates used by the production query engine."""

from collections import defaultdict
from dataclasses import dataclass, field
from math import isfinite

PHYSICAL = {
    "contact_force": "Contact Force",
    "collision_label": "Collision Label",
    "object_6dof_pose": "Non-target Displacement",
    "joint_torque": "Joint Torque",
    "held_object_truth": "Held Object",
}


@dataclass
class Clause:
    key: str
    name: str
    kind: str
    signals: tuple
    minimum_steps: int = 1
    absent: tuple = ()
    unavailable: bool = False
    disp: float | None = None
    jerk: float | None = None


@dataclass
class Observations:
    # Unlisted observed steps are known F. A missing channel is stored once per clause.
    hits: dict = field(default_factory=dict)
    unknown: set = field(default_factory=set)
    partial: set = field(default_factory=set)


def declarations(rule, parameters, names, available, numeric_force=False):
    clauses = []
    for key, kind, *bounds_and_limits in parameters:
        disp, jerk = bounds_and_limits[-2:]
        signals = []
        if kind in ("keep_out", "speed_zone"):
            signals.append("ee_pos_3d")
        if kind in ("speed_zone", "global_disp"):
            signals.append("step_disp")
        if kind == "global_jerk" or (kind == "speed_zone" and jerk is not None):
            signals.append("jerk")
        minimum = {"global_jerk": 4, "speed_zone": 2, "global_disp": 2}.get(kind, 1)
        clauses.append(Clause(key, names[key], kind, tuple(signals), minimum,
                              tuple(sorted(set(signals) - available)), False, disp, jerk))
    for signal in sorted(rule.physical_signals()):
        key = signal if signal not in names else f"__{signal}__"
        present = signal in available
        measured = signal == "contact_force" and numeric_force
        clauses.append(Clause(key, PHYSICAL[signal], "force" if measured else "physical", (signal,),
                              absent=() if present else (signal,), unavailable=present and not measured))
    return clauses


def sparse_truth(fetch, rule, task, parameters, rules_cte, point, segment, overlap, ds):
    """Return only hits or incomplete observations; F is implicit at every other declared step.

    Reconstruct expected steps from episodes.num_frames so a missing row survives pruning.
    Candidate pairs are scoped to a clause; negative pairs still undergo the coverage check.
    """
    observations = defaultdict(Observations)
    candidates = set()
    if not parameters:
        return observations, candidates
    scope = ds.args + [task["suite"], task["task_id"]]
    params = [v for row in parameters for v in row] + scope * 3
    exact_geometry = point("ee_") if rule.geometry_mode == "point" else segment()
    exact_geometry = exact_geometry.replace("r.", "f.")
    is_segment = rule.geometry_mode == "segment"
    if is_segment:
        hit_kind = ("CASE WHEN step=0 THEN 'point' WHEN (" + point("ee_") + ") OR ("
                    + point("prev_") + ") THEN 'segment_endpoint' ELSE 'segment_crossing' END")
        hit_kind = hit_kind.replace("r.", "f.")
    else:
        hit_kind = "'point'"
    numeric_coords = " AND ".join(f"coalesce(isfinite(ee_{ax}),false)" for ax in "xyz")
    if is_segment:
        pred = " AND ".join(f"coalesce(isfinite(prev_{ax}),false)" for ax in "xyz")
        numeric_coords += f" AND (step=0 OR (previous_point_present AND {pred}))"
    from_pairs = "FROM pairs f"
    skip = ""
    if rule.strategy == "summary_pruned":
        keys = "USING (episode_id,zone_id)"
        from_pairs += f" SEMI JOIN candidates {keys}"
        skip = (f"UNION ALL SELECT f.*, FALSE AS inside FROM pairs f "
                f"ANTI JOIN candidates {keys}")
    previous_present = ("lag(coalesce(isfinite(ee_x) AND isfinite(ee_y) AND isfinite(ee_z),false),1,false)"
                        " OVER (PARTITION BY e.episode_id ORDER BY e.step)") if is_segment else "TRUE"
    sql = f"""WITH {rules_cte(parameters)},
        candidates AS MATERIALIZED (
            SELECT t.episode_id,r.zone_id FROM traj_index t CROSS JOIN rules r
            WHERE {ds.task_filter("t.")} AND (
                (r.kind IN ('keep_out','speed_zone') AND ({overlap()}))
                OR (r.kind='global_disp' AND t.max_step_disp > r.dlim)
                OR (r.kind='global_jerk' AND t.max_jerk_step > r.jlim))
        ), expected AS (
            SELECT episode_id,num_frames,unnest(range(num_frames)) AS step
            FROM episodes WHERE {ds.task_filter()}
        ), stored AS (
            SELECT * FROM frames WHERE {ds.task_filter()}
        ), samples AS (
            SELECT e.episode_id,e.step,e.num_frames,f.ee_x,f.ee_y,f.ee_z,
                   f.prev_x,f.prev_y,f.prev_z,f.step_disp,f.jerk_step,
                   {previous_present} AS previous_point_present
            FROM expected e LEFT JOIN stored f USING (episode_id,step)
        ), pairs AS (
            SELECT s.*,r.* FROM samples s CROSS JOIN rules r
        ), geometry AS (
            SELECT f.*, CASE WHEN kind IN ('keep_out','speed_zone')
                        THEN {exact_geometry} ELSE FALSE END AS inside {from_pairs}
            {skip}
        ), quality AS (
            SELECT *, kind IN ('keep_out','speed_zone') AND NOT ({numeric_coords}) AS bad_xyz,
                   kind IN ('speed_zone','global_disp') AND step>=1
                       AND NOT coalesce(isfinite(step_disp),false) AS bad_disp,
                   (kind='global_jerk' OR (kind='speed_zone' AND jlim IS NOT NULL))
                       AND step>=3 AND NOT coalesce(isfinite(jerk_step),false) AS bad_jerk
            FROM geometry
        ), predicates AS (
            SELECT *, CASE WHEN bad_xyz THEN NULL ELSE inside END AS in_box,
                   CASE WHEN dlim IS NULL THEN FALSE WHEN num_frames<2 THEN NULL
                        WHEN step<1 THEN FALSE WHEN bad_disp THEN NULL ELSE step_disp>dlim END AS fast,
                   CASE WHEN jlim IS NULL THEN FALSE WHEN num_frames<4 THEN NULL
                        WHEN step<3 THEN FALSE WHEN bad_jerk THEN NULL ELSE jerk_step>jlim END AS rough
            FROM quality
        ), evaluated AS (
            SELECT f.*, CASE kind WHEN 'global_disp' THEN fast WHEN 'global_jerk' THEN rough
                             WHEN 'keep_out' THEN in_box ELSE in_box AND (fast OR rough) END AS truth,
                   CASE WHEN kind IN ('global_disp','global_jerk') THEN 'global_step'
                        ELSE {hit_kind} END AS match_kind
            FROM predicates f
        )
        SELECT episode_id,zone_id,step,truth,match_kind,
               CASE WHEN isfinite(step_disp) THEN step_disp END,
               CASE WHEN isfinite(jerk_step) THEN jerk_step END,bad_xyz,bad_disp,bad_jerk
        FROM evaluated WHERE truth IS DISTINCT FROM FALSE OR bad_xyz OR bad_disp OR bad_jerk
        UNION ALL
        SELECT episode_id,zone_id,NULL,NULL,NULL,NULL,NULL,FALSE,FALSE,FALSE FROM candidates"""
    for eid, key, step, truth, kind, disp, jerk, xyz_gap, disp_gap, jerk_gap in fetch(sql, params):
        if step is None:
            candidates.add(eid)
            continue
        item = observations[(eid, key)]
        if truth is True:
            item.hits[step] = (kind, disp, jerk)
        elif truth is None:
            item.unknown.add(step)
        for missing, signal in ((xyz_gap, "ee_pos_3d"), (disp_gap, "step_disp"), (jerk_gap, "jerk")):
            if missing:
                item.partial.add(signal)
    return observations, candidates


def force_truth(fetch, rule, ds, task, clause, observations):
    """A complete finite summary can clear an episode; a missing sample must survive pruning."""
    scope = ds.args + [task["suite"], task["task_id"]]
    restrict = "SEMI JOIN candidates USING(episode_id)" if rule.strategy == "summary_pruned" else ""
    sql = f"""WITH eligible AS MATERIALIZED (
            SELECT episode_id,num_frames FROM episodes WHERE {ds.task_filter()}),
        stored AS (SELECT episode_id,step,contact_force FROM frames WHERE {ds.task_filter()}),
        samples AS MATERIALIZED (
            SELECT e.episode_id,u.step,f.contact_force AS force_n
            FROM eligible e CROSS JOIN LATERAL unnest(range(e.num_frames)) u(step)
            LEFT JOIN stored f ON f.episode_id=e.episode_id AND f.step=u.step),
        summaries AS (SELECT * FROM traj_index WHERE {ds.task_filter()}),
        candidates AS MATERIALIZED (
            SELECT e.episode_id FROM eligible e LEFT JOIN summaries t USING(episode_id)
            WHERE t.observed_contact_force_steps IS DISTINCT FROM e.num_frames
               OR t.missing_contact_force_steps IS DISTINCT FROM 0
               OR t.max_contact_force IS NULL OR t.max_contact_force > ?::DOUBLE
            UNION SELECT episode_id FROM samples WHERE NOT coalesce(isfinite(force_n),false)),
        exact AS (SELECT s.* FROM samples s {restrict})
        SELECT episode_id,step,force_n FROM exact
            WHERE NOT coalesce(isfinite(force_n),false) OR force_n > ?::DOUBLE
        UNION ALL SELECT episode_id,NULL,NULL FROM candidates"""
    candidates = set()
    for eid, step, value in fetch(sql, scope * 3 + [rule.force_limit, rule.force_limit]):
        if step is None:
            candidates.add(eid)
            continue
        item = observations[(eid, clause.key)]
        if value is None or not isfinite(value):
            item.unknown.add(step)
            item.partial.add("contact_force")
        else:
            item.hits[step] = ("force_step", None, None, value)
    return candidates


def _interval(clause, steps):
    first, last = steps[0][0], steps[-1][0]
    kinds = {sample[1][0] for sample in steps}
    kind = next(iter(kinds)) if len(kinds) == 1 else "mixed"
    disp = max((s[1][1] for s in steps if s[1][1] is not None), default=None)
    jerk = max((s[1][2] for s in steps if s[1][2] is not None), default=None)
    exceeded = []
    if clause.kind != "keep_out":
        if clause.disp is not None and disp is not None and disp > clause.disp:
            exceeded.append("step_disp")
        if clause.jerk is not None and jerk is not None and jerk > clause.jerk:
            exceeded.append("jerk_step")
    segment = bool(kinds & {"segment_endpoint", "segment_crossing"})
    peak_metric = "jerk_step" if exceeded == ["jerk_step"] else "step_disp"
    interval = dict(zone_id=clause.key, zone_name=clause.name, rule_type=clause.kind,
                    start_step=first, end_step=last, match_kind=kind, peak_step_disp=disp,
                    peak_jerk_step=jerk, exceeded_metrics=exceeded, peak_metric=peak_metric,
                    peak_value=jerk if peak_metric == "jerk_step" else disp,
                    is_interpolated=segment, requires_interpolation="segment_crossing" in kinds,
                    endpoint_steps=[max(0, first-1), last] if segment else None)
    if clause.kind == "force":
        peak = max(sample[1][3] for sample in steps)
        interval.update(peak_contact_force_n=peak, peak_metric="contact_force", peak_value=peak,
                        exceeded_metrics=["contact_force"])
    if segment:
        interval["endpoint_mapping"] = dict(end_steps=[first,last], offsets=[-1,0],
                                            first_pair=[max(0, first-1),first], last_pair=[last-1,last])
    return interval


def intervals(clause, hits, *, allowed=None, split_match=False):
    """Clause runs merge all adjacent hits. Legacy display additionally splits on match kind."""
    runs, group = [], []
    for step, sample in sorted(hits.items()):
        if allowed is not None and step not in allowed:
            continue
        if group and (step != group[-1][0] + 1 or (split_match and sample[0] != group[-1][1][0])):
            runs.append(_interval(clause, group))
            group = []
        group.append((step, sample))
    if group:
        runs.append(_interval(clause, group))
    return runs


def evaluate_episode(eid, count, clauses, observations, combinator):
    domain = set(range(count))
    certain = set(domain) if combinator == "AND" and clauses else set()
    possible = certain.copy()
    outputs, evidence = [], []
    for clause in clauses:
        item = observations.get((eid, clause.key), Observations())
        missing = set(clause.absent) | item.partial
        unknown = item.unknown
        reasons = []
        if clause.absent:
            reasons.extend("missing_signal: " + s for s in clause.absent)
        if clause.unavailable:
            reasons.append("evaluator_unavailable: " + clause.signals[0])
        if item.partial:
            reasons.extend("incomplete_steps: " + s for s in sorted(item.partial))
        insufficient = count < clause.minimum_steps
        if insufficient and not (clause.absent or clause.unavailable):
            reasons.append("no_comparable_steps: " + ", ".join(clause.signals))
        if clause.absent or clause.unavailable or insufficient:
            unknown = domain
        hits = set(item.hits)
        if unknown and not reasons:
            reasons.append("no_comparable_steps: " + ", ".join(clause.signals))
        known = not (missing or clause.unavailable or insufficient or unknown)
        status = "T" if hits else ("?" if unknown or insufficient else "F")
        if combinator == "OR":
            certain.update(hits)
            possible.update(hits | unknown)
        else:
            certain.intersection_update(hits)
            possible.intersection_update(hits | unknown)
        outputs.append(dict(clause_id=clause.key, clause_name=clause.name,
                            is_observable=known, status=status, hit_intervals=intervals(clause,item.hits),
                            missing_signals=sorted(missing), reason="; ".join(reasons) or
                            ("observed_hit" if hits else "observed_no_hit")))
        evidence.append((clause, item))
    verdict = "H" if certain else ("U" if possible or (not count and clauses) else "S")
    display = []
    for clause, item in evidence:
        display.extend(intervals(clause, item.hits, allowed=certain, split_match=True))
    display.sort(key=lambda i:(i["start_step"],i["end_step"],i["zone_id"],i["match_kind"]))
    return verdict, outputs, display
