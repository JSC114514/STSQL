"""Stage 1 production schema. All lengths are metres and all times are retained steps."""
import json

import duckdb

from .ingest import TIME_BASE


CAPABILITIES = {
    "ee_pos_3d": True, "step_disp": True, "jerk": True, "gripper_width": True,
    "dual_rgb_video": True, "contact_force": False, "joint_torque": False,
    "object_6dof_pose": False, "held_object_truth": False, "collision_label": False,
}
FRAME_FIELDS = (
    "eid", "step", "ee_x", "ee_y", "ee_z", "prev_x", "prev_y", "prev_z",
    "step_disp", "jerk_step", "finger_l", "finger_r", "gripper_width",
)


def build_catalog(path, frame_csv, episodes, tasks, media, presets, fingerprint):
    """在尚未发布的 path 建库。frame_csv 由 RLDS 原始状态计算，其他行来自冻结清册。"""
    video_paths = {row["episode_id"]: row["path"] for row in media}
    with duckdb.connect(str(path)) as db:
        db.execute("SET threads=1")
        db.execute("""CREATE TABLE episodes (
            eid INTEGER, episode_id VARCHAR PRIMARY KEY, suite VARCHAR, task_id VARCHAR,
            task_prompt VARCHAR, num_frames INTEGER, has_video BOOLEAN, video_path VARCHAR,
            time_base_note VARCHAR, source_key VARCHAR GENERATED ALWAYS AS (episode_id))""")
        db.execute("BEGIN")
        db.executemany(
            """INSERT INTO episodes (eid,episode_id,suite,task_id,task_prompt,num_frames,
                                     has_video,video_path,time_base_note)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            [(r["eid"], r["episode_id"], r["suite"], r["task_id"], r["task_prompt"],
              r["num_frames"], r["episode_id"] in video_paths, video_paths.get(r["episode_id"]),
              TIME_BASE) for r in episodes],
        )
        # 输入的 eid 仅作关联键；物理行序以可公开复查的来源键和步号为准。
        columns = {field: "INTEGER" if field in ("eid", "step") else "DOUBLE"
                   for field in FRAME_FIELDS}
        db.execute("""CREATE TEMP TABLE numeric_input AS SELECT * FROM read_csv(
                    ?, header=true, auto_detect=false, delim=',', columns="""
                   + str(columns) + ", nullstr='')", [str(frame_csv)])
        db.execute("""CREATE TABLE frames (
            suite VARCHAR, task_id VARCHAR, episode_id VARCHAR, step INTEGER,
            ee_x DOUBLE, ee_y DOUBLE, ee_z DOUBLE, prev_x DOUBLE, prev_y DOUBLE, prev_z DOUBLE,
            step_disp DOUBLE, jerk_step DOUBLE, finger_l DOUBLE, finger_r DOUBLE,
            gripper_width DOUBLE, gripper_open DOUBLE GENERATED ALWAYS AS (gripper_width))""")
        db.execute("""INSERT INTO frames SELECT e.suite, e.task_id, e.episode_id, f.* EXCLUDE (eid)
                      FROM numeric_input f JOIN episodes e USING(eid)
                      ORDER BY e.suite, e.task_id, e.episode_id, f.step""")
        db.execute("""CREATE TABLE traj_index AS
            SELECT e.episode_id, e.suite, e.task_id, e.task_prompt,
                   min(ee_x) min_x, max(ee_x) max_x, min(ee_y) min_y, max(ee_y) max_y,
                   min(ee_z) min_z, max(ee_z) max_z,
                   max(step_disp) max_step_disp, max(jerk_step) max_jerk_step
            FROM frames f JOIN episodes e USING(episode_id)
            GROUP BY e.episode_id, e.suite, e.task_id, e.task_prompt
            ORDER BY e.suite, e.task_id, e.episode_id""")
        db.execute("""CREATE TABLE tasks (suite VARCHAR, task_id VARCHAR, task_prompt VARCHAR,
                    table_z DOUBLE NOT NULL, PRIMARY KEY(suite,task_id))""")
        db.executemany("INSERT INTO tasks VALUES (?,?,?,?)", tasks)
        db.execute("""CREATE TABLE presets (suite VARCHAR, task_id VARCHAR, boxes_json VARCHAR,
                    PRIMARY KEY(suite,task_id))""")
        db.executemany("INSERT INTO presets VALUES (?,?,?)",
                       [(suite, tid, json.dumps(boxes)) for suite, tid, boxes in presets])
        db.execute("CREATE TABLE dataset_capabilities(signal VARCHAR PRIMARY KEY, available BOOLEAN)")
        db.executemany("INSERT INTO dataset_capabilities VALUES (?,?)", list(CAPABILITIES.items()))
        db.execute("""CREATE TABLE dataset_info (inventory_sha256 VARCHAR, episode_count INTEGER,
                                                 frame_count INTEGER)""")
        db.execute("""INSERT INTO dataset_info SELECT ?, count(*), sum(num_frames) FROM episodes""",
                   [fingerprint])
        # 三个 NULL 区间对应“无前驱/差分历史不足”，不能用零代替。
        errors = db.execute("""SELECT count(*) FROM frames WHERE
            (prev_x IS NULL) IS DISTINCT FROM (step=0) OR
            (prev_y IS NULL) IS DISTINCT FROM (step=0) OR
            (prev_z IS NULL) IS DISTINCT FROM (step=0) OR
            (step_disp IS NULL) IS DISTINCT FROM (step=0) OR
            (jerk_step IS NULL) IS DISTINCT FROM (step<3)""").fetchone()[0]
        bad_lengths = db.execute("""SELECT count(*) FROM episodes e LEFT JOIN (
            SELECT episode_id,count(*) n,min(step) first_step,max(step) last_step
            FROM frames GROUP BY episode_id) f USING(episode_id)
            WHERE f.n IS DISTINCT FROM e.num_frames OR first_step!=0 OR last_step!=e.num_frames-1
            """).fetchone()[0]
        if errors or bad_lengths:
            raise ValueError(f"Invalid frame rows: {errors} invalid differences, {bad_lengths} lengths")
        db.execute("COMMIT")
        db.execute("CHECKPOINT")
