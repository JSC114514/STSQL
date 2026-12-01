"""Export per-task LIBERO reference layouts. Import the simulator only in the offline worker."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import resource
import time
import sys
import tempfile
import traceback

from .scenes import layout_path, load_layout, task_id

ROOT = Path(__file__).resolve().parents[1]


def geom_bounds(model, data, index):
    """Geometry bounds in world xyz, including mesh orientation and articulated child bodies."""
    import mujoco
    import numpy as np

    kind = mujoco.mjtGeom
    shape = model.geom_type[index]
    center = data.geom_xpos[index]
    rotation = data.geom_xmat[index].reshape(3, 3)
    radius, half_length, _ = size = model.geom_size[index]
    if shape == kind.mjGEOM_MESH:
        mesh = model.geom_dataid[index]
        first = model.mesh_vertadr[mesh]
        vertices = model.mesh_vert[first:first + model.mesh_vertnum[mesh]]
        world = vertices @ rotation.T + center
        return world.min(axis=0), world.max(axis=0)
    if shape == kind.mjGEOM_BOX:
        extent = abs(rotation) @ size
    elif shape == kind.mjGEOM_SPHERE:
        extent = np.full(3, radius)
    elif shape == kind.mjGEOM_ELLIPSOID:
        extent = np.sqrt(((rotation * size) ** 2).sum(axis=1))
    elif shape in (kind.mjGEOM_CYLINDER, kind.mjGEOM_CAPSULE):
        axis = abs(rotation[:, 2])
        cap = radius if shape == kind.mjGEOM_CAPSULE else radius * np.sqrt(np.maximum(0, 1 - axis**2))
        extent = axis * half_length + cap
    else:
        raise ValueError(f"Unsupported object geometry {shape}")
    return center - extent, center + extent


def body_geoms(model, root_body):
    import mujoco
    import numpy as np

    body = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, root_body)
    if body < 1:
        raise ValueError(f"Missing object body {root_body!r}")
    # MuJoCo assigns parents lower indices than their descendants.
    included = {body}
    for child in range(body + 1, model.nbody):
        if model.body_parentid[child] in included:
            included.add(child)
    ids = np.flatnonzero(np.isin(model.geom_bodyid, list(included)))
    collision = [i for i in ids if model.geom_contype[i] or model.geom_conaffinity[i]]
    return collision or list(ids)


def support_height(env, model, data):
    import mujoco

    site = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SITE, "table_top")
    if site >= 0:
        return float(data.site_xpos[site, 2]), "site:table_top"
    workspace = env.workspace_name
    if workspace == "floor":
        floor = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, "floor")
        if floor < 0:
            raise ValueError("Missing support plane")
        return float(data.geom_xpos[floor, 2]), "geom:floor"
    # Mesh tables may have no table_top site. Use the widest horizontal collision slab.
    candidates = []
    for i in body_geoms(model, workspace):
        if model.geom_type[i] != mujoco.mjtGeom.mjGEOM_BOX:
            continue
        lo, hi = geom_bounds(model, data, i)
        dx, dy, dz = hi - lo
        if dz < min(dx, dy) / 2:
            candidates.append((dx * dy, float(hi[2]), int(i)))
    if not candidates:
        raise ValueError(f"No measured support surface for {workspace!r}")
    _, top, geom = max(candidates)
    return top, f"collision slab:{workspace}/{geom}"


def extract_scene(suite, prompt, state_index, directory, layouts_only):
    import numpy as np
    from libero.libero import benchmark
    from libero.libero.envs.env_wrapper import ControlEnv

    catalog = benchmark.get_benchmark_dict()["libero_" + suite]()
    matches = [i for i in range(catalog.n_tasks) if catalog.get_task(i).language == prompt]
    if len(matches) != 1:
        raise ValueError(f"Expected one benchmark task for {prompt!r}, found {matches}")
    index, = matches
    task = catalog.get_task(index)
    states = catalog.get_task_init_states(index)
    if not 0 <= state_index < len(states):
        raise ValueError("Initial-state index is outside the recorded bank")
    vector = np.asarray(states[state_index], dtype=float)
    env = ControlEnv(bddl_file_name=catalog.get_task_bddl_file_path(index),
                     has_renderer=False, has_offscreen_renderer=False,
                     use_camera_obs=False, hard_reset=False)
    try:
        # ControlEnv has constructed the model. Restore the bank state and update transforms only.
        model, data = env.sim.model._model, env.sim.data._data
        if vector.size != 1 + model.nq + model.nv:
            raise ValueError("Initial-state dimensions do not match the compiled model")
        env.set_state(vector)
        env.sim.forward()
        if not np.array_equal(data.qpos, vector[1:1 + model.nq]):
            raise RuntimeError("The requested qpos was not restored")
        table_z, support = support_height(env.env, model, data)
        objects = []
        for group, entries in [("object", env.env.objects_dict), ("fixture", env.env.fixtures_dict)]:
            for name, item in sorted(entries.items()):
                if name == env.env.workspace_name:
                    continue
                ids = body_geoms(model, item.root_body)
                boxes = [geom_bounds(model, data, i) for i in ids]
                lo = np.min([box[0] for box in boxes], axis=0)
                hi = np.max([box[1] for box in boxes], axis=0)
                if not np.isfinite([lo, hi]).all() or (hi <= lo).any():
                    raise ValueError(f"Invalid geometry bounds for {name}")
                objects.append(dict(name=name, kind=group, center=((lo + hi) / 2).tolist(),
                                    size=(hi - lo).tolist(), geom_count=len(ids)))
        if not objects or not np.isfinite(table_z):
            raise ValueError("Empty or invalid scene")
        layout = dict(suite=suite, task_prompt=prompt, task_id=task_id(prompt),
                      available=True, table_z=table_z, objects=objects, units="m", frame="mujoco_world_z_up",
                    source=dict(kind="task_reference", task_name=task.name, libero_task_index=index,
                                initial_state_file=task.init_states_file, initial_state_index=state_index,
                                state_sha256=hashlib.sha256(vector.astype("<f8").tobytes()).hexdigest(),
                                support=support, bounds="world_aabb_of_body_geometries"))
        if not layouts_only:
            try:
                from .visual_model import export_model
                layout["model"] = export_model(env.env, model, data, layout, directory)
            except Exception:
                # 模型失败时继续发布正确的包围盒，旧版本 GLB 不会被关联到新 JSON。
                traceback.print_exc()
        return layout
    finally:
        env.close()


def save_layout(path, layout):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as temp:
        try:
            json.dump(layout, temp, ensure_ascii=False, indent=2, allow_nan=False)
            temp.write("\n")
            temp.flush()
            os.replace(temp.name, path)
        finally:
            Path(temp.name).unlink(missing_ok=True)


def cpu_seconds():
    return sum(t.ru_utime + t.ru_stime for t in (
        resource.getrusage(resource.RUSAGE_SELF), resource.getrusage(resource.RUSAGE_CHILDREN)))


def worker(tasks, directory, state_index, layouts_only, missing_only):
    failures = 0
    for suite, prompt in tasks:
        target = layout_path(directory, suite, prompt)
        previous = load_layout(directory, suite, prompt)
        same_state = previous.get("source", {}).get("initial_state_index") == state_index
        if missing_only and same_state and previous.get("model"):
            glb = target.with_suffix(".glb")
            check = target.parent / ".checks" / target.name
            if glb.is_file() and check.is_file() and sha256_file(glb) == previous["model"]["sha256"]:
                print("Reuse", suite, prompt, previous["model"]["sha256"], flush=True)
                continue
        start, cpu = time.perf_counter(), cpu_seconds()
        try:
            layout = extract_scene(suite, prompt, state_index, directory, layouts_only)
        except Exception:
            traceback.print_exc()
            # 同一参考初态的已验证 JSON 仍可支持回退。
            layout = previous if same_state else dict(suite=suite, task_prompt=prompt, task_id=task_id(prompt),
                                                     available=False, table_z=None, objects=[])
            layout.pop("model", None)
        layout["schema_version"] = 2
        model = layout.get("model")
        if model:
            model.update(export_wall_s=time.perf_counter()-start, export_cpu_s=cpu_seconds()-cpu)
        if not layout["available"] or (not layouts_only and not model):
            failures += 1
        save_layout(target, layout)
        print(suite, prompt, len(layout["objects"]), model or "layout only", flush=True)
    return 1 if failures else 0


def sha256_file(path):
    with path.open("rb") as stream:
        return hashlib.sha256(stream.read()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=os.environ.get("SAFETRAJ_DB", ROOT / "data/safetraj.duckdb"))
    parser.add_argument("--scene-dir", type=Path, default=os.environ.get("SAFETRAJ_SCENES_DIR"))
    parser.add_argument("--libero-python", default=os.environ.get("LIBERO_PYTHON", sys.executable))
    parser.add_argument("--state-index", type=int, default=0)
    parser.add_argument("--layouts-only", action="store_true", help="Export JSON without visual models")
    parser.add_argument("--missing-only", action="store_true", help="Reuse validated GLBs at the same state index")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    directory = (args.scene_dir or args.db.absolute().parent / "scenes").resolve()
    if args.worker:
        return worker(json.load(sys.stdin), directory, args.state_index, args.layouts_only, args.missing_only)
    import duckdb
    with duckdb.connect(str(args.db), read_only=True) as conn:
        tasks = conn.execute("SELECT DISTINCT suite, task_prompt FROM episodes ORDER BY 1, 2").fetchall()
    # 仿真器与 Web 服务可用不同 Python 环境，线上请求只读 JSON。
    command = [args.libero_python, "-m", "safetraj.export_scenes", "--worker",
               "--scene-dir", str(directory), "--state-index", str(args.state_index)]
    if args.layouts_only:
        command.append("--layouts-only")
    if args.missing_only:
        command.append("--missing-only")
    env = dict(os.environ, CUDA_VISIBLE_DEVICES="", LIBGL_ALWAYS_SOFTWARE="1",
               MUJOCO_GL="glx", PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run(command, cwd=ROOT, env=env, input=json.dumps(tasks), text=True).returncode


if __name__ == "__main__":
    sys.exit(main())
