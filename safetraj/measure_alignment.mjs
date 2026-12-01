// 在 CPU 上解开与前端相同的 Meshopt 顶点缓冲，并在 MuJoCo 世界坐标中复核几何误差。
// 输入为 stdin JSON [{model, references}, ...]。贴图由 Python 单独检查，本脚本只测几何。
import { readFileSync } from 'node:fs';
import { Group, Object3D, Vector3 } from '../frontend/node_modules/three/build/three.module.js';
import { MeshoptDecoder } from '../frontend/node_modules/three/examples/jsm/libs/meshopt_decoder.module.js';

const formats = {
  5120: ['getInt8', 1, 127], 5121: ['getUint8', 1, 255],
  5122: ['getInt16', 2, 32767], 5123: ['getUint16', 2, 65535],
  5125: ['getUint32', 4, 4294967295], 5126: ['getFloat32', 4, 1],
};

function positionReader(gltf, binary) {
  const views = new Map();
  const positions = new Map();
  function bufferView(index) {
    if (views.has(index)) return views.get(index);
    const view = gltf.bufferViews[index];
    const compressed = view.extensions?.EXT_meshopt_compression;
    let bytes;
    if (compressed) {
      if (compressed.buffer !== 0) throw Error('Unexpected external mesh buffer');
      const offset = compressed.byteOffset ?? 0;
      const input = binary.subarray(offset, offset + compressed.byteLength);
      bytes = new Uint8Array(compressed.count * compressed.byteStride);
      MeshoptDecoder.decodeGltfBuffer(bytes, compressed.count, compressed.byteStride, input,
        compressed.mode, compressed.filter ?? 'NONE');
    } else {
      if (view.buffer !== 0) throw Error('Missing binary view');
      const offset = view.byteOffset ?? 0;
      bytes = binary.subarray(offset, offset + view.byteLength);
    }
    views.set(index, bytes);
    return bytes;
  }

  return index => {
    if (positions.has(index)) return positions.get(index);
    const a = gltf.accessors[index];
    if (a.type !== 'VEC3' || a.sparse || !formats[a.componentType]) throw Error('Unsupported POSITION');
    const [method, width, divisor] = formats[a.componentType];
    const stride = gltf.bufferViews[a.bufferView].byteStride ?? (3 * width);
    const bytes = bufferView(a.bufferView);
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const result = new Float64Array(a.count * 3);
    for (let i = 0; i < a.count; i++) {
      for (let j = 0; j < 3; j++) {
        const value = view[method]((a.byteOffset ?? 0) + i * stride + j * width, true);
        result[i * 3 + j] = a.normalized ? Math.max(-1, value / divisor) : value;
      }
    }
    positions.set(index, result);
    return result;
  };
}

function measure(pair) {
  const body = readFileSync(pair.model);
  const n = body.readUInt32LE(12);
  const gltf = JSON.parse(body.toString('utf8', 20, 20 + n));
  const position = positionReader(gltf, body.subarray(28 + n));
  const references = JSON.parse(readFileSync(pair.references, 'utf8')).geoms;
  const root = new Group();
  root.rotation.x = Math.PI / 2;
  const nodes = gltf.nodes.map(src => {
    const node = new Object3D();
    node.name = src.name || '';
    node.userData.mesh = src.mesh;
    if (src.matrix) {
      node.matrixAutoUpdate = false;
      node.matrix.fromArray(src.matrix);
    } else {
      if (src.translation) node.position.fromArray(src.translation);
      if (src.rotation) node.quaternion.fromArray(src.rotation);
      if (src.scale) node.scale.fromArray(src.scale);
    }
    return node;
  });
  gltf.nodes.forEach((src, i) => (src.children ?? []).forEach(child => nodes[i].add(nodes[child])));
  for (const i of gltf.scenes[gltf.scene ?? 0].nodes) root.add(nodes[i]);
  root.updateMatrixWorld(true);

  let points = 0, probeError = 0, boundsError = 0;
  const point = new Vector3();
  for (const geom of references) {
    const node = root.getObjectByName(geom.node);
    if (!node || !geom.probes.length) throw Error('Missing reference geometry ' + geom.node);
    const lo = new Vector3(Infinity, Infinity, Infinity);
    const hi = new Vector3(-Infinity, -Infinity, -Infinity);
    const probes = geom.probes.map(p => new Vector3(...p));
    const nearest = probes.map(() => Infinity);
    node.traverse(part => {
      if (part.userData.mesh == null) return;
      for (const primitive of gltf.meshes[part.userData.mesh].primitives) {
        const xyz = position(primitive.attributes.POSITION);
        for (let i = 0; i < xyz.length; i += 3) {
          point.fromArray(xyz, i).applyMatrix4(part.matrixWorld);
          lo.min(point); hi.max(point);
          for (let j = 0; j < probes.length; j++) {
            nearest[j] = Math.min(nearest[j], probes[j].distanceToSquared(point));
          }
        }
      }
    });
    for (let i = 0; i < 3; i++) {
      boundsError = Math.max(boundsError, Math.abs(lo.getComponent(i) - geom.bounds[0][i]),
        Math.abs(hi.getComponent(i) - geom.bounds[1][i]));
    }
    probeError = Math.max(probeError, Math.sqrt(Math.max(...nearest)));
    points += probes.length;
  }
  const maxMM = Math.max(boundsError, probeError) * 1000;
  if (!points || !Number.isFinite(maxMM) || maxMM >= 1) {
    throw Error('Alignment failed ' + pair.model + ' (' + maxMM + ' mm)');
  }
  return { reference_points: points, max_alignment_error_mm: maxMM,
    max_probe_mm: probeError * 1000, max_bounds_mm: boundsError * 1000 };
}

await MeshoptDecoder.ready;
const scenes = JSON.parse(readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(scenes.map(measure)));
