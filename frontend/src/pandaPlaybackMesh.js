import * as THREE from 'three';

// 仅软件渲染的运动画面使用这些网格。每个刚体合成一次绘制，夹指保留原始顶点。
// 原模型、关节枢轴、末端坐标与用于规则判定的帧数据始终保留。
export function buildPlaybackMeshes(root, bodyNames) {
  const owners = new Set(bodyNames);
  const batches = new Map();
  const position = new THREE.Vector3(), normal = new THREE.Vector3();
  const local = new THREE.Matrix4(), normalMatrix = new THREE.Matrix3();
  const source = [];
  root.traverse(node => { if (node.isMesh) source.push(node); });
  if (source.some(node => node.isSkinnedMesh || Array.isArray(node.material) || node.material.map ||
                           !node.geometry.index || !node.geometry.attributes.normal)) return null;
  root.updateMatrixWorld(true);
  for (const mesh of source) {
    let body = mesh;
    while (body && !owners.has(body.name)) body = body.parent;
    if (!body) return null;
    if (!batches.has(body.name)) batches.set(body.name, {xyz:[], normals:[], colors:[], indices:[]});
    const batch = batches.get(body.name);
    local.copy(body.matrixWorld).invert().multiply(mesh.matrixWorld);
    normalMatrix.getNormalMatrix(local);
    const {position:vertices, normal:normals} = mesh.geometry.attributes;
    const remap = new Uint32Array(vertices.count);
    const cells = new Map();
    const exact = body.name.includes('finger');
    const color = mesh.material.color;
    for (let i=0; i<vertices.count; ++i) {
      position.fromBufferAttribute(vertices,i).applyMatrix4(local);
      normal.fromBufferAttribute(normals,i).applyNormalMatrix(normalMatrix);
      const key = exact ? i : [position.x,position.y,position.z].map(v=>Math.round(v/.009)).join(',');
      let index = cells.get(key);
      if (index === undefined) {
        index=batch.xyz.length/3;
        cells.set(key,index);
        batch.xyz.push(position.x,position.y,position.z);
        batch.colors.push(color.r,color.g,color.b);
        batch.normals.push(0,0,0);
      }
      remap[i]=index;
      batch.normals[3*index]+=normal.x;
      batch.normals[3*index+1]+=normal.y;
      batch.normals[3*index+2]+=normal.z;
    }
    const indices=mesh.geometry.index;
    for (let i=0; i<indices.count; i+=3) {
      const a=remap[indices.getX(i)], b=remap[indices.getX(i+1)], c=remap[indices.getX(i+2)];
      if (a!==b && b!==c && a!==c) batch.indices.push(a,b,c);
    }
  }
  const geometries=new Map();
  for (const [name,batch] of batches) {
    if (!batch.indices.length) continue;
    const geometry=new THREE.BufferGeometry();
    geometry.setAttribute('position',new THREE.Float32BufferAttribute(batch.xyz,3));
    geometry.setAttribute('color',new THREE.Float32BufferAttribute(batch.colors,3));
    geometry.setAttribute('normal',new THREE.Float32BufferAttribute(batch.normals,3));
    geometry.normalizeNormals();
    geometry.setIndex(batch.indices);
    geometries.set(name,geometry);
  }
  return geometries;
}

// 视口实例只切换同一关节树下的可见网格，共享已解码的模型和显示材质。
const material=new THREE.MeshLambertMaterial({vertexColors:true});
export function attachPlaybackMeshes(clone,geometries) {
  if (!geometries) return null;
  const original=[], playback=[];
  clone.traverse(n=>{if(n.isMesh) original.push(n);});
  for(const [name,geometry] of geometries) {
    const mesh=new THREE.Mesh(geometry,material);
    mesh.visible=false;
    clone.getObjectByName(name).add(mesh);
    playback.push(mesh);
  }
  return fast=>{
    original.forEach(mesh=>{mesh.visible=!fast;});
    playback.forEach(mesh=>{mesh.visible=fast;});
  };
}
