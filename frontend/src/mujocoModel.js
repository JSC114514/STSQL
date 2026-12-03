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

export function createModelLayer(renderer, camera, invalidate, onStatus, preloadGoldens = false) {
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
  // This viewport owns each parsed scene until it closes. Detaching its root preserves buffers and textures.
  const cache=new Map();
  const goldenTasks=['spatial/8959d2a3','object/2d112bee','10/9f1272e8'];
  const preloadAbort=new AbortController();
  let model=null, url=null, id=null, key=null, enabled=true, generation=0;
  let preloadScheduled=false, preloadTimer=0, idleTicket=null, startedAt=0;
  let cacheSource=null;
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
  function sceneEntry(assetKey, assetUrl) {
    let entry=cache.get(assetKey);
    if (entry?.url===assetUrl) return entry;
    if (entry) {
      entry.controller.abort();
      if (entry.root) disposeModel(entry.root);
    }
    entry={url:assetUrl,root:null,controller:new AbortController()};
    cache.set(assetKey,entry);
    entry.promise=(async()=>{
      const response=await fetch(assetUrl,{signal:entry.controller.signal});
      if (!response.ok) throw new Error('Model HTTP '+response.status);
      const {scene:root}=await loader.parseAsync(await response.arrayBuffer(),'');
      if (disposed || cache.get(assetKey)!==entry) {
        disposeModel(root);
        throw new Error('Tabletop was released');
      }
      entry.root=root;
      return root;
    })().catch(error=>{
      if (cache.get(assetKey)===entry) cache.delete(assetKey);
      throw error;
    });
    return entry;
  }

  // The versioned GLB URL contains the canonical suite and full task ID even for eight-character aliases.
  function layoutKey(layout) {
    const parts=new URL(layout.glb_url,location.href).pathname.split('/');
    return parts.slice(-3,-1).join('/');
  }

  function schedulePreload() {
    if (!preloadGoldens || preloadScheduled) return;
    preloadScheduled=true;
    const tasks=[...goldenTasks];
    function next() {
      if (disposed || !tasks.length) return;
      const work=async()=>{
        idleTicket=null;
        const task=tasks.shift();
        try {
          if (![...cache.keys()].some(k=>k.startsWith(task))) {
            const response=await fetch('/api/scene/'+task,{signal:preloadAbort.signal});
            if (response.ok) {
              const layout=await response.json();
              if (!disposed && layout.glb_url) await sceneEntry(layoutKey(layout),layout.glb_url).promise;
            }
          }
        } catch {
          // A speculative miss is retried normally when the task is selected.
        }
        next();
      };
      if ('requestIdleCallback' in window) idleTicket=window.requestIdleCallback(work,{timeout:2000});
      else preloadTimer=window.setTimeout(work,50);
    }
    preloadTimer=window.setTimeout(next,1500);
  }

  function attach(root, ticket) {
    if (disposed || ticket!==generation || !enabled) return;
    model=root;
    frame.add(root);
    canvas.dataset.modelUuid=root.uuid;
    canvas.dataset.modelCache=cacheSource;
    canvas.dataset.modelAttachMs=String(performance.now()-startedAt);
    dirty=true;
    announce=true;
    status();
  }

  function load() {
    if (!url || !enabled || model || failed) return;
    const ticket=++generation;
    startedAt=performance.now();
    const previous=cache.get(key);
    const entry=sceneEntry(key,url);
    cacheSource=entry.root ? 'memory' : previous===entry ? 'inflight' : 'cold';
    if (entry.root) { attach(entry.root,ticket); return; }
    status();
    entry.promise.then(root=>attach(root,ticket),()=>{
      if (!disposed && ticket===generation) {failed=true;status();}
    });
  }
  function setModel(layout) {
    const nextUrl=layout?.glb_url || null, nextId=layout?.task_id || null;
    if (url===nextUrl && id===nextId) return;
    generation++;
    model?.removeFromParent();
    delete canvas.dataset.modelUuid;
    delete canvas.dataset.modelPaintMs;
    delete canvas.dataset.modelCache;
    model=null; failed=false; announce=false; dirty=true; url=nextUrl; id=nextId;
    key=nextUrl ? layoutKey(layout) : null;
    if (nextUrl && enabled) load();
    else status();
  }
  function setEnabled(value) {
    if (enabled===value && !(value && failed)) return;
    generation++;
    enabled=value;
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
        canvas.dataset.modelPaintMs=String(performance.now()-startedAt);
        schedulePreload();
        canvas.dispatchEvent(new CustomEvent('safetraj:modelready',{
          bubbles:true,detail:{taskId:id,root:frame,url}
        }));
      }
    }
    return target.texture;
  }
  return {setModel,setEnabled,background,depthTexture:target.depthTexture,cameraChanged:()=>{dirty=true;},
    dispose() {
      disposed=true; generation++;
      preloadAbort.abort();
      clearTimeout(preloadTimer);
      if (idleTicket!==null) window.cancelIdleCallback(idleTicket);
      for (const entry of cache.values()) {
        entry.controller.abort();
        if (entry.root) disposeModel(entry.root);
      }
      cache.clear();
      model=null;target.dispose();scene.clear();
    }};
}
