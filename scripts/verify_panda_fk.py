"""Independent vectorized forward kinematics on raw and stored-precision RLDS joint angles."""
import argparse
import csv
import json
from pathlib import Path
import sys

import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from safetraj.rlds import read_episodes
from safetraj.scenes import task_id


def rotation(quaternion):
    x,y,z,w=quaternion
    return np.array([[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],
                     [2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],
                     [2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]])


def forward(tree,scope,angles):
    base=np.asarray(tree["tasks"][scope]["world_from_base"]).reshape(4,4)
    r=np.broadcast_to(base[:3,:3],(len(angles),3,3))
    p=np.broadcast_to(base[:3,3],(len(angles),3))
    bodies={b["name"]:b for b in tree["bodies"]}
    chain=[];name=tree["ee_site"]["body"]
    while name is not None:
        chain.append(bodies[name]);name=bodies[name]["parent"]
    for body in reversed(chain):
        p=p+r@np.array(body["pos"]);r=r@rotation(body["quat"])
        joint=body.get("joint")
        if not joint:continue
        j=tree["arm_joints"].index(joint["name"])
        a=np.asarray(joint["axis"]);theta=angles[:,j]-joint["reference"]
        x,y,z=a;skew=np.array([[0,-z,y],[z,0,-x],[-y,x,0]])
        s=np.sin(theta)[:,None,None];c=np.cos(theta)[:,None,None]
        local=np.eye(3)*c+(1-c)*np.outer(a,a)+s*skew
        anchor=np.asarray(joint["anchor"])
        p+=np.einsum("nij,nj->ni",r,anchor-local@anchor)
        r=r@local
    return p+r@np.asarray(tree["ee_site"]["pos"])


def check(args):
    tree=json.loads(args.tree.read_text(encoding="utf-8"))
    sim_max=0.
    for scope,ref in tree["tasks"].items():
        position=forward(tree,scope,np.asarray([ref["reference_q"]]))[0]
        sim_max=max(sim_max,float(np.linalg.norm(position-ref["reference_ee"])*1000))
    if sim_max>1e-5:raise ValueError(f"Tree differs from MuJoCo itself: {sim_max} mm")
    by_task={};worst={};samples=[];total=0;episodes=0;overflow=0
    with args.rows.open("w",encoding="utf-8",newline="") as stream:
        out=csv.writer(stream);out.writerow(["episode_id","step",*[f"q{i}" for i in range(1,8)]])
        for suite in ("spatial","object","goal","10"):
            for eid,episode in read_episodes(args.rlds_dir,suite,None):
                scope=suite+"/"+task_id(episode.task_prompt())
                xyz=np.asarray(episode.states(),dtype=float)[:,:3];q=np.asarray(episode.joints(),dtype=float)
                assert q.shape==(len(xyz),7) and np.isfinite(q).all() and np.isfinite(xyz).all()
                units=np.rint(q*10000).astype(np.int32)
                overflow+=int(((units < -32768)|(units>32767)).sum())
                pred=forward(tree,scope,q)
                exact=np.linalg.norm(pred-xyz,axis=1)*1000
                compact=np.linalg.norm(forward(tree,scope,units/10000)-xyz,axis=1)*1000
                i=int(compact.argmax())
                if not worst or compact[i]>worst["error_mm"]:
                    worst=dict(episode_id=eid,step=i,error_mm=float(compact[i]),xyz=xyz[i].tolist(),fk_raw_xyz=pred[i].tolist(),angles=q[i].tolist())
                entry=by_task.setdefault(scope,dict(episodes=0,frames=0,raw_max_mm=0.,quantized_max_mm=0.))
                entry["episodes"]+=1;entry["frames"]+=len(q)
                entry["raw_max_mm"]=max(entry["raw_max_mm"],float(exact.max()))
                entry["quantized_max_mm"]=max(entry["quantized_max_mm"],float(compact.max()))
                samples.append(compact)
                out.writerows((eid,i,*row) for i,row in enumerate(units.tolist()))
                total+=len(q);episodes+=1
            print("Joint observations:",suite,episodes,total,flush=True)
    all_errors=np.concatenate(samples)
    result=dict(mujoco_reference_max_mm=sim_max,episodes=episodes,frames=total,tasks=len(by_task),quantization_rad=.0001,
                raw_max_mm=max(v["raw_max_mm"] for v in by_task.values()),
                quantized_max_mm=float(all_errors.max()),quantized_p95_mm=float(np.quantile(all_errors,.95)),
                over_1mm=int((all_errors>=1).sum()),overflow_values=overflow,worst=worst,per_task=by_task)
    args.report.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    print("FK", {k:v for k,v in result.items() if k not in ("per_task","worst")},flush=True)
    if (episodes,total,len(by_task))!=(1693,273465,40) or result["raw_max_mm"]>=1 or result["quantized_max_mm"]>=1:
        raise ValueError(f"Same-step FK gate failed. Worst recorded example: {worst}")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for key in ("tree","rlds-dir","rows","report"):p.add_argument("--"+key,type=Path,required=True)
    check(p.parse_args())
