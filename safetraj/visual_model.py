"""Bake MuJoCo visual geoms at the restored state into an embedded, metre-scale glTF 2.0."""
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile

import mujoco
import numpy as np
from PIL import Image
import trimesh
from trimesh.visual.material import PBRMaterial
from trimesh.visual.texture import TextureVisuals

from .scenes import layout_path

# glTF 的 +Y 朝上；逆变换仅在浏览器的真实场景根节点上应用一次。
Z_UP_TO_Y_UP = np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 1]], dtype=float)
T = mujoco.mjtGeom
MAX_TEXTURE_SIZE = 512
DEFAULT_PACKER = Path(__file__).resolve().parents[1] / "frontend/node_modules/.bin/gltfpack"


def geom_owners(env, model):
    """Resolve nested bodies (including drawers, robot grippers and mounts) to their owner."""
    roots = {}
    for members in (env.objects_dict, env.fixtures_dict):
        for name, obj in members.items():
            roots[model.body(obj.root_body).id] = name
    for robot in env.robots:
        roots[model.body(robot.robot_model.root_body).id] = "@robot"
    bodies = ["@arena"] * model.nbody
    for i in range(1, model.nbody):
        name = model.body(i).name or ""
        if re.match(r"^(robot|gripper|mount)\d+_", name):
            bodies[i] = "@robot"
        else:
            bodies[i] = roots.get(i, bodies[model.body_parentid[i]])
    return [bodies[i] for i in model.geom_bodyid]


def visible_geoms(model, data):
    # 使用 MuJoCo 的可视化选择与实际材质颜色，不建立 OpenGL 上下文。
    option = mujoco.MjvOption()
    option.geomgroup[0] = 0  # robosuite 的碰撞专用组
    option.geomgroup[1] = 1
    option.sitegroup[:] = 0
    visual = mujoco.MjvScene(model, maxgeom=max(2048, model.ngeom * 2 + model.nsite))
    mujoco.mjv_updateScene(model, data, option, None, mujoco.MjvCamera(), mujoco.mjtCatBit.mjCAT_ALL, visual)
    for geom in visual.geoms[:visual.ngeom]:
        if geom.objtype == mujoco.mjtObj.mjOBJ_GEOM and geom.rgba[3] > 0:
            yield geom.objid, np.clip(geom.rgba.copy(), 0, 1)


def mesh_corners(model, mesh):
    # 一个位置索引在 UV 接缝或硬边上可以配多个 UV / 法线，必须按面角分别取值。
    first = model.mesh_faceadr[mesh]
    faces = slice(first, first + model.mesh_facenum[mesh])
    vi = model.mesh_face[faces].reshape(-1)
    ni = model.mesh_facenormal[faces].reshape(-1)
    points = model.mesh_vert[model.mesh_vertadr[mesh] + vi]
    normals = model.mesh_normal[model.mesh_normaladr[mesh] + ni]
    tex_start = model.mesh_texcoordadr[mesh]
    uv = None
    if tex_start >= 0:
        ti = model.mesh_facetexcoord[faces].reshape(-1)
        if np.any(ti < 0):
            raise ValueError("Incomplete explicit texture coordinates")
        uv = model.mesh_texcoord[tex_start + ti]
    return points, normals, uv


def primitive_corners(shape, size, extent):
    # 基础几何以其 MuJoCo 半尺寸建模；有限平面保留原大小，无限平面裁到场景范围。
    radius, half, _ = size
    if shape == T.mjGEOM_PLANE:
        x, y = np.where(size[:2] > 0, size[:2], extent)
        primitive = trimesh.Trimesh([[-x,-y,0], [x,-y,0], [x,y,0], [-x,y,0]],
                                    [[0,1,2], [0,2,3]], process=False)
    elif shape == T.mjGEOM_BOX:
        primitive = trimesh.creation.box(extents=2 * size)
    elif shape == T.mjGEOM_CYLINDER:
        primitive = trimesh.creation.cylinder(radius=radius, height=2*half, sections=48)
    elif shape in (T.mjGEOM_SPHERE, T.mjGEOM_ELLIPSOID):
        primitive = trimesh.creation.icosphere(subdivisions=3)
        primitive.apply_scale(size if shape == T.mjGEOM_ELLIPSOID else radius)
    elif shape == T.mjGEOM_CAPSULE:
        primitive = trimesh.creation.capsule(radius=radius, height=2*half, count=[20, 40])
        primitive.apply_translation(-primitive.bounds.mean(axis=0))
    else:
        raise ValueError(f"Unsupported visible geom type {shape}")
    points = primitive.triangles.reshape(-1, 3)
    normals = np.repeat(primitive.face_normals, 3, axis=0)
    if shape == T.mjGEOM_CYLINDER:
        side = abs(normals[:, 2]) < .5
        normals[side, :2] = points[side, :2]
        normals[side, 2] = 0
    elif shape in (T.mjGEOM_SPHERE, T.mjGEOM_ELLIPSOID, T.mjGEOM_CAPSULE):
        normals = points.copy()
        if shape == T.mjGEOM_CAPSULE:
            normals[:, 2] -= np.clip(points[:, 2], -half, half)
        elif shape == T.mjGEOM_ELLIPSOID:
            normals /= size**2
    return points, normals, None


def generated_uv(model, geom, points):
    """MuJoCo object-linear 2D texgen for geoms without explicit mesh UVs."""
    mat = model.geom_matid[geom]
    repeat = np.array(model.mat_texrepeat[mat], dtype=float)
    shape = model.geom_type[geom]
    half = model.geom_size[geom, :2].copy()
    if shape in (T.mjGEOM_SPHERE, T.mjGEOM_CYLINDER, T.mjGEOM_CAPSULE):
        half[1] = half[0]
    if model.mat_texuniform[mat]:
        half = np.ones(2)
    else:
        half = np.where(half > 0, half, 1.)
    return points[:, :2] / half * repeat * [.5, -.5] - .5


def clip_face(polygon, axis, sign):
    # 只对跨越立方体接缝的三角形切分，插值坐标和法线，不移动物体表面。
    for other in range(3):
        if other == axis:
            continue
        for side in (-1, 1):
            if not len(polygon):
                return polygon
            distances = sign * polygon[:, 6+axis] - side * polygon[:, 6+other]
            clipped = []
            for i, current in enumerate(polygon):
                previous = polygon[i-1]
                old, new = distances[i-1], distances[i]
                if (old >= 0) != (new >= 0):
                    clipped.append(previous + (old / (old-new)) * (current-previous))
                if new >= 0:
                    clipped.append(current)
            polygon = np.asarray(clipped)
    return polygon


def cube_corners(model, geom, texture, points, normals):
    # OpenGL 立方体匹配方向为 +X、-X、+Y、-Y、+Z、-Z。
    # 单幅方图复用于六面；六面各异时，将它们放进有防渗色边缘的 3×2 图集。
    kind = model.geom_type[geom]
    size = model.geom_size[geom].copy()
    if kind in (T.mjGEOM_CYLINDER, T.mjGEOM_CAPSULE):
        size = np.array([size[0], size[0], size[1]])
    if kind == T.mjGEOM_SPHERE:
        size = np.full(3, size[0])
    size = np.where(size > 0, size, 1.)
    directions = points if kind == T.mjGEOM_MESH else points/size
    if model.mat_texuniform[model.geom_matid[geom]]:
        directions = directions * size
    rows = np.column_stack((points, normals, directions)).reshape(-1, 3, 9)
    packed = []
    six_faces = model.tex_height[texture] != model.tex_width[texture]
    maps = [(-3,-2),(3,-2),(1,3),(1,-3),(1,-2),(-1,-2)]
    for tri in rows:
        for face, (s_axis,t_axis) in enumerate(maps):
            axis, sign = face//2, (1 if face%2==0 else -1)
            polygon = clip_face(tri,axis,sign)
            if len(polygon)<3:
                continue
            d=polygon[:,6:9]
            major=np.maximum(sign*d[:,axis], 1e-15)
            uv=np.column_stack([d[:,abs(i)-1]*np.sign(i)/major for i in (s_axis,t_axis)])
            uv=np.clip((uv+1)*.5,0,1)
            if six_faces:
                # PIL 图集的行从顶部起算，送入 trimesh 的 V 从底部起算。
                uv[:,0]=((face%3)*168+2.5+163*uv[:,0])/504
                uv[:,1]=1-((face//3)*168+2.5+163*(1-uv[:,1]))/336
            vertices=np.column_stack((polygon[:,:6],uv))
            for j in range(1,len(vertices)-1):
                part=vertices[[0,j,j+1]]
                area=np.linalg.norm(np.cross(part[1,:3]-part[0,:3],part[2,:3]-part[0,:3]))
                if area>1e-16:
                    packed.append(part)
    corners=np.concatenate(packed)
    length=np.maximum(np.linalg.norm(corners[:,3:6],axis=1,keepdims=True),1e-20)
    return corners[:,:3],corners[:,3:6]/length,corners[:,6:]


def embedded_image(model, texture):
    kind = model.tex_type[texture]
    if kind not in (mujoco.mjtTexture.mjTEXTURE_2D, mujoco.mjtTexture.mjTEXTURE_CUBE):
        raise ValueError(f"Unsupported visual texture type {kind}")
    height, width, channels = (int(a[texture]) for a in (model.tex_height, model.tex_width, model.tex_nchannel))
    begin = model.tex_adr[texture]
    data = model.tex_data.reshape(-1)[begin:begin+height*width*channels].reshape(height,width,channels)
    def face_image(pixels):
        pixels=pixels[::-1]
        return Image.fromarray(np.ascontiguousarray(pixels[:,:,0] if channels==1 else pixels))
    if kind==mujoco.mjtTexture.mjTEXTURE_CUBE and height!=width:
        if height!=6*width:
            raise ValueError("Invalid cubemap dimensions")
        tiles=[]
        for face in data.reshape(6,width,width,channels):
            tile=np.asarray(face_image(face).convert("RGBA").resize((164,164),Image.Resampling.LANCZOS))
            tiles.append(np.pad(tile,((2,2),(2,2),(0,0)),mode="edge"))
        img=Image.fromarray(np.vstack((np.hstack(tiles[:3]),np.hstack(tiles[3:]))))
    else:
        # MuJoCo 的首行对应 OpenGL 下边；trimesh 在转 glTF 时同时把 V 改为 1−V。
        img=face_image(data)
    has_alpha='A' in img.getbands() and img.getchannel('A').getextrema()[0]<255
    img=img.convert("RGBA" if has_alpha else "RGB")
    img.thumbnail((MAX_TEXTURE_SIZE,MAX_TEXTURE_SIZE),Image.Resampling.LANCZOS)
    img.format="PNG" if has_alpha else "JPEG"
    return img


def base_texture(model, mat):
    if mat < 0:
        return -1
    roles = model.mat_texid[mat]
    for role in (mujoco.mjtTextureRole.mjTEXROLE_RGBA, mujoco.mjtTextureRole.mjTEXROLE_RGB):
        if roles[int(role)] >= 0:
            return int(roles[int(role)])
    return -1


def surface(model, geom, rgba, images, materials):
    mat = int(model.geom_matid[geom])
    tex = base_texture(model, mat)
    key = (mat, tuple(rgba))
    if key not in materials:
        if tex >= 0 and tex not in images:
            images[tex] = embedded_image(model, tex)
        image = images.get(tex)
        alpha = float(rgba[3])
        # 老版 MJCF 的主要高光参数是 shininess；其余使用显式 PBR 参数。
        rough = float(model.mat_roughness[mat]) if mat >= 0 else .8
        if rough < 0:
            shine = float(model.mat_shininess[mat]) if mat >= 0 else 0
            rough = np.clip(np.sqrt(2 / (2 + 128*shine)), .32, 1.)
        materials[key] = PBRMaterial(
            name=f"material_{len(materials)}", baseColorFactor=rgba, baseColorTexture=image,
            metallicFactor=max(0., float(model.mat_metallic[mat])) if mat >= 0 else 0.,
            roughnessFactor=float(rough), doubleSided=False,
            alphaMode="BLEND" if alpha < .999 or (image is not None and image.mode == "RGBA") else "OPAQUE",
        )
    return materials[key], tex


def visual_mesh(model, geom, material, texture):
    kind = model.geom_type[geom]
    if kind == T.mjGEOM_MESH:
        points, normals, uv = mesh_corners(model, model.geom_dataid[geom])
    else:
        points, normals, uv = primitive_corners(kind, model.geom_size[geom], model.stat.extent)
    if texture>=0 and model.tex_type[texture]==mujoco.mjtTexture.mjTEXTURE_CUBE:
        points,normals,uv=cube_corners(model,geom,texture,points,normals)
    elif uv is None and texture>=0:
        uv = generated_uv(model, geom, points)
    normals = normals / np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-20)
    # 只合并位置、法线和纹理坐标均相同的面角；不按比例抽稀三角形。
    fields = [points, normals] if uv is None else [points, normals, uv]
    corners = np.ascontiguousarray(np.column_stack(fields), dtype='<f4')
    keys = corners.view(np.dtype((np.void, corners.shape[1]*4))).ravel()
    _, keep, indices = np.unique(keys, return_index=True, return_inverse=True)
    unique = corners[keep]
    visual = TextureVisuals(uv=unique[:, 6:] if uv is not None else None, material=material)
    return trimesh.Trimesh(vertices=unique[:, :3], faces=indices.reshape(-1,3),
                           vertex_normals=unique[:, 3:6], visual=visual, process=False)


def reference_points(geom, data, mesh, node, owner, textured):
    rot = data.geom_xmat[geom].reshape(3,3)
    world = mesh.vertices @ rot.T + data.geom_xpos[geom]
    # 参考值在 MuJoCo 的坐标系中生成，独立于 glTF 的根节点和压缩矩阵。
    sample = np.unique(np.r_[np.argmin(world,axis=0), np.argmax(world,axis=0),
                             len(world)//3, (2*len(world))//3])
    return dict(node=node, owner=owner, bounds=[world.min(axis=0).tolist(),world.max(axis=0).tolist()],
                probes=world[sample].tolist(), textured=textured)


def inspect_glb(payload):
    magic, version, size, json_size, chunk_type = struct.unpack_from("<4sIII4s", payload)
    if (magic, version, size, chunk_type) != (b"glTF", 2, len(payload), b"JSON"):
        raise ValueError("Invalid GLB container")
    tree = json.loads(payload[20:20+json_size])
    bin_size, bin_kind = struct.unpack_from("<I4s", payload, 20+json_size)
    if bin_kind != b"BIN\0" or 28 + json_size + bin_size != size:
        raise ValueError("Invalid embedded binary chunk")
    blob = memoryview(payload)[28+json_size:]
    dimensions = []
    for image in tree.get("images", []):
        view = tree["bufferViews"][image["bufferView"]]
        begin = view.get("byteOffset", 0)
        with Image.open(BytesIO(blob[begin:begin+view["byteLength"]])) as img:
            if max(img.size) > MAX_TEXTURE_SIZE:
                raise ValueError(f"Oversize texture {img.size}")
            dimensions.append(list(img.size))
    if not dimensions or any('uri' in b for b in tree['buffers']):
        raise ValueError("Expected a self-contained textured GLB")
    return dimensions


def export_model(env, model, data, layout, output, packer=None):
    target = layout_path(output, layout["suite"], layout["task_prompt"]).with_suffix(".glb")
    target.parent.mkdir(parents=True, exist_ok=True)
    world = trimesh.Scene(base_frame="gltf_world")
    world.graph.update(frame_to="mujoco_world", frame_from=world.graph.base_frame, matrix=Z_UP_TO_Y_UP)
    owners = geom_owners(env, model)
    materials, images, checks = {}, {}, []
    types = Counter()
    robot_count = 0
    for geom, rgba in visible_geoms(model, data):
        owner = owners[geom]
        if owner == "@robot":
            robot_count += 1
            continue
        material, tex = surface(model, geom, rgba, images, materials)
        mesh = visual_mesh(model, geom, material, tex)
        pose = np.eye(4)
        pose[:3,:3] = data.geom_xmat[geom].reshape(3,3)
        pose[:3,3] = data.geom_xpos[geom]
        name = f"geom_{geom}"
        world.add_geometry(mesh, geom_name="visual_"+str(geom), node_name=name,
                           parent_node_name="mujoco_world", transform=pose,
                           metadata=dict(owner=owner, mujoco_geom=model.geom(geom).name or name))
        types[mujoco.mjtGeom(model.geom_type[geom]).name.removeprefix("mjGEOM_").lower()] += 1
        checks.append(reference_points(geom,data,mesh,name,owner,tex>=0))

    missing = {obj["name"] for obj in layout["objects"]} - {c["owner"] for c in checks}
    if missing or not robot_count or "@arena" not in {c['owner'] for c in checks}:
        raise ValueError(f"Visual inventory incomplete: missing objects {sorted(missing)}, excluded arm {robot_count}")
    tool = str(packer or os.environ.get("GLTFPACK") or DEFAULT_PACKER)
    # 保留命名节点和三角网格。压缩结果和测量记录完整后才替换当前文件。
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".glb-") as temp:
        raw, packed = Path(temp)/"raw.glb", Path(temp)/"packed.glb"
        raw.write_bytes(trimesh.exchange.gltf.export_glb(world, include_normals=True))
        subprocess.run([tool,"-i",str(raw),"-o",str(packed),"-cc","-kn","-km","-ke",
                        "-vp","16","-vt","16","-vn","12"], check=True)
        payload = packed.read_bytes()
        dimensions = inspect_glb(payload)
        digest = sha256(payload).hexdigest()
        references = dict(sha256=digest, source_sha256=layout["source"]["state_sha256"], geoms=checks)
        validation_dir = target.parent / ".checks"
        validation_dir.mkdir(exist_ok=True)
        reference = Path(temp)/"reference.json"
        reference.write_text(json.dumps(references, separators=(',',':'), allow_nan=False), encoding="utf-8")
        os.replace(reference, validation_dir/(target.stem + ".json"))
        os.replace(packed,target)
    return dict(sha256=digest, bytes=len(payload), texture_count=len(dimensions),
                max_texture_px=max(max(size) for size in dimensions), visual_geoms=len(checks), geom_types=dict(types),
                excluded_robot_visuals=robot_count, axes="gltf_y_up", encoding="EXT_meshopt_compression")
