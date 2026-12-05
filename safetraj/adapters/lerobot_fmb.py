"""Franka FMB LeRobot v3. Pose in base frame, force and torque in the EE frame."""
from hashlib import sha256
import json

from .base import DatasetMetadata, NormalizedDataset, sql_text
from ..release_io import sha256_file


def normalized_fmb_frames(conn, numeric_relation):
    """从真实数值分片读取已登记 episode 的采样行。切片与全量复用同一套单位和差分。"""
    conn.execute(f"""CREATE TEMP VIEW fmb_raw AS SELECT k.episode_id,k.suite,k.task_id,
        f.frame_index::INTEGER AS step,f."observation.state.ee_pose"[1]::DOUBLE ee_x,
        f."observation.state.ee_pose"[2]::DOUBLE ee_y,f."observation.state.ee_pose"[3]::DOUBLE ee_z,
        f."observation.force"::DOUBLE[3] force_xyz,f."observation.torque"::DOUBLE[3] torque_xyz,
        f."observation.state.joint_position"::DOUBLE[7] joint_angles,
        f."observation.state.gripper"::DOUBLE gripper_state
        FROM {numeric_relation} f JOIN fmb_keys k ON k.idx=f.episode_index""")
    axes = "xyz"
    prev = ",".join(f"lag(ee_{a}) OVER w AS prev_{a}" for a in axes)
    # Explicit backward differences respect episode boundaries and NULL propagation.
    delta = ",".join(f"ee_{a}-prev_{a} AS d{a}" for a in axes)
    j3 = ",".join(f"d{a}-2*lag(d{a}) OVER w+lag(d{a},2) OVER w AS j{a}" for a in axes)
    window = " WINDOW w AS (PARTITION BY episode_id ORDER BY step)"
    force = "sqrt(" + "+".join(f"power(force_xyz[{j}],2)" for j in range(1,4)) + ")"
    return f"""WITH p AS (SELECT *,{prev} FROM fmb_raw {window}),
        d AS (SELECT *,{delta} FROM p), j AS (SELECT *,{j3} FROM d {window})
        SELECT suite,task_id,episode_id,step,ee_x,ee_y,ee_z,prev_x,prev_y,prev_z,
        sqrt(dx*dx+dy*dy+dz*dz) step_disp,sqrt(jx*jx+jy*jy+jz*jz) jerk_step,
        NULL::DOUBLE finger_l,NULL::DOUBLE finger_r,NULL::DOUBLE gripper_width,
        1-gripper_state AS gripper_open,gripper_state,
        CASE WHEN isfinite({force}) THEN {force} END contact_force,force_xyz,torque_xyz,joint_angles FROM j"""


class FmbAdapter:
    def __init__(self, source):
        self.source = source
        self.selection = json.loads((source / "selection.json").read_text())
        self.metadata = DatasetMetadata(
            "fmb", "Berkeley FMB multi-object", "LeRobot v3 Parquet + MP4",
            self.selection["revision"], "train", False, self.selection["fps"],
            "Franka robot base, metres; estimated external force in EE coordinates (N). "
            "Nominal 10 Hz source grid, one captured sample per video frame; upstream has no hardware timestamps.")

    def prepare(self, conn, assets):
        src, m = self.source, self.selection
        numeric = src/"selected.parquet"
        if sha256_file(numeric) != m["selected_parquet_sha256"]:
            raise ValueError("Selected FMB Parquet checksum mismatch")
        first = m["episodes"][0]
        suite = first["board"]
        task = f"object-{first['object_id']}-assembly"
        prompt = f"Insert object {first['object_id']} on {suite.replace('_',' ')}"
        clock = self.metadata.coordinate_frame_note
        conn.execute("CREATE TEMP TABLE fmb_keys(idx BIGINT, episode_id VARCHAR,source_key VARCHAR,"
                     "suite VARCHAR,task_id VARCHAR,task_prompt VARCHAR,num_frames INTEGER,has_video BOOLEAN,"
                     "video_path VARCHAR,time_base_note VARCHAR)")
        keys = []
        for e in m["episodes"]:
            if (e['board'],e['object_id'],set(e['primitives'])) != (suite,first['object_id'],set(first['primitives'])):
                raise ValueError("FMB slice mixes tasks")
            index = e["global_index"]
            key = f"fmb/{m['revision'][:12]}/{index:06}"
            video = assets / e["media"]["path"]
            if sha256_file(video) != e["media"]["sha256"]:
                raise ValueError(f"Bad FMB media for {key}")
            keys.append((index,key,f"{m['repo']}@{m['revision']}#episode={index}",suite,task,prompt,
                         e["n_frames"],True,e["media"]["path"],clock))
        conn.executemany("INSERT INTO fmb_keys VALUES (?,?,?,?,?,?,?,?,?,?)",keys)
        frames = normalized_fmb_frames(conn, f"read_parquet({sql_text(numeric)})")
        bounds = []
        for axis in axes:
            bounds.extend(conn.execute(f"SELECT quantile_cont(ee_{axis},[.25,.75]) FROM fmb_raw").fetchone()[0])
        caps = {
            "ee_pos_3d": (True,"observation.state.ee_pose[0:3], metres in base frame"),
            "joint_angles_7": (True,"observation.state.joint_position, radians"),
            "step_disp": (True,"m per retained step"), "jerk": (True,"m per retained step cubed"),
            "gripper_state": (True,"Binary upstream gripper, 0=open and 1=closed"),
            "gripper_width": (False,"Source gripper is binary; no finger separation in metres"),
            "dual_rgb_video": (True,"side_1 left, wrist_1 right; RGB 256 by 256 each"),
            "contact_force": (True,"L2 norm of observation.force, N; recorded Franka external-wrench estimate"),
            "ee_torque": (True,"observation.torque, Nm in EE frame"),
            "joint_torque": (False,"EE torque is not joint torque"), "collision_label": (False,"No collision labels"),
            "object_6dof_pose": (False,"No per-step object poses"), "held_object_truth": (False,"No held-object truth"),
        }
        fingerprint = sha256(json.dumps([m['repo'],m['revision'],m['selected_parquet_sha256'],
                              [(e['global_index'],e['media']['sha256']) for e in m['episodes']]],
                              separators=(',',':')).encode()).hexdigest()
        return NormalizedDataset(
            "SELECT DISTINCT suite,task_id,task_prompt,NULL::DOUBLE table_z,NULL::VARCHAR scene_path FROM fmb_keys",
            "SELECT * EXCLUDE(idx) FROM fmb_keys",frames,
            f"SELECT DISTINCT suite,task_id,{sql_text(json.dumps([bounds]))} boxes_json,0 AS priority,"
            "15.0::DOUBLE AS force_threshold FROM fmb_keys", caps, fingerprint)
