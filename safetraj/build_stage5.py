"""Build an independent multi-dataset staging catalogue. Never switch the active release."""
import argparse
from dataclasses import astuple
from hashlib import sha256
from importlib import import_module
import json
import os
from pathlib import Path
import tempfile

import duckdb

from .adapters.base import DatasetAdapter, sql_text
from .adapters.lerobot_fmb import FmbAdapter
from .adapters.rlds_libero import LiberoAdapter
from .release_io import sha256_file
from .rlds import add_rlds_argument

ROOT = Path(__file__).resolve().parents[1]
TABLES = {
    "datasets": """dataset_id VARCHAR PRIMARY KEY,display_name VARCHAR,source_format VARCHAR,version VARCHAR,
        split VARCHAR,has_scene_glb BOOLEAN,default_fps DOUBLE,coordinate_frame_note VARCHAR,is_default BOOLEAN,
        inventory_sha256 VARCHAR,episode_count BIGINT,frame_count BIGINT,calibration_preset JSON""",
    "dataset_capabilities": """dataset_id VARCHAR,signal_name VARCHAR,available BOOLEAN,description VARCHAR,
        PRIMARY KEY(dataset_id,signal_name)""",
    "tasks": """dataset_id VARCHAR,suite VARCHAR,task_id VARCHAR,task_prompt VARCHAR,table_z DOUBLE,scene_path VARCHAR,
        PRIMARY KEY(dataset_id,suite,task_id)""",
    "episodes": """dataset_id VARCHAR,suite VARCHAR,task_id VARCHAR,episode_id VARCHAR,source_key VARCHAR,
        task_prompt VARCHAR,num_frames INTEGER,num_steps INTEGER GENERATED ALWAYS AS (num_frames),
        has_video BOOLEAN,video_path VARCHAR,video_relpath VARCHAR GENERATED ALWAYS AS (video_path),time_base_note VARCHAR,
        PRIMARY KEY(dataset_id,episode_id)""",
    "frames": """dataset_id VARCHAR,suite VARCHAR,task_id VARCHAR,episode_id VARCHAR,step INTEGER,ee_x DOUBLE,
        ee_y DOUBLE,ee_z DOUBLE,prev_x DOUBLE,prev_y DOUBLE,prev_z DOUBLE,step_disp DOUBLE,jerk_step DOUBLE,
        finger_l DOUBLE,finger_r DOUBLE,gripper_width DOUBLE,gripper_open DOUBLE,gripper_state DOUBLE,
        contact_force DOUBLE,force_xyz DOUBLE[3],torque_xyz DOUBLE[3],joint_angles DOUBLE[7],
        ee_xyz DOUBLE[] GENERATED ALWAYS AS (CASE WHEN ee_x IS NOT NULL AND ee_y IS NOT NULL AND ee_z IS NOT NULL
            THEN [ee_x,ee_y,ee_z] END),
        prev_xyz DOUBLE[] GENERATED ALWAYS AS (CASE WHEN prev_x IS NOT NULL AND prev_y IS NOT NULL AND prev_z IS NOT NULL
            THEN [prev_x,prev_y,prev_z] END),
        jerk DOUBLE GENERATED ALWAYS AS (jerk_step)""",
    "presets": """dataset_id VARCHAR,suite VARCHAR,task_id VARCHAR,boxes_json VARCHAR,priority INTEGER,force_threshold DOUBLE""",
}


def write_catalog(conn, assets, adapters: list[DatasetAdapter]):
    for name, columns in TABLES.items():
        conn.execute(f"CREATE TABLE {name} ({columns})")
    for i, adapter in enumerate(adapters):
        metadata = adapter.metadata
        data = adapter.prepare(conn, assets)
        key = sql_text(metadata.dataset_id)
        for table, source, order in [
                ("tasks",data.tasks_sql,"suite,task_id"),("presets",data.presets_sql,"priority,task_id"),
                ("episodes",data.episodes_sql,"suite,task_id,episode_id"),
                ("frames",data.frames_sql,"suite,task_id,episode_id,step")]:
            conn.execute(f"INSERT INTO {table} BY NAME SELECT {key} AS dataset_id,* FROM ({source}) ORDER BY {order}")
        n, steps = conn.execute("SELECT count(*),sum(num_frames) FROM episodes WHERE dataset_id=?",
                                [metadata.dataset_id]).fetchone()
        actual = conn.execute("SELECT count(*) FROM frames WHERE dataset_id=?", [metadata.dataset_id]).fetchone()[0]
        if actual != steps:
            raise ValueError(f"Frame count mismatch for {metadata.dataset_id}")
        conn.execute("INSERT INTO datasets VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     [*astuple(metadata),i==0,data.fingerprint,n,steps,json.dumps(data.calibration_preset)])
        conn.executemany("INSERT INTO dataset_capabilities VALUES (?,?,?,?)",
                         [(metadata.dataset_id,signal,*definition) for signal,definition in data.capabilities.items()])
    conn.execute("""CREATE TABLE traj_index AS SELECT e.dataset_id,e.suite,e.task_id,e.episode_id,e.task_prompt,
        min(ee_x) min_x,max(ee_x) max_x,min(ee_y) min_y,max(ee_y) max_y,min(ee_z) min_z,max(ee_z) max_z,
        max(step_disp) max_step_disp, max(jerk_step) max_jerk_step,max(contact_force) max_contact_force,
        count(contact_force)::BIGINT AS observed_contact_force_steps,
        (max(e.num_frames)-count(contact_force))::BIGINT AS missing_contact_force_steps
        FROM episodes e LEFT JOIN frames f USING(dataset_id,suite,task_id,episode_id) GROUP BY ALL
        ORDER BY e.dataset_id,e.suite,e.task_id,e.episode_id""")
    fingerprint = sha256(json.dumps(conn.execute("SELECT dataset_id,inventory_sha256 FROM datasets "
                                                 "ORDER BY dataset_id").fetchall()).encode()).hexdigest()
    conn.execute("CREATE TABLE dataset_info AS SELECT ? AS inventory_sha256,sum(episode_count)::BIGINT episode_count,"
                 "sum(frame_count)::BIGINT frame_count FROM datasets",[fingerprint])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--release",type=Path,required=True)
    p.add_argument("--staging",type=Path,required=True)
    p.add_argument("--adapter", action="append", default=[], metavar="MODULE:FACTORY",
                   help="Additional adapter factory accepting the staging path")
    add_rlds_argument(p)
    args=p.parse_args()
    release=args.release.resolve()
    staging=args.staging.resolve()
    active=(ROOT/'data/current').resolve()
    if any(staging==path or staging.is_relative_to(path) or path.is_relative_to(staging) for path in (active,release)):
        raise ValueError("Staging and the active/source release must be disjoint")
    if not (staging/'_sources/fmb/selection.json').is_file():
        raise ValueError("Fetch real FMB data before building")
    fmb=FmbAdapter(staging/'_sources/fmb')
    libero=LiberoAdapter(release,args.source_root)
    adapters = [libero, fmb]
    for plugin in args.adapter:
        module, sep, factory = plugin.partition(":")
        if not sep:
            p.error("--adapter expects MODULE:FACTORY")
        adapters.append(getattr(import_module(module),factory)(staging))
    with tempfile.TemporaryDirectory(dir=staging) as scratch:
        db=Path(scratch)/"safetraj.duckdb"
        with duckdb.connect(str(db),config={"threads":1}) as conn:
            write_catalog(conn,staging,adapters)
            counts=conn.sql("select dataset_id,episode_count,frame_count from datasets order by dataset_id").fetchall()
            conn.execute("CHECKPOINT")
        report={"schema_version":"safetraj-multidataset/1","datasets":counts,"robot":libero.robot,"robot_dataset_id":libero.metadata.dataset_id,
                "database_sha256":sha256_file(db),"libero_added_media":libero.added_media,
                "fmb_source":"_sources/fmb/selection.json"}
        path=Path(scratch)/"build_report.json"
        path.write_text(json.dumps(report,indent=2,ensure_ascii=False))
        os.replace(db,staging/db.name)
        os.replace(path,staging/path.name)
        print("Staged datasets:",counts,flush=True)


if __name__=="__main__":
    main()
