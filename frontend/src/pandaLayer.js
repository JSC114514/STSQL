import * as THREE from 'three';
import {buildPlaybackMeshes, attachPlaybackMeshes} from './pandaPlaybackMesh';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';
import {MeshoptDecoder} from 'three/addons/libs/meshopt_decoder.module.js';

let cached;
function assets(info) {
  const key=info.model_url+' '+info.kinematics_url;
  if (cached?.key===key) return cached.promise;
  const loader=new GLTFLoader().setMeshoptDecoder(MeshoptDecoder);
  async function get(url,method) {
    const response=await fetch(url);
    if (!response.ok) throw new Error('Robot asset HTTP '+response.status);
    return response[method]();
  }
  const promise=Promise.all([get(info.kinematics_url,'json'),get(info.model_url,'arrayBuffer').then(b=>loader.parseAsync(b,''))]);
  cached={key,promise};
  promise.catch(()=>{if(cached?.promise===promise)cached=null;});
  return promise;
}

const softwareMeshes = new WeakMap();
export function createPandaLayer(scene,canvas,invalidate,software) {
  const base=new THREE.Group(), zUp=new THREE.Group();
  base.matrixAutoUpdate=false;
  zUp.rotation.x=Math.PI/2;
  base.add(zUp);scene.add(base);
  const light=new THREE.HemisphereLight(0xf5f7ff,0xbeb6ab,1.5);
  light.position.set(0,0,1);
  const sun=new THREE.DirectionalLight(0xfff6e9,1.8);sun.position.set(-1,-1.5,2.5);
  scene.add(light,sun);
  let active=true,version=0,layoutKey='',bindings=[],frame=null,root=null,tip=null;
  let fast=false, displayMode=null;
  const delta=new THREE.Quaternion(),v=new THREE.Vector3(),tipPosition=new THREE.Vector3();
  function pose() {
    base.visible=Boolean(active && root && frame?.joint_angles?.length===7);
    canvas.dataset.robotVisible=String(base.visible);
    if (!base.visible) {invalidate();return;}
    for (const b of bindings) {
      const q=b.index<7 ? frame.joint_angles[b.index] : b.index===7 ? frame.finger_l : frame.finger_r;
      if (!Number.isFinite(q)) continue;
      const distance=q-b.reference;
      b.node.position.copy(b.pos);
      if (b.kind==='hinge') {
        delta.setFromAxisAngle(b.axis,distance);
        b.node.quaternion.copy(b.quat).multiply(delta);
        v.copy(b.anchor).applyQuaternion(delta).negate().add(b.anchor).applyQuaternion(b.quat);
      } else v.copy(b.axis).multiplyScalar(distance).applyQuaternion(b.quat);
      b.node.position.add(v);
    }
    tip.getWorldPosition(tipPosition);
    canvas.dataset.robotTip=tipPosition.toArray().join(',');
    canvas.dataset.robotJoints=frame.joint_angles.join(',');
    canvas.dataset.robotFingers=[frame.finger_l,frame.finger_r].join(',');
    canvas.dataset.robotStep=String(frame.step);
    invalidate();
  }
  function setLayout(layout) {
    const info=layout?.robot,key=info?[info.model_url,layout.dataset_id,layout.suite,layout.task_id].join('/'):'';
    if (key===layoutKey) return;
    layoutKey=key;
    const ticket=++version;
    zUp.clear();root=null;tip=null;bindings=[];displayMode=null;base.visible=false;
    canvas.dataset.robotState=info?'loading':'unavailable';pose();
    if (!info) return;
    assets(info).then(([tree,gltf])=>{
      if (ticket!==version) return;
      const task=tree.tasks[layout.suite+'/'+layout.task_id];
      base.matrix.fromArray(info.world_from_base??task.world_from_base).transpose();base.matrixWorldNeedsUpdate=true;
      const clone=gltf.scene.clone(true);
      if (software) {
        if (!softwareMeshes.has(gltf.scene)) {
          softwareMeshes.set(gltf.scene,buildPlaybackMeshes(gltf.scene,tree.bodies.map(b=>b.name)));
        }
        displayMode=attachPlaybackMeshes(clone,softwareMeshes.get(gltf.scene));
        displayMode?.(fast);
      }
      const jointOrder=[...tree.arm_joints,...tree.finger_joints];
      bindings=tree.bodies.filter(b=>b.joint).map(b=>{
        const node=clone.getObjectByName(b.name);
        if (!node) throw new Error('Missing articulated body '+b.name);
        const quat=new THREE.Quaternion(...b.quat);node.matrixAutoUpdate=true;node.quaternion.copy(quat);
        return {node,quat,pos:new THREE.Vector3(...b.pos),axis:new THREE.Vector3(...b.joint.axis),
          anchor:new THREE.Vector3(...b.joint.anchor),reference:b.joint.reference,kind:b.joint.kind,index:jointOrder.indexOf(b.joint.name)};
      });
      // FMB 没有记录以米为单位的双指位置，隐藏指爪网格。
      if(info.metric_fingers===false)for(const b of bindings)if(b.index>=7)b.node.visible=false;
      tip=new THREE.Object3D();tip.position.fromArray(tree.ee_site.pos);
      clone.getObjectByName(tree.ee_site.body).add(tip);
      zUp.add(clone);root=clone;canvas.dataset.robotState='ready';pose();
    }).catch(()=>{if (ticket===version) {canvas.dataset.robotState='error';root=null;pose();}});
  }
  return {setLayout,setPlaying(value){fast=value;displayMode?.(value);},setFrame(value){frame=value;pose();},setEnabled(enabled){active=enabled;pose();},
    dispose(){version++;zUp.clear();base.removeFromParent();light.removeFromParent();sun.removeFromParent();}};
}
