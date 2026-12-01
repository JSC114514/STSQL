"""Build comparably clustered, standalone CPU benchmark catalogues from a read-only release."""
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import random
import time

import duckdb

SEED = 20261130
SIZES = (300,1693,10000)
SOURCE_VERSION = 1


def file_sha(path):
    with path.open("rb") as stream:
        digest=hashlib.sha256()
        for block in iter(lambda:stream.read(1024*1024),b""):
            digest.update(block)
        return digest.hexdigest()


def connect(path, threads=1):
    return duckdb.connect(str(path),read_only=True,config={"threads":str(threads)})


def derivations(rows):
    """Largest remainders across tasks, shuffled without replacement within each parent cycle."""
    groups=defaultdict(list)
    for row in rows:
        groups[row[:2]].append(row)
    count=8307
    quotas={key:len(group)*count//len(rows) for key,group in groups.items()}
    ranking=sorted(groups,key=lambda key:(-(len(groups[key])*count % len(rows)),key))
    for key in ranking[:count-sum(quotas.values())]:
        quotas[key]+=1
    rng=random.Random(SEED)
    output=[]
    for key,parents in sorted(groups.items()):
        low=[min(row[3+2*a] for row in parents) for a in range(3)]
        high=[max(row[4+2*a] for row in parents) for a in range(3)]
        pool=[]
        for _ in range(quotas[key]):
            if not pool:
                pool=parents.copy()
                rng.shuffle(pool)
            row=pool.pop()
            delta=[rng.uniform(max(-.15,low[a]-row[3+2*a]),min(.15,high[a]-row[4+2*a])) for a in range(3)]
            output.append((f"derived/{len(output)+1:05d}",row[2],True,*delta))
    return output


def build_catalog(source, directory, size, fingerprint):
    directory.mkdir(parents=True,exist_ok=True)
    final=directory/f"episodes-{size}.duckdb"
    metadata=directory/f"episodes-{size}.json"
    if final.is_file() and metadata.is_file():
        record=json.loads(metadata.read_text(encoding="utf-8"))
        if (record["inventory_sha256"]==fingerprint and record["builder_sha256"]==file_sha(Path(__file__))
                and record["sha256"]==file_sha(final)):
            return record
    staging=directory/f".build-{size}-{os.getpid()}.duckdb"
    start=time.perf_counter()
    with duckdb.connect(str(staging),config={"threads":"1"}) as db:
        source_sql=str(source.resolve()).replace("'","''")
        db.execute(f"ATTACH '{source_sql}' AS prod (READ_ONLY)")
        selected="WHERE has_video" if size==300 else ""
        db.execute("""CREATE TEMP TABLE mapping(episode_id VARCHAR,parent_episode_id VARCHAR,
                   derived BOOLEAN,dx DOUBLE,dy DOUBLE,dz DOUBLE)""")
        db.execute(f"INSERT INTO mapping SELECT episode_id,episode_id,false,0,0,0 FROM prod.episodes {selected}")
        if size==10000:
            parents=db.execute("""SELECT suite,task_id,episode_id,min_x,max_x,min_y,max_y,min_z,max_z
                                   FROM prod.traj_index ORDER BY suite,task_id,episode_id""").fetchall()
            db.executemany("INSERT INTO mapping VALUES (?,?,?,?,?,?)",derivations(parents))
        db.execute("""CREATE TABLE episodes AS SELECT e.suite,e.task_id,m.*,e.num_frames
                   FROM mapping m JOIN prod.episodes e ON e.episode_id=m.parent_episode_id
                   ORDER BY e.suite,e.task_id,m.episode_id""")
        cols=",".join(f"f.{prefix}{a}+m.d{a} AS {prefix}{a}" for prefix in ("ee_","prev_") for a in "xyz")
        db.execute(f"""CREATE TABLE frames AS SELECT f.suite,f.task_id,m.episode_id,f.step,{cols},
                    f.step_disp,f.jerk_step,f.finger_l,f.finger_r,f.gripper_width
                    FROM prod.frames f JOIN mapping m ON m.parent_episode_id=f.episode_id ORDER BY f.suite,f.task_id,m.episode_id,f.step""")
        db.execute("CHECKPOINT")
        before=staging.stat().st_size
        at=time.perf_counter()
        db.execute("""CREATE TABLE traj_index AS SELECT suite,task_id,episode_id,min(ee_x) min_x,max(ee_x) max_x,
                     min(ee_y) min_y,max(ee_y) max_y,min(ee_z) min_z,max(ee_z) max_z,
                     max(step_disp) max_step_disp,max(jerk_step) max_jerk_step
                     FROM frames GROUP BY ALL ORDER BY suite,task_id,episode_id""")
        db.execute("CHECKPOINT")
        index_s=time.perf_counter()-at
        after=staging.stat().st_size
        rg,=db.execute("SELECT count(DISTINCT row_group_id) FROM pragma_storage_info('frames')").fetchone()
        episodes,derived,frame_sum=db.execute("SELECT count(*),countif(derived),sum(num_frames) FROM episodes").fetchone()
        frames,count_null=db.execute("SELECT count(*),countif(step_disp IS NULL) FROM frames").fetchone()
        assert episodes==size and frames==frame_sum and count_null==size and derived==max(0,size-1693)
        assert size not in (300,1693) or frames=={300:50464,1693:273465}[size]
        if size==10000:
            outside=db.execute("""SELECT count(*) FROM traj_index t JOIN (
              SELECT suite,task_id,min(min_x) x0,max(max_x) x1,min(min_y) y0,max(max_y) y1,min(min_z) z0,max(max_z) z1
              FROM prod.traj_index GROUP BY ALL) a USING(suite,task_id)
              WHERE t.min_x<x0-1e-12 OR t.max_x>x1+1e-12 OR t.min_y<y0-1e-12 OR t.max_y>y1+1e-12
                 OR t.min_z<z0-1e-12 OR t.max_z>z1+1e-12""").fetchone()[0]
            assert outside==0
    staging.replace(final)
    record=dict(episodes=size,frames=frames,real=size-derived,derived=derived,frame_row_groups=rg,
                base_bytes=before,total_bytes=after,index_seconds=index_s,index_bytes=after-before,
                index_pct_total=100*(after-before)/after,build_seconds=time.perf_counter()-start,
                path=final.name,sha256=file_sha(final),inventory_sha256=fingerprint,
                builder_sha256=file_sha(Path(__file__)),seed=SEED)
    metadata.write_text(json.dumps(record,indent=2)+"\n", encoding="utf-8")
    return record
