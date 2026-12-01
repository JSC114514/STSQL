"""Export the compiled LIBERO Panda and all task base transforms without a renderer."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile

import mujoco
import numpy as np
import trimesh
from libero.libero import benchmark
from libero.libero.envs.env_wrapper import ControlEnv

from .visual_model import DEFAULT_PACKER, Z_UP_TO_Y_UP, surface, visible_geoms, visual_mesh


def xyzw(wxyz):
    q=np.roll(np.asarray(wxyz,dtype=float),-1)
    return (q/np.linalg.norm(q)).tolist()


def body_tree(model,root,effector):
    ids={root}
    nodes=[]
    for i in range(root,model.nbody):
        name=model.body(i).name
        if i!=root and (model.body_parentid[i] not in ids or not name.startswith(("robot0_","gripper0_"))):
            continue
        ids.add(i)
        body=dict(name=name,parent=None if i==root else model.body(int(model.body_parentid[i])).name,
                  pos=[0.,0.,0.] if i==root else model.body_pos[i].tolist(),
                  quat=[0.,0.,0.,1.] if i==root else xyzw(model.body_quat[i]))
        if model.body_jntnum[i]:
            j=int(model.body_jntadr[i])
            assert model.body_jntnum[i]==1 and model.jnt_type[j] in (mujoco.mjtJoint.mjJNT_HINGE,mujoco.mjtJoint.mjJNT_SLIDE)
            body["joint"]=dict(name=model.joint(j).name,kind="hinge" if model.jnt_type[j]==mujoco.mjtJoint.mjJNT_HINGE else "slide",
                 axis=model.jnt_axis[j].tolist(),anchor=model.jnt_pos[j].tolist(),limits=model.jnt_range[j].tolist(),
                 reference=float(model.qpos0[model.jnt_qposadr[j]]))
        nodes.append(body)
    site=dict(name=model.site(effector).name,body=model.body(int(model.site_bodyid[effector])).name,
              pos=model.site_pos[effector].tolist(),quat=xyzw(model.site_quat[effector]))
    return nodes,ids,site


def wrap_articulations(packed,bodies,owners):
    # The packed named visuals already contain their mesh quantization transforms. Add the
    # joint frames *after* compression so neither optimization nor mesh merging can move a pivot.
    n=struct.unpack_from("<I",packed,12)[0]
    doc=json.loads(packed[20:20+n])
    blob=packed[20+n:]
    nodes=doc["nodes"]
    origins={}
    def visit(idx,parent):
        node=nodes[idx]
        if "matrix" in node:
            m=np.array(node["matrix"]).reshape(4,4).T
        else:
            q=node.get("rotation",[0,0,0,1])
            m=trimesh.transformations.quaternion_matrix([q[3],*q[:3]])
            m[:3,:3]=m[:3,:3]@np.diag(node.get("scale",[1]*3))
            m[:3,3]=node.get("translation",[0]*3)
        matrix=parent@m
        if node.get("name") in owners:origins[node["name"]]=(idx,matrix)
        for child in node.get("children",[]):visit(child,matrix)
    for idx in doc["scenes"][doc.get("scene",0)]["nodes"]:visit(idx,np.eye(4))
    if set(origins)!=set(owners):raise ValueError("Mesh compression lost Panda visual anchors")
    # Detach from the original flat packing scene before attaching to the anatomical parents.
    visual_ids={idx for idx,_ in origins.values()}
    for node in nodes:
        children=[x for x in node.get("children",[]) if x not in visual_ids]
        if children:node["children"]=children
        else:node.pop("children",None)
    indexes={}
    conversion=len(nodes)
    nodes.append(dict(name="Panda_Z_to_glTF_Y",matrix=Z_UP_TO_Y_UP.T.ravel().tolist(),children=[]))
    for b in bodies:
        idx=len(nodes);indexes[b["name"]]=idx
        nodes.append(dict(name=b["name"],translation=b["pos"],rotation=b["quat"],children=[]))
        parent=conversion if b["parent"] is None else indexes[b["parent"]]
        nodes[parent]["children"].append(idx)
    for name,(idx,matrix) in origins.items():
        for k in ("translation","rotation","scale"):nodes[idx].pop(k,None)
        nodes[idx]["matrix"]=matrix.T.ravel().tolist()
        nodes[indexes[owners[name]]]["children"].append(idx)
    for node in nodes:
        if node.get("children")==[]:del node["children"]
    doc["scenes"][doc.get("scene",0)]["nodes"]=[conversion]
    content=json.dumps(doc,separators=(",",":"),allow_nan=False).encode("utf-8")
    content+=b" "*(-len(content)%4)
    return struct.pack("<4sIII4s",b"glTF",2,20+len(content)+len(blob),len(content),b"JSON")+content+blob


def export_visual(model,data,bodies,ids,output,node):
    world=trimesh.Scene()
    owners={};images={};materials={}
    for geom,rgba in visible_geoms(model,data):
        body=int(model.geom_bodyid[geom])
        if body not in ids:continue
        material,tex=surface(model,geom,rgba,images,materials)
        mesh=visual_mesh(model,geom,material,tex)
        q=model.geom_quat[geom]
        m=trimesh.transformations.quaternion_matrix(q);m[:3,3]=model.geom_pos[geom]
        mesh.apply_transform(m)
        name=f"visual_{geom}";owners[name]=model.body(body).name
        world.add_geometry(mesh,node_name=name,geom_name=name)
    if len(set(owners.values()))<10: raise ValueError(f"Incomplete arm: {set(owners.values())}")
    packer=Path(os.environ.get("GLTFPACK",DEFAULT_PACKER))
    tool=[str(node),str(packer.resolve())] if node else [str(packer)]
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        raw=Path(tmp)/"raw.glb";packed=Path(tmp)/"packed.glb"
        raw.write_bytes(trimesh.exchange.gltf.export_glb(world,include_normals=True))
        for ratio in (.35,.20,.10,.06,.035,.02,.01):
            subprocess.run([*tool,"-i",str(raw),"-o",str(packed),"-cc","-kn","-si",str(ratio),"-sa","-se","0.03","-vp","13","-vn","8"],check=True)
            final=wrap_articulations(packed.read_bytes(),bodies,owners)
            print(f"Panda GLB: ratio={ratio}, bytes={len(final)}",flush=True)
            if len(final)<1500000:break
    (output/"panda_arm.glb").write_bytes(final)
    return dict(bytes=len(final),sha256=hashlib.sha256(final).hexdigest(),simplification=ratio,visual_geoms=len(owners))


def export(release,out,node):
    out.mkdir(parents=True,exist_ok=True)
    catalogs={};tree=None;tasks={}
    layouts=sorted((release/"scenes").glob("*/*.json"))
    for path in layouts:
        layout=json.loads(path.read_text(encoding="utf-8"));suite=layout.get("suite")
        if not suite:continue
        if suite not in catalogs:catalogs[suite]=benchmark.get_benchmark_dict()["libero_"+suite]()
        cat=catalogs[suite];i=layout["source"]["libero_task_index"]
        assert cat.get_task(i).language==layout["task_prompt"]
        env=ControlEnv(bddl_file_name=cat.get_task_bddl_file_path(i),has_renderer=False,
                       has_offscreen_renderer=False,use_camera_obs=False,hard_reset=False)
        try:
            vector=np.asarray(cat.get_task_init_states(i)[0],dtype=float)
            env.set_state(vector);env.sim.forward()
            model,data=env.sim.model._model,env.sim.data._data
            robot=env.env.robots[0]
            root=model.body(robot.robot_model.root_body).id
            effector=int(robot.eef_site_id)
            bodies,ids,site=body_tree(model,root,effector)
            hinges=[b["joint"]["name"] for b in bodies if b.get("joint",{}).get("kind")=="hinge"]
            slides=[b["joint"]["name"] for b in bodies if b.get("joint",{}).get("kind")=="slide"]
            if len(hinges)!=7 or len(slides)!=2 or not slides[0].endswith("1") or not slides[1].endswith("2"):
                raise ValueError(f"Unexpected measured joint order: {hinges}, {slides}")
            if tree is None:
                tree=dict(schema=1,units="m/rad",quaternion_order="xyzw",matrix_order="row-major",
                          root=model.body(root).name,bodies=bodies,arm_joints=hinges,finger_joints=slides,ee_site=site)
                tree["model"]=export_visual(model,data,bodies,ids,out,node)
            elif bodies!=tree["bodies"] or site!=tree["ee_site"]:
                raise ValueError("Different kinematic tree in "+str(path))
            matrix=np.eye(4);matrix[:3,:3]=data.xmat[root].reshape(3,3);matrix[:3,3]=data.xpos[root]
            tasks[suite+"/"+layout["task_id"]]=dict(world_from_base=matrix.ravel().tolist(),
                       reference_state_sha256=layout["source"]["state_sha256"],
                       reference_q=[float(data.qpos[model.jnt_qposadr[model.joint(j).id]]) for j in hinges],
                       reference_ee=data.site_xpos[effector].tolist())
        finally:env.close()
    assert len(tasks)==40
    tree["tasks"]=tasks
    (out/"panda_kinematics.json").write_text(json.dumps(tree,separators=(",",":"),allow_nan=False)+"\n",encoding="utf-8")
    print("Exported one Panda for",len(tasks),"tasks",tree["model"],flush=True)


if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--release",type=Path,required=True);ap.add_argument("--out",type=Path,required=True)
    ap.add_argument("--node",type=Path)
    args=ap.parse_args();export(args.release,args.out,args.node)
