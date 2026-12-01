"""Task-scoped audits on observed episodes, HTTP timings and release-based fidelity checks."""
from copy import deepcopy
from datetime import datetime
from pathlib import Path
import random
import time

from check_stage1_assets import check_pixel_samples, check_range, ffmpeg_path
from safetraj.query_model import BOUND_KEYS
from safetraj.rule_engine import golden_presets, run_query
from stage3_catalog import SEED
from stage3_workload import STRATEGIES, quant


def rule_for(preset, k):
    return dict(suite=preset["suite"],task_id=preset["task_id"],zones=deepcopy(preset["zones"][:k]))


def rates(rule,result):
    f=result["funnel"]
    return dict(suite=rule["suite"],task_id=rule["task_id"],**{k:f[k] for k in
                ("E","S_fast","C","S","H","U","hit_frames","total_frames","exported_video_frames",
                 "exported_video_hit_frames","exported_video_review_reduction_ratio")},
                FP=f["fp_eliminated_count"],retention=f["S"]/f["E"],reduction=f["review_frame_reduction_ratio"])


def audit(conn):
    golden,sweep,used=[],[],[]
    for p in golden_presets(conn):
        supplied=len(p["zones"])
        if supplied==2:
            # Freeze the third box at the midpoint of the first still-compliant recording.
            # This targeted stress case is explicitly labelled, never treated as a deployed preset.
            prev=run_query(conn,rule_for(p,2))
            eid=prev["partitions"]["compliant"][0]["episode_id"]
            pos=conn.execute("""SELECT step,ee_x,ee_y,ee_z FROM frames WHERE episode_id=?
              ORDER BY step LIMIT 1 OFFSET ?""",[eid,prev["partitions"]["compliant"][0]["num_frames"]//2]).fetchone()
            b=[n+d for n in pos[1:] for d in (-.04,.04)]
            p["zones"].append(dict(zone_id="audit-3",name="Supplemental keep-out",type="keep_out",enabled=True,
                                   bounds=dict(zip(BOUND_KEYS,b))))
            p["extra_source"]={"episode_id":eid,"step":pos[0],"edge_m":.08}
        used.append(p)
        for k in (1,2,3):
            r=rule_for(p,k)
            golden.append(dict(k=k,supplemental=k>supplied,**rates(r,run_query(conn,r))))
        pct=conn.execute("SELECT quantile_cont(step_disp,[.5,.75,.90,.95,.99]) FROM frames WHERE suite=? AND task_id=?",
                         [p["suite"],p["task_id"]]).fetchone()[0]
        for factor in (.75,1.,1.25):
            for label,thresh in zip(("P50","P75","P90","P95","P99","None"),[*pct,None]):
                r=rule_for(p,1)
                b=r["zones"][0]["bounds"]
                for lo,hi in zip(BOUND_KEYS[::2],BOUND_KEYS[1::2]):
                    mid=(b[lo]+b[hi])/2
                    half=(b[hi]-b[lo])*factor/2
                    b[lo],b[hi]=mid-half,mid+half
                r["global_constraints"]={"max_disp":thresh} if thresh is not None else {}
                sweep.append(dict(factor=factor,quantile=label,max_disp=thresh,**rates(r,run_query(conn,r))))
    return golden,sweep,used


def http_measure(client,preset,reference_client=None):
    configs=[]
    for strategy in STRATEGIES:
        for k,mode in [(k,m) for k in (1,2,3) for m in ("point","segment")]+[(1,"unknown")]:
            r=rule_for(preset,k)
            r.update(strategy=strategy,geometry_mode="point" if mode=="unknown" else mode)
            if mode=="unknown": r["global_constraints"]={"require_contact_force":True}
            configs.append((f"{k}-{mode}-{strategy}",r))
    raw=[]; paired=[]; rng=random.Random(SEED); order_rng=random.Random(SEED+1); summary=[]
    for rep in range(-5,30):
        batch=configs.copy()
        rng.shuffle(batch)
        for key,r in batch:
            clients=[("fixed",client)]
            if reference_client is not None and r["strategy"]=="summary_pruned":
                clients.append(("old",reference_client))
                order_rng.shuffle(clients)
            observations={}
            for label,endpoint in clients:
                start=time.perf_counter_ns()
                response=endpoint.post("/api/query",json=r)
                end=time.perf_counter_ns()
                response.raise_for_status()
                result=response.json()
                if "unknown" in key: assert result["funnel"]["U"]==36 and result["funnel"]["S"]==0
                row=dict(id=key,rep=rep+1,http_ms=(end-start)/1e6,sql_ms=result["sql_ms"],
                         strategy_sql_ms=result["query_meta"]["strategy_sql_ms"],bytes=len(response.content))
                observations[label]=(result,row)
            if "old" in observations:
                previous,old_row=observations["old"]
                current,new_row=observations["fixed"]
                for field in ("partitions","funnel","rule_version_hash","safety_sql"):
                    assert previous[field]==current[field],(key,field)
                if rep>=0:
                    paired.append(dict(id=key,rep=rep+1,first=clients[0][0],old_http_ms=old_row["http_ms"],
                              fixed_http_ms=new_row["http_ms"],old_sql_ms=old_row["sql_ms"],fixed_sql_ms=new_row["sql_ms"]))
            if rep>=0:
                raw.append(observations["fixed"][1])
    for key,_ in configs:
        group=[r for r in raw if r["id"]==key]
        summary.append(dict(id=key,**{f"{m}_{q}":quant([r[m] for r in group],prob)
                            for m in ("http_ms","sql_ms","strategy_sql_ms") for q,prob in (("p50",.5),("p95",.95))}))
    return summary,raw,paired


def fidelity(client,conn,release,dbuild,reference,rlds,build_start):
    # The Stage 1 geometric reference is content-bound; verify_release rechecks every GLB and layout.
    old=reference["assets"]
    assert old["inventory_sha256"]==dbuild["inventory_sha256"]
    points=sum(r["reference_points"] for r in dbuild["scenes"])
    error=max(r["max_alignment_error_mm"] for r in dbuild["scenes"])
    assert points==old["alignment_reference_points"] and error==old["max_alignment_error_mm"]
    for item in dbuild["media"]:
        check_range(client,"/"+item["path"],(release/item["path"]).read_bytes(),"video/mp4")
    pixels=check_pixel_samples(conn,release,rlds,ffmpeg_path())
    assert pixels==old["source_seek_samples"]
    vals=[n for row in pixels for n in row["mean_rgb_error"]]
    raw_bytes=sum(row["bytes"] for row in dbuild["source_files"] if ".tfrecord-" in row["path"])
    sizes=[reference["api"][k] for k in ("manifest_bytes","five_zone_segment_manifest_bytes")]
    total=dbuild["bytes"]["total"]
    elapsed=(datetime.fromisoformat(dbuild["built_at"])-datetime.fromisoformat(build_start)).total_seconds()
    assert elapsed>0
    return dict(glbs=len(dbuild["scenes"]),points=points,max_mm=error,range_mp4=len(dbuild["media"]),
                sample_rgb=pixels,rgb_mae_mean=sum(vals)/len(vals),rgb_mae_max=max(vals),
                original_tfrecord_bytes=raw_bytes,release_bytes=total,manifest_bytes=sizes,
                release_to_manifest_ratios=[total/n for n in sizes],source_to_manifest_ratios=[raw_bytes/n for n in sizes],
                build_start=build_start,report_written=dbuild["built_at"],build_to_report_wall_s=elapsed,
                manifest_measurement="Stage 1 actual reference exports, bound to this release")
