import * as THREE from 'three';
import { LineSegments2 } from 'three/addons/lines/LineSegments2.js';
import { LineSegmentsGeometry } from 'three/addons/lines/LineSegmentsGeometry.js';
import { LineMaterial } from 'three/addons/lines/LineMaterial.js';
import { CSS2DObject } from 'three/addons/renderers/CSS2DRenderer.js';

const ORDER = ['x_min', 'x_max', 'y_min', 'y_max', 'z_min', 'z_max'];
const AXES = ['x', 'y', 'z'];
const EPS = 1e-9;

export function boundsArray(bounds) {
  return Array.isArray(bounds) ? bounds : ORDER.map(key => bounds[key]);
}

export function applyBounds(mesh, bounds) {
  for (let i = 0; i < AXES.length; i++) {
    const axis = AXES[i], low = bounds[2*i], high = bounds[2*i+1];
    mesh.position[axis] = (low + high) / 2;
    // TransformControls 需要可逆矩阵。平面盒保留精确的零宽度语义。
    mesh.scale[axis] = Math.max(EPS, high - low);
  }
}

export function meshBounds(mesh) {
  return AXES.flatMap(axis => {
    const center = mesh.position[axis], size = Math.abs(mesh.scale[axis]);
    const half = size <= EPS ? 0 : size / 2;
    return [center - half, center + half];
  });
}

// 各禁区只共享同一份单位盒几何。选择或播放不重建实例，单个手柄由视口持有。
export function createZoneLayer(scene, workstation) {
  const geometry = new THREE.BoxGeometry();
  const edges = new THREE.EdgesGeometry(geometry);
  const lineGeometry = new LineSegmentsGeometry().fromEdgesGeometry(edges);
  edges.dispose();
  const items = new Map();

  function drop(id) {
    const entry = items.get(id);
    entry.mesh.removeFromParent();
    entry.mesh.material.dispose();
    entry.outline.material.dispose();
    entry.tag?.element.remove();
    items.delete(id);
  }

  function sync(zones, selectedId, draggingMesh) {
    const enabled = zones.filter(z => z.enabled !== false).slice(0, 5);
    const keep = new Set(enabled.map(z => z.zone_id));
    for (const id of items.keys()) if (!keep.has(id)) drop(id);

    for (const zone of enabled) {
      const selected = zone.zone_id === selectedId;
      const color = zone.type === 'speed_zone' ? '#D97706' : '#DC2626';
      let entry = items.get(zone.zone_id);
      if (!entry) {
        const fill = new THREE.MeshBasicMaterial({transparent: true, depthWrite: false});
        const mesh = new THREE.Mesh(geometry, fill);
        mesh.renderOrder = 1;
        const stroke = new LineMaterial({transparent: true, depthTest: false, depthWrite: false});
        const outline = new LineSegments2(lineGeometry, stroke);
        outline.renderOrder = 3;
        mesh.add(outline);
        let tag = null;
        if (workstation) {
          const element = document.createElement('span');
          element.className = 'vp-zone-name';
          element.dataset.zoneId = zone.zone_id;
          tag = new CSS2DObject(element);
          tag.position.set(-0.5, 0, 0.61);
          tag.center.set(0.5, 1);
          mesh.add(tag);
        }
        scene.add(mesh);
        entry = {mesh, outline, tag};
        items.set(zone.zone_id, entry);
      }
      if (entry.mesh !== draggingMesh) applyBounds(entry.mesh, boundsArray(zone.bounds));
      entry.mesh.material.color.set(color);
      entry.selected=selected;
      entry.outline.material.color.set(color);
      paint(entry, false);
      if (entry.tag) {
        entry.tag.element.textContent = zone.name;
        entry.tag.element.style.color = color;
        entry.tag.element.dataset.selected = String(selected);
      }
    }
    return {selected: items.get(selectedId)?.mesh || null, count: items.size};
  }

  function paint(entry,hit) {
    entry.hit=hit;
    entry.mesh.material.opacity=hit ? .29 : entry.selected ? .14 : .08;
    entry.outline.material.opacity=hit || entry.selected ? 1 : .72;
    entry.outline.material.linewidth=hit ? 4.4 : entry.selected ? 2.35 : 1.35;
    if (entry.tag) entry.tag.element.dataset.hit=String(hit);
  }
  return {sync,highlight(ids) {
    for (const [id,item] of items) if(item.hit!==ids.includes(id))paint(item,ids.includes(id));
  }, dispose() {
    for (const id of items.keys()) drop(id);
    geometry.dispose();
    lineGeometry.dispose();
  }};
}
