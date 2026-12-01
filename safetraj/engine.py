# 两条查询路径共享逐帧条件，按连续步号返回可回放的证据区间。
"""Run two equivalent same-step rules against the immutable calibration database."""
import json
import time
from hashlib import sha256

# Stage 1 使用相同服务入口；旧单框查询仍可用于读取校准库。
from .rule_engine import golden_presets, reference_paths, resolve_task, run_query, task_statistics

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, StrictBool, model_validator

CLASSIC_ID = "spatial/1.0.0/train/libero_spatial-train.tfrecord-00000-of-00016/0"
CLASSIC_BOX = (-0.25, 0.05, -0.15, 0.15, 0.85, 1.10)
RULE_VERSION = "point-in-box-and-step-displacement/v1"


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    suite: str = Field(min_length=1, max_length=100)
    task_prompt: str | None = Field(default=None, max_length=2000)
    # 世界坐标顺序为 x下界、x上界、y下界、y上界、z下界、z上界，边界点计入。
    zone: tuple[FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat]
    min_step_disp: FiniteFloat = Field(ge=0)
    use_pruning: StrictBool = True

    @model_validator(mode="after")
    def check_zone(self):
        if any(self.zone[i] > self.zone[i + 1] for i in (0, 2, 4)):
            raise ValueError("Each lower coordinate must be <= its upper coordinate.")
        return self


def sql_text(rule):
    # 生成界面展示的 Safety-SQL；实际 DuckDB 查询在 query 中绑定参数。
    def string(value):
        return "'" + value.replace("'", "''") + "'"

    where = [f"suite = {string(rule.suite)}"]
    if rule.task_prompt is not None:
        where.append(f"task_prompt = {string(rule.task_prompt)}")
    bounds = ", ".join(str(v) for v in rule.zone)
    where += [f"IN_CLOSED_BOX(ee_x, ee_y, ee_z, [{bounds}])",
              f"step_disp > {rule.min_step_disp}"]
    return "SELECT episode_id, step\nFROM frames_with_task\nWHERE " + "\n  AND ".join(where) + "\nORDER BY episode_id, step;"


def query(conn, rule):
    # conn 是当前请求的数据库游标，rule 同时指定任务范围、空间框及单步位移阈值。
    scope_filter = "suite = ?"
    params = [rule.suite]
    if rule.task_prompt is not None:
        scope_filter += " AND task_prompt = ?"
        params.append(rule.task_prompt)

    scope = f"""scoped AS MATERIALIZED (
        SELECT episode_id, suite, task_prompt, num_frames
        FROM episodes WHERE {scope_filter}
    )"""
    candidate_cte = ""
    candidates = "scoped"
    if rule.use_pruning:
        # 粗筛保留包围盒相交且最大位移超阈值的轨迹，再检查两条件是否在同一步成立。
        candidates = "candidates"
        candidate_cte = """, candidates AS MATERIALIZED (
            SELECT s.episode_id FROM scoped s
            JOIN traj_index t USING (episode_id)
            WHERE t.max_x >= ? AND t.min_x <= ?
              AND t.max_y >= ? AND t.min_y <= ?
              AND t.max_z >= ? AND t.min_z <= ?
              AND t.max_step_disp > ?
        )"""
        params.extend([*rule.zone, rule.min_step_disp])
    params.extend([*rule.zone, rule.min_step_disp])

    # 相邻命中步的「步号 − 行号」相同，按此分组可得到包含两端的连续区间。
    sql = f"""
        WITH {scope}{candidate_cte},
        matched AS (
            SELECT f.episode_id, f.step,
                   f.step - row_number() OVER (PARTITION BY f.episode_id ORDER BY f.step) AS run_id
            FROM frames f JOIN {candidates} c USING (episode_id)
            WHERE f.ee_x BETWEEN ? AND ? AND f.ee_y BETWEEN ? AND ?
              AND f.ee_z BETWEEN ? AND ? AND f.step_disp > ?
        ), runs AS (
            SELECT episode_id, min(step) AS lo, max(step) AS hi, count(*) AS n
            FROM matched GROUP BY episode_id, run_id
        ), per_episode AS (
            SELECT episode_id, list([lo, hi] ORDER BY lo) AS intervals, sum(n) AS hit_frames
            FROM runs GROUP BY episode_id
        ), evidence AS (
            SELECT s.episode_id, s.suite, s.task_prompt, s.num_frames, p.intervals, p.hit_frames
            FROM per_episode p JOIN scoped s USING (episode_id)
        ), stats AS (
            SELECT (SELECT count(*) FROM scoped) AS eligible,
                   (SELECT count(*) FROM {candidates}) AS candidate
        )
        SELECT stats.eligible, stats.candidate, e.episode_id, e.suite, e.task_prompt,
               e.num_frames, e.intervals, e.hit_frames
        FROM stats LEFT JOIN evidence e ON true ORDER BY e.episode_id
    """
    # 两条路径都计入 SQL 执行及取回结果的时间。
    started = time.perf_counter()
    rows = conn.execute(sql, params).fetchall()
    elapsed = (time.perf_counter() - started) * 1000
    eligible, candidate = rows[0][:2]
    hits = [
        dict(episode_id=ep, suite=suite, task_prompt=task, num_frames=count,
             intervals=intervals, hit_frames=int(total))
        for _, _, ep, suite, task, count, intervals, total in rows if ep is not None
    ]
    return dict(safety_sql=sql_text(rule), eligible_episodes=eligible, candidate_episodes=candidate,
                hit_episodes=len(hits), pruned_ratio=(eligible - candidate) / eligible if eligible else None,
                query_ms=elapsed, hits=hits)


def metadata(conn):
    rows = conn.execute("""
        SELECT suite, task_prompt, min(min_x), max(max_x), min(min_y), max(max_y),
               min(min_z), max(max_z), max(max_step_disp), count(*)
        FROM traj_index GROUP BY suite, task_prompt ORDER BY suite, task_prompt
    """).fetchall()
    # 按套件和任务汇总坐标域，供前端在切换场景时重设坐标轴。
    scenes = [dict(suite=r[0], task_prompt=r[1], bounds=list(r[2:8]),
                   max_step_disp=r[8], num_episodes=r[9]) for r in rows]
    preset_row = conn.execute("SELECT suite, task_prompt FROM episodes WHERE episode_id = ?", [CLASSIC_ID]).fetchone()
    preset = None
    if preset_row:
        preset = dict(episode_id=CLASSIC_ID, rule=Rule(suite=preset_row[0], task_prompt=preset_row[1],
                      zone=CLASSIC_BOX, min_step_disp=0.010).model_dump(mode="json"))
    return dict(total_episodes=sum(r[9] for r in rows), suites=sorted({r[0] for r in rows}),
                tasks=sorted({r[1] for r in rows}), scenes=scenes, preset=preset, rule_version=RULE_VERSION)


def export_manifest(conn, rule, keep, exclude):
    # keep/exclude 是全库累计的人工决定；导出时另外保存当前规则及其命中区间。
    keep_set, exclude_set = set(keep), set(exclude)
    if len(keep_set) != len(keep) or len(exclude_set) != len(exclude) or keep_set & exclude_set:
        raise ValueError("Each episode can have only one review decision.")
    rows = conn.execute("SELECT episode_id, num_frames FROM episodes ORDER BY episode_id").fetchall()
    all_ids = {row[0] for row in rows}
    if (keep_set | exclude_set) - all_ids:
        raise ValueError("A review decision references an episode outside the loaded dataset.")
    matches = query(conn, rule)
    # 有序的来源键与帧数标识本次清单所对应的数据范围。
    inventory_digest = sha256(json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    return dict(schema_version="safetraj-cleaning-manifest/v1", rule_version=RULE_VERSION,
                source=dict(dataset="LIBERO no_noops RLDS", version="1.0.0", split="train",
                            inventory_sha256=inventory_digest,
                            episode_key="suite/version/split/shard/zero_based_record"),
                rule=rule.model_dump(mode="json"), safety_sql=matches["safety_sql"],
                keep=sorted(keep_set), exclude=sorted(exclude_set),
                unreviewed=sorted(all_ids - keep_set - exclude_set), remaining=sorted(all_ids - exclude_set),
                counts=dict(total=len(rows), kept=len(keep_set), excluded=len(exclude_set),
                            unreviewed=len(rows) - len(keep_set) - len(exclude_set),
                            remaining=len(rows) - len(exclude_set)),
                current_rule_hits=matches["hits"],
                decision_scope="Global explicit episode decisions; current_rule_hits records the current rule only.")
