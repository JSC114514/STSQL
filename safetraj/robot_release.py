"""Stage a new, immutable release without writing to the existing catalogue or media."""
import argparse
import json
import os
from pathlib import Path
import shutil
import tempfile

import duckdb

from .build_production import BYTE_LIMIT,file_sha256,fingerprint,read_json,payload_bytes,verify_release

SCHEMA="safetraj-stage3.5.v1"
JOINTS=tuple(f"q{i}" for i in range(1,8))


def copy_asset(src,dest):
    dest.parent.mkdir(parents=True,exist_ok=True)
    try:os.link(src,dest)
    except OSError:shutil.copy2(src,dest)


def extend_database(path,rows,inventory):
    fields={k:"INTEGER" for k in ("step",*JOINTS)};fields={"episode_id":"VARCHAR",**fields}
    with duckdb.connect(str(path),config={"threads":"1"}) as db:
        db.execute("BEGIN")
        db.execute("CREATE TEMP TABLE angles AS SELECT * FROM read_csv(?,header=true,auto_detect=false,columns="+str(fields)+")",[str(rows)])
        # Seven 16-bit words. If an angle exceeds the signed range, store the full rounded
        # integer in a sparse companion table; no clamping of the recorded trajectory.
        wide=" OR ".join(f"{k} NOT BETWEEN -32768 AND 32767" for k in JOINTS)
        db.execute("CREATE TABLE frame_joint_overflow AS SELECT e.eid,a.step,"+",".join(JOINTS)+
                   " FROM angles a JOIN episodes e USING(episode_id) WHERE "+wide+" ORDER BY e.eid,a.step")
        compact=", ".join(f"(((CAST(a.{k} AS BIGINT)+32768)%65536+65536)%65536-32768)::SMALLINT AS {k}" for k in JOINTS)
        db.execute("CREATE TABLE frame_joints AS SELECT e.eid,a.step,"+compact+
                   " FROM angles a JOIN episodes e USING(episode_id) ORDER BY e.episode_id,a.step")
        noise=" OR ".join(f"a.{k} IS DISTINCT FROM coalesce(o.{k},j.{k})" for k in JOINTS)
        bad=db.execute("SELECT count(*) FROM angles a JOIN episodes e USING(episode_id) LEFT JOIN frame_joints j ON j.eid=e.eid AND j.step=a.step "
                       "LEFT JOIN frame_joint_overflow o ON o.eid=e.eid AND o.step=a.step WHERE j.eid IS NULL OR "+noise).fetchone()[0]
        counts=db.execute("""SELECT count(*),count(DISTINCT (eid,step)),(SELECT count(*) FROM angles)
                             FROM frame_joints""").fetchone()
        missing=db.execute("""SELECT count(*) FROM frames f JOIN episodes e USING(episode_id)
                              ANTI JOIN frame_joints j ON j.eid=e.eid AND j.step=f.step""").fetchone()[0]
        if bad or missing or counts!=(273465,273465,273465):raise ValueError(("incomplete joint data",bad,missing,counts))
        db.execute("UPDATE dataset_info SET inventory_sha256=?",[inventory])
        db.execute("INSERT INTO dataset_capabilities VALUES ('joint_angles_7',true)")
        db.execute("COMMIT");db.execute("CHECKPOINT")


def build(source,data,work):
    base=verify_release(source)
    if "robot" in base:raise ValueError("Use the preceding immutable release as the build input")
    fk=read_json(work/"fk.json")
    if (fk["episodes"],fk["frames"],fk["tasks"])!=(1693,273465,40) or max(fk["raw_max_mm"],fk["quantized_max_mm"])>=1:
        raise ValueError("Recorded FK did not pass the sub-millimetre gate")
    robot={}
    for key,name in (("model","panda_arm.glb"),("kinematics","panda_kinematics.json")):
        f=work/"robot"/name
        robot[key]=dict(path="scenes/robot/"+name,bytes=f.stat().st_size,sha256=file_sha256(f))
    if robot["model"]["bytes"]>=1500000:raise ValueError("Panda visual is above the 1.5 MB target; keep this build in staging")
    robot.update(scale=10000,encoding="signed-int16 with sparse exact exceptions",fk={k:v for k,v in fk.items() if k not in ("per_task","worst")})
    joint_sha=file_sha256(work/"joint_rows.csv")
    inv=fingerprint(dict(parent=base["inventory_sha256"],schema=SCHEMA,joints=joint_sha,robot=robot))
    releases=data/"releases";releases.mkdir(exist_ok=True,parents=True)
    dest=releases/("stage35-"+inv[:24])
    if not dest.exists():
        with tempfile.TemporaryDirectory(prefix=".panda-",dir=releases) as name:
            temp=Path(name)/"release";temp.mkdir()
            for entry in base["media"]+base["scenes"]:
                for k in ("path","layout_path"):
                    if k in entry and not (temp/entry[k]).exists():copy_asset(source/entry[k],temp/entry[k])
            # This is the only mutable copy. Old hard-linked source media are opened read-only.
            shutil.copy2(source/"safetraj.duckdb",temp/"safetraj.duckdb")
            extend_database(temp/"safetraj.duckdb",work/"joint_rows.csv",inv)
            for key in ("model","kinematics"):
                path=Path(robot[key]["path"]);(temp/path).parent.mkdir(exist_ok=True,parents=True)
                shutil.copy2(work/"robot"/path.name,temp/path)
            report=dict(base,schema_version=SCHEMA,inventory_sha256=inv,parent_inventory_sha256=base["inventory_sha256"],
                        release_id=dest.name,robot=robot,joint_rows_sha256=joint_sha,
                        database_sha256=file_sha256(temp/"safetraj.duckdb"))
            sz=dict(base["bytes"],database=(temp/"safetraj.duckdb").stat().st_size,robot=sum(robot[k]["bytes"] for k in ("model","kinematics")))
            report["bytes"]=sz
            for _ in range(10):
                sz["total"]=sum(sz[k] for k in ("database","media","glb","layouts","robot","build_report"))
                n=len(payload_bytes(report))
                if n==sz["build_report"]:break
                sz["build_report"]=n
            else:raise ValueError("Unstable byte ledger")
            (temp/"build_report.json").write_bytes(payload_bytes(report))
            if sz["total"]>=BYTE_LIMIT:raise ValueError(f"Release exceeds budget: {sz}")
            verify_release(temp)
            temp.rename(dest)
    verify_release(dest)
    (work/"release_id.txt").write_text(dest.name+"\n",encoding="utf-8")
    print("Staged",dest.name,read_json(dest/"build_report.json")["bytes"],flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    for key in ("source","data","work"):parser.add_argument("--"+key,type=Path,required=True)
    args=parser.parse_args();build(args.source.resolve(),args.data.resolve(),args.work.resolve())
