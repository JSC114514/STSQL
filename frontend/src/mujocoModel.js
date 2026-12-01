import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js';

function disposeModel(root) {
  const geometries=new Set(), materials=new Set(), textures=new Set(), images=new Set();
  root.traverse(obj=>{
    if (obj.geometry) geometries.add(obj.geometry);
    if (obj.material) for (const m of [].concat(obj.material)) materials.add(m);
  });
  for (const mat of materials) {
    for (const value of Object.values(mat)) if (value?.isTexture) textures.add(value);
    mat.dispose();
  }
  for (const texture of textures) {
    if (texture.source?.data) images.add(texture.source.data);
    texture.dispose();
  }
  for (const image of images) image.close?.();
  for (const geometry of geometries) geometry.dispose();
  root.removeFromParent();
}

export function createModelLayer(renderer, camera, invalidate, onStatus) {
  const canvas=renderer.domElement;
  const loader=new GLTFLoader().setMeshoptDecoder(MeshoptDecoder);
  const scene=new THREE.Scene();
  scene.background=new THREE.Color(0xc7c7ba);
  const hemi=new THREE.HemisphereLight(0xf0f5ff,0xc1b29e,1.35);
  hemi.position.set(0,0,1);
  const sun=new THREE.DirectionalLight(0xfff2df,1.65);
  sun.position.set(-1.2,-1.0,2.5);
  scene.add(new THREE.AmbientLight(0xffffff,.48),hemi,sun);
  const frame=new THREE.Group();
  // 标准 glTF +Y 向上。在共同的工作台世界内恢复为 +Z 向上，单位仍为米。
  frame.rotation.x=Math.PI/2;
  scene.add(frame);
  const target=new THREE.WebGLRenderTarget(1,1,{depthBuffer:true,stencilBuffer:false});
  target.depthTexture=new THREE.DepthTexture(1,1,THREE.UnsignedIntType);
  target.texture.colorSpace=THREE.SRGBColorSpace;
  target.texture.generateMipmaps=false;
  let model=null, url=null, id=null, controller=null, enabled=true;
  let dirty=true, disposed=false, failed=false, announce=false;

  function status() {
    const value=!url ? 'missing' : !enabled ? 'boxes' : failed ? 'error' : model ? 'real' : 'loading';
    if (canvas.dataset.modelState!==value || canvas.dataset.modelTask!==(id || '')) {
      canvas.dataset.modelState=value;
      canvas.dataset.modelTask=id || '';
      onStatus(value);
    }
    invalidate();
  }
  async function load() {
    if (!url || !enabled || model || controller || failed) return;
    const request=new AbortController();
    controller=request;
    status();
    try {
      const response=await fetch(url,{signal:request.signal});
      if (!response.ok) throw new Error('Model HTTP '+response.status);
      const gltf=await loader.parseAsync(await response.arrayBuffer(),'');
      // 切任务或收起视口时，已在解码的旧资产也要回收。
      if (disposed || controller!==request) {disposeModel(gltf.scene);return;}
      model=gltf.scene;
      frame.add(model);
      dirty=true;
      announce=true;
    } catch (error) {
      if (controller===request && !request.signal.aborted) failed=true;
    } finally {
      if (!disposed && controller===request) {controller=null;status();}
    }
  }
  function setModel(layout) {
    const nextUrl=layout?.glb_url || null, nextId=layout?.task_id || null;
    if (url===nextUrl && id===nextId) return;
    controller?.abort();controller=null;
    if (model) disposeModel(model);
    model=null;failed=false;announce=false;dirty=true;url=nextUrl;id=nextId;
    status();load();
  }
  function setEnabled(value) {
    if (enabled===value && !(value && failed)) return;
    enabled=value;
    if (!value && controller) {controller.abort();controller=null;}
    if (value) {failed=false;load();}
    status();
  }
  function background() {
    if (!model || !enabled) return null;
    if (dirty) {
      // 保留原分辨率背景，播放/暂停切换前景的采样率时继续复用。
      const size=renderer.getSize(new THREE.Vector2());
      target.setSize(Math.max(1,Math.round(size.x)),Math.max(1,Math.round(size.y)));
      // 场景静止时复用已照明的图片，只重画轨迹和手柄。转动相机会重画原始网格。
      renderer.setRenderTarget(target);
      try { renderer.render(scene,camera); } finally { renderer.setRenderTarget(null); }
      dirty=false;
      if (announce) {
        announce=false;
        canvas.dispatchEvent(new CustomEvent('safetraj:modelready',{
          bubbles:true,detail:{taskId:id,root:frame,url}
        }));
      }
    }
    return target.texture;
  }
  return {setModel,setEnabled,background,depthTexture:target.depthTexture,cameraChanged:()=>{dirty=true;},
    dispose() {
      disposed=true;controller?.abort();controller=null;
      if (model) disposeModel(model);
      model=null;target.dispose();scene.clear();
    }};
}
