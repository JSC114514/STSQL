import * as THREE from 'three';
import { LineSegments2 } from 'three/addons/lines/LineSegments2.js';
import { LineSegmentsGeometry } from 'three/addons/lines/LineSegmentsGeometry.js';
import { LineMaterial } from 'three/addons/lines/LineMaterial.js';
import { createPandaLayer } from './pandaLayer';
import { objectLabels } from './objectLabels';
import { applyBounds, createZoneLayer, meshBounds } from './components/viewportZones';
import { createModelLayer } from './mujocoModel';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { TransformControls } from 'three/addons/controls/TransformControls.js';
import { CSS2DObject, CSS2DRenderer } from 'three/addons/renderers/CSS2DRenderer.js';

// 直接使用 MuJoCo 的世界 XYZ（Z 向上），所有位置和几何尺寸均为米。
const V = (x=0,y=0,z=0) => new THREE.Vector3(x,y,z);
const palette = [0x88c9ce,0xe8c88e,0xb0a3d0,0xb5cd9e,0x9eafcd];

function release(group) {
  group.traverse(obj => {
    obj.geometry?.dispose();
    if (Array.isArray(obj.material)) obj.material.forEach(m=>m.dispose());
    else obj.material?.dispose();
    if (obj.isCSS2DObject) obj.element.remove();
  });
  group.clear();
}

function boxMesh(color, opacity) {
  const geom = new THREE.BoxGeometry();
  const mesh = new THREE.Mesh(geom,new THREE.MeshBasicMaterial({color,transparent:true,opacity,depthWrite:false}));
  const edges = new THREE.LineSegments(new THREE.EdgesGeometry(geom),new THREE.LineBasicMaterial({color}));
  mesh.add(edges);
  return mesh;
}

function label(text, style) {
  const span=document.createElement('span');
  span.className='world-label '+style;
  span.textContent=text;
  return new CSS2DObject(span);
}

export function createWorkbench(host, callbacks, {workstation = false} = {}) {
  const renderer=new THREE.WebGLRenderer({antialias:true,alpha:false,powerPreference:'low-power'});
  const canvas=renderer.domElement;
  canvas.dataset.testid='world-canvas';
  canvas.setAttribute('aria-label','三维工作台，左键旋转、右键平移、滚轮缩放');
  canvas.tabIndex=0;
  host.appendChild(canvas);
  // 高清录制只选择光栅采样率，沿用工作台默认相机、视场和场景坐标。
  const nativeResolution = new URLSearchParams(window.location.search).get('renderScale') === 'native';
  const deviceRatio = Math.min(window.devicePixelRatio || 1, nativeResolution ? 2 : workstation ? 1 : 1.5);
  const gl = renderer.getContext();
  const info = gl.getExtension('WEBGL_debug_renderer_info');
  const software = info && /swiftshader|llvmpipe|software rasterizer|microsoft basic render/i.test(gl.getParameter(info.UNMASKED_RENDERER_WEBGL));
  renderer.setPixelRatio(deviceRatio);
  let inPlayback=false;
  function setPlaying(playing) {
    inPlayback=playing;
    arm?.setPlaying(playing && !nativeResolution);
    // 软光栅仅在播放中降低 3D 前景采样率，视频、标签、曲线与暂停后的画面仍以原分辨率显示。
    const ratio = playing && software && !nativeResolution ? Math.min(deviceRatio, .42) : deviceRatio;
    if (renderer.getPixelRatio() === ratio) return;
    renderer.setPixelRatio(ratio);
    invalidate();
  }
  renderer.setClearColor(workstation ? 0xf6f7f9 : 0x16292d);
  const guides=objectLabels(host, workstation);
  let labelsDirty=true;
  const labels=new CSS2DRenderer();
  labels.domElement.className='world-label-layer';
  host.appendChild(labels.domElement);
  const scene=new THREE.Scene();
  const camera=new THREE.PerspectiveCamera(40,1,.005,50);
  camera.up.set(0,0,1);
  const room = new THREE.Group(), path = new THREE.Group(), references = new THREE.Group();
  const zones = createZoneLayer(scene, workstation);
  let selectedMesh = null;
  // 小球有一圈实心白色轮廓，在深色桌面和亮色参考物上都能看清。
  const marker = new THREE.Group();
  const markerGeometry = new THREE.SphereGeometry(.009, 14, 10);
  const rim = new THREE.Mesh(markerGeometry, new THREE.MeshBasicMaterial({color: 0xffffff, depthTest: false}));
  rim.scale.setScalar(1.38); rim.renderOrder = 8;
  const dot = new THREE.Mesh(markerGeometry, new THREE.MeshBasicMaterial({color: 0x2563eb, depthTest: false}));
  dot.renderOrder = 9;
  marker.add(rim, dot); marker.visible = false;
  scene.add(room, path, references, marker);
  let hitSteps = new Uint8Array(0);
  const fitBox = new THREE.Box3();

  // 先注册手柄事件；原生控件命中轴时会在 OrbitControls 收到按下事件前锁住相机。
  const gizmo=new TransformControls(camera,canvas);
  gizmo.setSize(.78);
  const helper=gizmo.getHelper();
  helper.visible = false;
  scene.add(helper);
  const orbit=new OrbitControls(camera,canvas);
  orbit.minDistance=.08;
  orbit.maxDistance=15;
  orbit.enableDamping=false;
  const fitCenter=V();
  let fitRadius=.5, scheduled=0, dead=false, active=false, changed=false;
  let dragStart=null;
  const projected=V(), projectedTip=V();
  let projectionDirty = true;
  const modelLayer=createModelLayer(renderer,camera,invalidate,callbacks.modelStatus,workstation);
  // 在同一次屏幕绘制中恢复缓存的颜色和深度，夹爪经过桌面或柜门后方时仍会被遮挡。
  const backdropMaterial = new THREE.ShaderMaterial({
    uniforms: { colorMap: {value: null}, depthMap: {value: modelLayer.depthTexture} },
    vertexShader: 'varying vec2 tc; void main(){tc=uv; gl_Position=vec4(position.xy,0.,1.);}',
    fragmentShader: [
      'varying vec2 tc; uniform sampler2D colorMap, depthMap;',
      'void main(){gl_FragColor=texture2D(colorMap,tc); gl_FragDepth=texture2D(depthMap,tc).r;',
      // Only the static tabletop uses this material. The arm, overlays and video keep their recorded colors.
      'float luma=dot(gl_FragColor.rgb,vec3(0.2126,0.7152,0.0722));',
      'gl_FragColor.rgb=mix(gl_FragColor.rgb,vec3(luma),0.22);',
      '#include <colorspace_fragment>',
      '}',
    ].join('\n'),
    depthWrite:true, depthTest:true, depthFunc:THREE.AlwaysDepth,
  });
  const backdrop = new THREE.Mesh(new THREE.PlaneGeometry(2,2),backdropMaterial);
  backdrop.renderOrder=-1000;backdrop.frustumCulled=false;
  scene.add(backdrop);
  const arm=workstation ? createPandaLayer(scene,canvas,invalidate,software) : null;
  const boxesAndGrid=new THREE.Group();
  let progress=null,activeByStep=[],lastStep=-1;

  function draw() {
    scheduled=0;
    if (dead || !host.clientWidth || !host.clientHeight) return;
    const background = modelLayer.background();
    boxesAndGrid.visible = background === null;
    scene.background = workstation ? null : background;
    backdrop.visible = workstation && background !== null;
    backdropMaterial.uniforms.colorMap.value = background;
    renderer.render(scene,camera);
    if (labelsDirty) {
      labels.render(scene,camera);
      guides.arrange(camera,host.clientWidth,host.clientHeight);
      labelsDirty=false;
    }
    // 暴露实际投影中心与相机姿态，便于验收对真实三轴手柄做鼠标命中测试。
    if (projectionDirty && selectedMesh) {
      projected.copy(selectedMesh.position).project(camera);
      canvas.dataset.gizmoX = String((projected.x+1)/2);
      canvas.dataset.gizmoY = String((1-projected.y)/2);
      // 缩放、斜视下拾取真正的轴时可用这三个屏幕方向，不依赖硬编码视口大小。
      for (const axis of ['x','y','z']) {
        const tip = projectedTip.copy(selectedMesh.position);
        tip[axis] += .01;
        tip.project(camera);
        const vx = (tip.x - projected.x) * host.clientWidth;
        const vy = (projected.y - tip.y) * host.clientHeight;
        const length = Math.hypot(vx, vy);
        if (length) canvas.dataset['axis' + axis.toUpperCase() + 'Direction'] = [vx/length, vy/length].join(',');
      }
    } else if (!selectedMesh) {
      delete canvas.dataset.gizmoX; delete canvas.dataset.gizmoY;
    }
    projectionDirty = false;
    canvas.dataset.camera=camera.position.toArray().join(',');
    canvas.dataset.draws=String(Number(canvas.dataset.draws||0)+1);
    canvas.dataset.triangles=String(renderer.info.render.triangles);
    canvas.dataset.drawCalls=String(renderer.info.render.calls);
  }
  function invalidate() {
    if (!dead && !scheduled) scheduled=requestAnimationFrame(draw);
  }
  function relabel() { labelsDirty=true; projectionDirty=true; modelLayer.cameraChanged(); invalidate(); }
  function setZones(list, selectedId) {
    if (active && !list.some(z => z.zone_id === canvas.dataset.selectedZone && z.enabled !== false &&
                                  z.zone_id === selectedId)) cancelDrag();
    const result = zones.sync(list, selectedId, active ? selectedMesh : null);
    zones.highlight(activeByStep[lastStep] || []);
    if (selectedMesh !== result.selected) {
      gizmo.detach();
      selectedMesh = result.selected;
      if (selectedMesh) gizmo.attach(selectedMesh);
    }
    helper.visible = Boolean(selectedMesh);
    canvas.dataset.zoneCount = String(result.count);
    canvas.dataset.selectedZone = selectedId || '';
    canvas.dataset.gizmoAttached = String(Boolean(selectedMesh));
    labelsDirty = true; projectionDirty = true;
    invalidate();
  }
  // 八轨迹校准工作台依然经同一个渲染器显示单框。
  function setBox(bounds) {
    setZones([{zone_id: 'legacy', name: '禁区', type: 'keep_out', bounds}], 'legacy');
  }
  function dragState(event) {
    active=event.value;
    orbit.enabled=!active;
    canvas.dataset.orbit=String(orbit.enabled);
    if (active) {
      dragStart=selectedMesh ? meshBounds(selectedMesh) : null;
      changed=false;
      canvas.focus({preventScroll:true});
    } else if (changed && selectedMesh) {
      changed=false;
      callbacks.commit(meshBounds(selectedMesh));
    }
    invalidate();
  }
  function objectMoved() {
    if (!active || !selectedMesh) return;
    changed=true; labelsDirty=true; projectionDirty=true;
    callbacks.preview(meshBounds(selectedMesh));
    invalidate();
  }
  function cancelDrag() {
    if (!active) return;
    const original=dragStart;
    changed=false;
    gizmo.pointerUp(null);
    orbit.enabled=true;
    if (original && selectedMesh) applyBounds(selectedMesh, original);
    labelsDirty=true; projectionDirty=true;
    callbacks.preview(null);
  }
  function axisChanged(event) { canvas.dataset.axis=event.value || ''; }
  canvas.dataset.orbit='true';
  gizmo.addEventListener('dragging-changed',dragState);
  gizmo.addEventListener('axis-changed',axisChanged);
  gizmo.addEventListener('objectChange',objectMoved);
  gizmo.addEventListener('change',invalidate);
  orbit.addEventListener('change',relabel);
  canvas.addEventListener('pointercancel',cancelDrag);

  function cameraView(view) {
    const dir = (view === 'top' ? V(0,-.0001,1) : view === 'side' ? V(0,-1,.0001) :
      workstation ? V(.84,1.05,.83) : V(.9,-1.25,.92)).normalize();
    const tanY = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
    const tanX = tanY * camera.aspect;
    let dist = fitRadius / Math.sin(Math.atan(Math.min(tanX, tanY))) * 1.03;
    if (workstation && !fitBox.isEmpty()) {
      // 按 8 个角点在当前视锥中的投影取距离，宽视口优先让桌面占满垂直空间。
      const right = V().crossVectors(camera.up,dir).normalize();
      const up = V().crossVectors(dir,right);
      let required = .16;
      for (const x of [fitBox.min.x,fitBox.max.x]) for (const y of [fitBox.min.y,fitBox.max.y]) {
        for (const z of [fitBox.min.z,fitBox.max.z]) {
          const relative = V(x,y,z).sub(fitCenter);
          required = Math.max(required, relative.dot(dir) + Math.max(
            Math.abs(relative.dot(right))/tanX, Math.abs(relative.dot(up))/tanY));
        }
      }
      // 斜视下包围盒跨角比实际任务物体更宽；收紧余白使末端与限制区更容易辨认。
      const margin = view === 'top' || view === 'side' ? 1.16 : 1.02;
      dist = Math.max(.30, required * margin);
    }
    orbit.target.copy(fitCenter);
    camera.position.copy(fitCenter).addScaledVector(dir,dist);
    orbit.update();
    invalidate();
  }
  function resize() {
    const w=host.clientWidth,h=host.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w,h,false); labels.setSize(w,h);
    camera.aspect=w/h; camera.updateProjectionMatrix();
    relabel();
  }
  const observer=new ResizeObserver(resize);
  observer.observe(host);
  resize();

  function setRoom(layout,frames,box) {
    release(room);guides.clear();labelsDirty=true;
    boxesAndGrid.clear();room.add(boxesAndGrid);
    arm?.setLayout(layout);
    const fitted=fitBox.makeEmpty();
    if (layout?.robot?.base_origin) {
      const origin=V(...layout.robot.base_origin);
      fitted.expandByPoint(origin);fitted.expandByPoint(origin.clone().add(V(0,0,.40)));
      if(layout.robot.metric_fingers===false)fitted.expandByPoint(origin.clone().add(V(0,0,.55)));
    }
    for (const f of frames) {
      if ([f.ee_x,f.ee_y,f.ee_z].every(Number.isFinite)) fitted.expandByPoint(V(f.ee_x,f.ee_y,f.ee_z));
    }
    fitted.expandByPoint(V(box[0],box[2],box[4]));
    fitted.expandByPoint(V(box[1],box[3],box[5]));
    for (const [i,obj] of (layout?.objects || []).entries()) {
      const center=V(...obj.center),size=V(...obj.size);
      const body=boxMesh(workstation ? 0x8291a2 : palette[i%palette.length],.20);
      body.position.copy(center); body.scale.copy(size); boxesAndGrid.add(body);
      const tag=label(obj.name,'object-tag');
      tag.position.copy(center); tag.position.z+=size.z/2+.010;
      room.add(tag);
      guides.add(tag,workstation ? '#84909e' : '#'+body.material.color.getHexString());
      fitted.expandByPoint(center.clone().addScaledVector(size,-.5));
      fitted.expandByPoint(center.clone().addScaledVector(size,.5));
    }
    // 缺少真实支撑面时显示附近的参考网格，在视口中标明高度未标定。
    const z=Number.isFinite(layout?.table_z) ? layout.table_z : Math.floor(fitted.min.z*10)/10;
    fitted.expandByPoint(V(fitted.min.x,fitted.min.y,z));
    fitted.getCenter(fitCenter);
    fitRadius=Math.max(.24,fitted.getSize(V()).length()/2);
    const side=Math.max(1,Math.ceil(fitRadius*2.8*10)/10);
    const plane=new THREE.Mesh(new THREE.PlaneGeometry(side,side),
      new THREE.MeshBasicMaterial({color:workstation ? 0xcbd1d9 : 0x80a4a5,transparent:true,opacity:.1,side:THREE.DoubleSide,depthWrite:false}));
    plane.position.set(Math.round(fitCenter.x*10)/10,Math.round(fitCenter.y*10)/10,z);
    boxesAndGrid.add(plane);
    const grid=new THREE.GridHelper(side,Math.round(side*10),workstation ? 0xa5adb8 : 0x65837e,workstation ? 0xd3d9df : 0x375350);
    grid.rotation.x=Math.PI/2;
    grid.position.copy(plane.position); grid.position.z+=.0001;
    boxesAndGrid.add(grid);
    // 在支撑面投影原点上显示世界轴方向，并以竖线联系到真正的世界原点。
    const axisSize=Math.min(.16,side*.16);
    const axes=new THREE.AxesHelper(axisSize);
    axes.position.z=z+.001;
    room.add(axes);
    if (Math.abs(z)>.001) room.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints([V(),V(0,0,z)]),
      new THREE.LineBasicMaterial({color:0x536cb2})));
    for (const [name,offset] of [['X',V(axisSize,0,0)],['Y',V(0,axisSize,0)],['Z',V(0,0,axisSize)]]) {
      const tag=label(name,'axis-tag axis-'+name);
      tag.position.copy(axes.position).add(offset); room.add(tag);
    }
    cameraView('default');
  }
  function setPath(frames, intervals) {
    release(path);
    activeByStep=Array.from({length:frames.length},()=>[]);
    const counts=new Uint32Array(frames.length),pointCounts=new Uint32Array(frames.length),crossCounts=new Uint32Array(frames.length);
    progress={counts,pointCounts,crossCounts};
    const normal = new THREE.Color(workstation ? '#2563EB' : '#9ADEFF');
    const hit = new THREE.Color('#DC2626');
    hitSteps = new Uint8Array(frames.length);
    const measured = new Uint8Array(frames.length);
    const crossing = new Uint8Array(frames.length);
    for (const interval of intervals) {
      const lo = Math.max(0, Array.isArray(interval) ? interval[0] : interval.start_step);
      const hi = Math.min(frames.length - 1, Array.isArray(interval) ? interval[1] : interval.end_step);
      if (lo > hi) continue;
      hitSteps.fill(1, lo, hi + 1);
      if (interval.zone_id) for(let k=lo;k<=hi;k++) {
        if (!activeByStep[k].includes(interval.zone_id)) activeByStep[k].push(interval.zone_id);
      }
      if (interval.match_kind === 'segment_crossing') crossing.fill(1, lo, hi + 1);
      if (!interval.is_interpolated) measured.fill(1, lo, hi + 1);
    }
    const points = [], vertices = [], colors = [], crosses = [];
    for (let i = 0; i < frames.length; i++) {
      const f = frames[i];
      if (measured[i]) points.push(f.ee_x,f.ee_y,f.ee_z);
      pointCounts[i]=points.length/3;
      counts[i]=vertices.length/6;crossCounts[i]=crosses.length/6;
      if (i === 0) continue;
      const prev = frames[i-1];
      const pair = [prev.ee_x,prev.ee_y,prev.ee_z,f.ee_x,f.ee_y,f.ee_z];
      if (!pair.every(Number.isFinite)) continue;
      if (crossing[i]) crosses.push(...pair);
      const c = hitSteps[i] ? hit : normal;
      vertices.push(...pair); colors.push(c.r,c.g,c.b,c.r,c.g,c.b);
      counts[i]=vertices.length/6;crossCounts[i]=crosses.length/6;
    }
    if (vertices.length) {
      const geom = new LineSegmentsGeometry();
      geom.setPositions(vertices); geom.setColors(colors);
      const line = new LineSegments2(geom,new LineMaterial({linewidth:2.8,vertexColors:true,depthTest:false,depthWrite:false}));
      line.renderOrder = 4; path.add(line);
      if (workstation) {
        progress.played=geom;
        const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(vertices,3));
        g.setAttribute('color',new THREE.Float32BufferAttribute(colors,3));
        const preview=new THREE.LineSegments(g,new THREE.LineBasicMaterial({vertexColors:true,transparent:true,opacity:.28,depthTest:false,depthWrite:false}));
        preview.renderOrder=3;path.add(preview);progress.preview=g;progress.total=vertices.length/6;
      }
    }
    // 两端点均在墙外时，只高亮连接它们的插值段，不把端点画成框内实测点。
    if (crosses.length) {
      const geom = new LineSegmentsGeometry();
      geom.setPositions(crosses);
      const line = new LineSegments2(geom,new LineMaterial({color:0xdc2626,linewidth:4.3,depthTest:false,depthWrite:false}));
      line.renderOrder = 5; path.add(line);if(workstation)progress.cross=geom;
    }
    if (points.length) {
      const g = new THREE.BufferGeometry();
      g.setAttribute('position',new THREE.Float32BufferAttribute(points,3));
      const dots = new THREE.Points(g,new THREE.PointsMaterial({color:0xdc2626,size:.005,depthTest:false,depthWrite:false}));
      dots.renderOrder = 5; path.add(dots);if(workstation)progress.points=g;
    }
    updateProgress(lastStep);
    canvas.dataset.hitSteps = String(hitSteps.reduce((total,n) => total+n, 0));
    canvas.dataset.crossingSegments = String(crosses.length / 6);
    if (marker.visible) dot.material.color.set(hitSteps[Number(canvas.dataset.step)] ? 0xdc2626 : 0x2563eb);
    invalidate();
  }
  function setReferences(lines) {
    release(references);
    const segments = [];
    let count = 0;
    for (const ref of lines.slice(0,8)) {
      if (ref.points.length < 2) continue;
      count++;
      for (let i = 1; i < ref.points.length; i++) {
        const a = ref.points[i-1], b = ref.points[i];
        segments.push(a.ee_x,a.ee_y,a.ee_z,b.ee_x,b.ee_y,b.ee_z);
      }
    }
    if (segments.length) {
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute('position',new THREE.Float32BufferAttribute(segments,3));
      const line = new THREE.LineSegments(geometry,new THREE.LineBasicMaterial({
        color:0x7e8997, transparent:true, opacity:.58, depthTest:false, depthWrite:false
      }));
      references.add(line);
    }
    canvas.dataset.referenceCount = String(count);
    canvas.dataset.referenceDraws = String(references.children.length);
    invalidate();
  }
  function updateProgress(step) {
    if (!workstation || !progress)return;
    const n=progress.counts[step]||0;
    if(progress.played)progress.played.instanceCount=n;
    if(progress.preview)progress.preview.setDrawRange(2*n,2*(progress.total-n));
    if(progress.cross)progress.cross.instanceCount=progress.crossCounts[step]||0;
    if(progress.points)progress.points.setDrawRange(0,progress.pointCounts[step]||0);
    const hits=activeByStep[step]||[];
    zones.highlight(hits);canvas.dataset.activeZones=hits.join(',');
    canvas.dataset.playedSegments=String(n);
  }
  function setStep(frame) {
    lastStep=frame?.step??-1;updateProgress(lastStep);arm?.setFrame(frame);
    marker.visible = Boolean(frame && [frame.ee_x,frame.ee_y,frame.ee_z].every(Number.isFinite));
    if (marker.visible) {
      marker.position.set(frame.ee_x,frame.ee_y,frame.ee_z);
      dot.material.color.set(hitSteps[frame.step] ? 0xdc2626 : 0x2563eb);
      canvas.dataset.xyz = marker.position.toArray().join(',');
    } else {
      delete canvas.dataset.xyz;
    }
    canvas.dataset.step = marker.visible ? String(frame.step) : '';
    if (inPlayback && !dead) {
      // 共享时钟已到达这一帧，在同次提交画出关节与游标，避免再空等一个动画帧。
      cancelAnimationFrame(scheduled);
      draw();
    } else invalidate();
  }
  const lost=event=>{event.preventDefault(); callbacks.fail();};
  canvas.addEventListener('webglcontextlost',lost);
  return {
    setPlaying, setRobot:value=>arm?.setEnabled(value), setModel:modelLayer.setModel, setReal:modelLayer.setEnabled,
    setLabels(show) {
      host.classList.toggle('hide-object-labels',!show);
      canvas.dataset.labelsVisible=String(show);
    },
    setRoom,setPath,setBox,setZones,setReferences,setStep,cameraView,setMode:mode=>{gizmo.setMode(mode);invalidate();},
    dispose() {
      dead=true; cancelAnimationFrame(scheduled); observer.disconnect();
      canvas.removeEventListener('webglcontextlost',lost);
      canvas.removeEventListener('pointercancel',cancelDrag);
      gizmo.removeEventListener('dragging-changed',dragState);
      gizmo.removeEventListener('objectChange',objectMoved);
      gizmo.removeEventListener('axis-changed',axisChanged);
      gizmo.removeEventListener('change',invalidate); orbit.removeEventListener('change',relabel);
      gizmo.detach();gizmo.dispose();orbit.dispose();scene.remove(helper);zones.dispose();
      scene.background=null;arm?.dispose();modelLayer.dispose();release(scene);
      renderer.dispose(); renderer.forceContextLoss();
      guides.dispose();labels.domElement.remove(); canvas.remove();
    }
  };
}
