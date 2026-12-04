"""Serve the policy workbench, recorded evidence and review manifests."""
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path, PurePosixPath
from typing import Annotated, Literal
from urllib.parse import quote

import duckdb
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from . import curation
from .catalog import dataset, dataset_list, task_record
from .release_io import safe_name
from .engine import (
    Rule, export_manifest, golden_presets, metadata, query, reference_paths,
    resolve_task, run_query, task_statistics,
)
from .query_model import PolicyQuery
from .scenes import layout_path, load_layout, task_id as scene_id


ROOT = Path(__file__).resolve().parents[1]


def project_path(variable, default):
    return ROOT / Path(os.environ.get(variable, default)).expanduser()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


DATA_DIR = project_path("SAFETRAJ_DATA_DIR", "data")
CATALOG_ENTRY = project_path("SAFETRAJ_DB", DATA_DIR / "current" / "safetraj.duckdb")
# 一次服务进程固定一个已发布版本，换版后旧请求继续使用同版数据库及媒体。
DB_PATH = CATALOG_ENTRY.resolve()
_release_scenes = DB_PATH.parent / "scenes"
SCENE_DIR = project_path("SAFETRAJ_SCENES_DIR",
                                _release_scenes if _release_scenes.is_dir() else CATALOG_ENTRY.parent / "scenes").resolve()
_release_media = DB_PATH.parent / "media"
MEDIA_DIR = project_path("SAFETRAJ_MEDIA_DIR",
                                _release_media if _release_media.is_dir() else DB_PATH.parent / "videos").resolve()
LEDGER_PATH = project_path("SAFETRAJ_CURATION_DB", ROOT / "var/curation.sqlite3").resolve()


@asynccontextmanager
async def lifespan(application):
    cpus = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1
    conn = duckdb.connect(str(DB_PATH), read_only=True, config={"threads": max(1, min(4, cpus))})
    try:
        application.state.database = conn
        application.state.supports_policy_queries = bool(conn.execute("""
            SELECT count(*) FROM information_schema.tables WHERE table_schema='main' AND table_name='dataset_info'
        """).fetchone()[0])
        application.state.robot = None
        report_file = DB_PATH.parent / "build_report.json"
        if report_file.is_file():
            report = read_json(report_file)
            robot = report.get("robot")
            application.state.robot_dataset_id = report.get("robot_dataset_id")
            if robot:
                application.state.robot = robot
                application.state.base_poses = read_json(DB_PATH.parent/robot["kinematics"]["path"])["tasks"]
        if application.state.supports_policy_queries:
            application.state.source_dataset = curation.source_dataset(conn)
            curation.initialize(LEDGER_PATH)
        yield
    finally:
        conn.close()


app = FastAPI(title="SafeTraj-SQL", description="Policy-Defined Compliance for archived robot demonstrations.", lifespan=lifespan)
app.mount("/media", StaticFiles(directory=MEDIA_DIR, check_dir=False), name="media")


def database(request: Request):
    cursor = request.app.state.database.cursor()
    try:
        yield cursor
    finally:
        cursor.close()


def production(request: Request, conn=Depends(database)):
    if not request.app.state.supports_policy_queries:
        raise HTTPException(409, "This endpoint requires a catalog with policy query support.")
    return conn


def _checked(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/api/meta")
def get_meta(request: Request, conn=Depends(database), dataset_id: str | None=None):
    ds = _checked(dataset,conn,dataset_id)
    result = metadata(conn, ds.id)
    for scene in result["scenes"]:
        scene.setdefault("task_id", scene_id(scene["task_prompt"]))
    result.update(dataset_id=ds.id,datasets=[d.record for d in dataset_list(conn)],
                  supports_policy_queries=request.app.state.supports_policy_queries)
    if result["supports_policy_queries"]:
        result["source_dataset"] = curation.source_dataset(conn,ds.id)
        result["dataset_capabilities"] = ds.signals(conn)
        presets = get_presets(conn,ds.id)
        result["golden_presets"] = presets["presets"]
        result["default_golden_task"] = presets["default_task"]
        if result["preset"]:
            result["preset"]["rule"]["use_pruning"] = False
            has_media, = conn.execute(f"SELECT has_video FROM episodes WHERE {ds.predicate()} AND episode_id=?",
                                      ds.args+[result["preset"]["episode_id"]]).fetchone()
            if not has_media:
                result["preset"]["episode_id"] = None
    return result


@app.get("/api/presets")
def get_presets(conn=Depends(production), dataset_id: str | None=None):
    presets = _checked(golden_presets,conn,dataset_id)
    primary = {k:presets[0][k] for k in ("suite","task_id")} if presets else None
    return {"presets":presets,"default_task":primary}


@app.get("/api/tasks/{suite}/{task_id}/statistics")
def statistics(suite: str, task_id: str, conn=Depends(production), dataset_id: str | None=None):
    return _checked(task_statistics, conn, suite, task_id, dataset_id)


@app.get("/api/tasks/{suite}/{task_id}/references")
def references(suite: str, task_id: str, exclude_episode_id: str | None = None,
               limit: int = Query(8, ge=0, le=8), conn=Depends(production), dataset_id: str | None=None):
    result = _checked(reference_paths, conn, suite, task_id, exclude_episode_id=exclude_episode_id, limit=limit, dataset_id=dataset_id)
    return {"references": result} if isinstance(result, list) else result


def scene_resource(conn, suite, task_id, dataset_id=None):
    ds = _checked(dataset,conn,dataset_id)
    if ds.modern:
        task = _checked(task_record,conn,ds,suite,task_id)
        canonical = task["task_id"]
        empty = dict(dataset_id=ds.id,suite=suite,task_id=canonical,task_prompt=task["task_prompt"],
                     available=False,table_z=task["table_z"],objects=[],glb_url=None)
        if not ds.record["has_scene_glb"] or not task["scene_path"]:
            return empty, None
        relative = PurePosixPath(safe_name(task["scene_path"]))
        if len(relative.parts)<2 or relative.parts[0]!="scenes":
            raise HTTPException(500,"Invalid catalogue scene reference")
        entry = SCENE_DIR.joinpath(*relative.parts[1:]).resolve()
        if not entry.is_relative_to(SCENE_DIR) or not entry.is_file():
            return empty, None
        layout = read_json(entry)
        if layout.get("task_id") != canonical or layout.get("suite") != suite:
            return empty, None
        layout["dataset_id"] = ds.id
        path = entry.with_suffix(".glb")
    else:
        rows = conn.execute("SELECT DISTINCT task_prompt FROM episodes WHERE suite=?", [suite]).fetchall()
        prompts = [p for (p,) in rows if scene_id(p)==task_id or (len(task_id)==8 and scene_id(p).startswith(task_id))]
        if len(prompts)!=1:
            raise HTTPException(404,"Unknown or ambiguous scene in this catalog.")
        prompt = prompts[0]
        canonical = scene_id(prompt)
        layout = load_layout(SCENE_DIR,suite,prompt)
        path = layout_path(SCENE_DIR,suite,prompt).with_suffix(".glb")
    info = layout.get("model") or {}
    try:
        present = path.stat().st_size == info.get("bytes") and bool(info.get("sha256"))
    except OSError:
        present = False
    layout["glb_url"] = f"/api/scene/{suite}/{canonical}/model.glb?v={info['sha256']}" if present else None
    if present and ds.modern:
        layout["glb_url"] += "&dataset_id=" + quote(ds.id,safe="")
    return layout, path


@app.get("/api/scene/{suite}/{task_id}")
def get_scene(suite: str, task_id: str, request: Request, conn=Depends(database), dataset_id: str | None=None):
    layout, _ = scene_resource(conn, suite, task_id, dataset_id)
    robot=request.app.state.robot
    owner = getattr(request.app.state, "robot_dataset_id", None)
    pose = None
    if robot and layout.get("available") and (owner is None or owner == layout.get("dataset_id")):
        pose = request.app.state.base_poses.get(suite+"/"+layout["task_id"])
    base = pose["world_from_base"] if pose else None
    if robot and layout.get("dataset_id") == "fmb":
        # FMB records Cartesian poses in the Franka base frame. Its board and tools have no scene calibration.
        base = [1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1]
    if base:
        layout["robot"]={"model_url":"/api/robot/panda.glb?v="+robot["model"]["sha256"],
                         "kinematics_url":"/api/robot/kinematics?v="+robot["kinematics"]["sha256"],
                         "base_origin":[base[3],base[7],base[11]], "world_from_base":base,
                         "metric_fingers":layout.get("dataset_id") != "fmb"}
    return JSONResponse(layout, headers={"Cache-Control": "no-cache"})


def robot_asset(request,kind,version,mime):
    robot=request.app.state.robot
    if not robot or (version and version!=robot[kind]["sha256"]):
        raise HTTPException(404,"Robot asset unavailable for this release")
    record=robot[kind]
    tag='"'+record["sha256"]+'"'
    headers={"ETag":tag,"Cache-Control":"public, max-age=31536000, immutable" if version else "no-cache"}
    if any(t.strip() in ("*",tag) for t in request.headers.get("if-none-match","").split(",")):
        return Response(status_code=304,headers=headers)
    return FileResponse(DB_PATH.parent/record["path"],media_type=mime,headers=headers)


@app.api_route("/api/robot/panda.glb",methods=["GET","HEAD"])
def panda_model(request: Request,v: str | None=None):
    return robot_asset(request,"model",v,"model/gltf-binary")


@app.api_route("/api/robot/kinematics",methods=["GET","HEAD"])
def panda_kinematics(request: Request,v: str | None=None):
    return robot_asset(request,"kinematics",v,"application/json")


@app.api_route("/api/scene/{suite}/{task_id}/model.glb", methods=["GET", "HEAD"])
def scene_model(suite: str, task_id: str, request: Request, v: str | None = None, conn=Depends(database), dataset_id: str | None=None):
    layout, path = scene_resource(conn, suite, task_id, dataset_id)
    if not layout["glb_url"]:
        raise HTTPException(404, "Visual model unavailable.", headers={"Cache-Control": "no-store"})
    digest = layout["model"]["sha256"]
    if v is not None and v != digest:
        raise HTTPException(404, "Model version has changed.", headers={"Cache-Control": "no-store"})
    tag = f'"{digest}"'
    headers = {"ETag": tag, "Cache-Control": "public, max-age=31536000, immutable" if v else "public, no-cache"}
    tags = (s.strip().removeprefix("W/") for s in request.headers.get("if-none-match", "").split(","))
    if any(s in ("*", tag) for s in tags):
        return Response(status_code=304, headers=headers)
    return FileResponse(path, media_type="model/gltf-binary", headers=headers)


def policy_from_legacy(rule, task_id=None):
    keys = ("x_min", "x_max", "y_min", "y_max", "z_min", "z_max")
    return PolicyQuery.model_validate({
        "dataset_id":rule.dataset_id, "suite": rule.suite, "task_id": task_id or scene_id(rule.task_prompt),
        "strategy": "summary_pruned" if rule.use_pruning else "full_scan",
        "zones": [{"zone_id": "legacy-box", "name": "V1 displacement zone", "enabled": True,
                   "type": "speed_zone", "bounds": dict(zip(keys, rule.zone)), "max_disp": rule.min_step_disp}],
    })


def legacy_response(conn, rule):
    # 旧客户端的谓词是“框内且本步位移超阈值”，等价于单个限速区。
    ds = _checked(dataset,conn,rule.dataset_id)
    tasks = conn.execute(f"SELECT task_id FROM tasks WHERE {ds.predicate()} AND suite=? AND task_prompt=?",
                         ds.args+[rule.suite,rule.task_prompt]).fetchall()
    if len(tasks)!=1:
        raise HTTPException(422,"Supply a unique task_id for this task prompt")
    effective = policy_from_legacy(rule,tasks[0][0])
    result = _checked(run_query, conn, effective)
    funnel = result["funnel"]
    hits = []
    for row in result["partitions"]["violating"]:
        hits.append({"episode_id": row["episode_id"], "suite": row["suite"], "task_prompt": row["task_prompt"],
                     "num_frames": row["num_frames"], "has_video": row["has_video"], "hit_frames": row["hit_frames"],
                     "intervals": [[i["start_step"], i["end_step"]] for i in row["intervals"]]})
    eligible = funnel["E_elig"]
    candidates = funnel["C"] if rule.use_pruning else eligible
    return {
        "safety_sql": result["safety_sql"], "query_ms": result["query_meta"]["sql_ms"],
        "eligible_episodes": eligible, "candidate_episodes": candidates, "hit_episodes": len(hits),
        "pruned_ratio": 1 - candidates / eligible if eligible else None, "hits": hits,
        "policy_rule": effective.model_dump(mode="json"), "rule_version_hash": result["query_meta"]["rule_version_hash"],
    }


@app.post("/api/query")
def post_query(rule: PolicyQuery | Rule, request: Request, conn=Depends(database)):
    """Return clause evidence and the Review H, Unknown U and Pass S queues for the selected policy."""
    if isinstance(rule, PolicyQuery):
        if not request.app.state.supports_policy_queries:
            raise HTTPException(409, "Build a catalog with policy query support to query by task ID.")
        return _checked(run_query, conn, rule)
    if request.app.state.supports_policy_queries and rule.task_prompt is not None:
        return legacy_response(conn, rule)
    return _checked(query,conn,rule)


@app.get("/api/episode/{episode_id:path}")
def get_episode(episode_id: str, request: Request, conn=Depends(database), dataset_id: str | None=None):
    ds = _checked(dataset,conn,dataset_id)
    if ds.modern and dataset_id is None:
        owners = conn.execute("SELECT dataset_id FROM episodes WHERE episode_id=?", [episode_id]).fetchall()
        if len(owners)>1:
            raise HTTPException(422,"Specify dataset_id for this shared episode ID")
        if owners:
            ds = _checked(dataset,conn,owners[0][0])
    identity = ",source_key,task_id" if ds.modern else ""
    meta = conn.execute(f"""SELECT episode_id,suite,task_prompt,num_frames,has_video,video_path,time_base_note
        {identity} FROM episodes WHERE {ds.predicate()} AND episode_id=?""", ds.args+[episode_id]).fetchone()
    if meta is None:
        raise HTTPException(404,"Episode not found.")
    fields=("step","ee_x","ee_y","ee_z","step_disp","jerk_step","gripper_width","finger_l","finger_r")
    columns="f.step,f.ee_x,f.ee_y,f.ee_z,f.step_disp,f.jerk_step,f.gripper_open,f.finger_l,f.finger_r"
    if ds.modern:
        fields+=("joint_angles","contact_force","force_xyz","torque_xyz","gripper_state","gripper_open")
        columns=columns.replace("f.gripper_open","f.gripper_width")
        rows=conn.execute(f"""SELECT {columns},f.joint_angles,f.contact_force,f.force_xyz,f.torque_xyz,f.gripper_state,f.gripper_open
                    FROM frames f WHERE {ds.predicate("f.")} AND f.episode_id=? ORDER BY f.step""",ds.args+[episode_id]).fetchall()
    elif request.app.state.robot:
        q=", ".join(f"coalesce(o.q{i},j.q{i})/10000.0" for i in range(1,8))
        rows=conn.execute(f"""SELECT {columns},[{q}] FROM episodes e JOIN frames f USING(episode_id)
                JOIN frame_joints j ON j.eid=e.eid AND j.step=f.step
                LEFT JOIN frame_joint_overflow o ON o.eid=j.eid AND o.step=j.step
                WHERE e.episode_id=? ORDER BY f.step""",[episode_id]).fetchall()
        fields+=("joint_angles",)
    else:
        rows=conn.execute(f"SELECT {columns} FROM frames f WHERE episode_id=? ORDER BY f.step",[episode_id]).fetchall()
    video_url = None
    if meta[4] and meta[5]:
        parts = PurePosixPath(meta[5]).parts
        if len(parts) != 2 or parts[0] not in {"media", "videos"} or parts[1] in {"", ".", ".."}:
            raise HTTPException(500, "Invalid video reference in the published catalog.")
        video_url = "/media/" + quote(parts[1], safe="")
    return dict(dataset_id=ds.id, episode_id=meta[0], source_key=meta[7] if ds.modern else meta[0], suite=meta[1], task_prompt=meta[2], num_frames=meta[3],
                task_id=meta[8] if ds.modern else scene_id(meta[2]), has_video=meta[4], video_url=video_url, video_fps=ds.record["default_fps"], time_base_note=meta[6],
                frames=[dict(zip(fields,row,strict=True)) for row in rows])


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")


CollectionName = Annotated[str, Field(min_length=1, max_length=96, pattern=r"^[A-Za-z0-9_.-]+$")]


class ReviewRequest(Payload):
    rule: PolicyQuery
    collection: CollectionName = "default"
    expected_rule_version_hash: str | None = Field(default=None, pattern="^[0-9a-f]{64}$")
    expected_inventory_sha256: str | None = Field(default=None, pattern="^[0-9a-f]{64}$")


class Decision(Payload):
    episode_id: str = Field(min_length=1, max_length=1000)
    human_decision: Literal["keep", "exclude", "pending"]
    note: str = Field(default="", max_length=2000)


class DecideRequest(ReviewRequest):
    decisions: list[Decision] = Field(min_length=1, max_length=2000)


class ExportRequest(Payload):
    rule: Rule
    keep: list[str] = Field(default_factory=list)
    exclude: list[str] = Field(default_factory=list)


def effective_query(conn, payload, dataset):
    if (payload.expected_inventory_sha256 is not None
            and payload.expected_inventory_sha256 != dataset["inventory_sha256"]):
        raise HTTPException(409, "The data publication changed. Refresh before reviewing.")
    result = _checked(run_query, conn, payload.rule)
    if (payload.expected_rule_version_hash is not None
            and payload.expected_rule_version_hash != result["query_meta"]["rule_version_hash"]):
        raise HTTPException(409, "Rule hash has changed. Refresh the query before reviewing.")
    return result


@app.post("/api/curation/decisions")
def post_decisions(payload: DecideRequest, request: Request, conn=Depends(production)):
    source = _checked(curation.source_dataset,conn,payload.rule.dataset_id)
    result = effective_query(conn, payload, source)
    return _checked(curation.apply_decisions, LEDGER_PATH, source, payload.collection,
                    result, [d.model_dump() for d in payload.decisions])


@app.post("/api/curation/adopt")
def adopt(payload: ReviewRequest, request: Request, conn=Depends(production)):
    source = _checked(curation.source_dataset,conn,payload.rule.dataset_id)
    result = effective_query(conn, payload, source)
    return _checked(curation.apply_decisions, LEDGER_PATH, source, payload.collection, result)


@app.get("/api/curation/decisions")
def get_decisions(suite: str, task_id: str, request: Request,
                  collection: CollectionName = "default", conn=Depends(production), dataset_id: str | None=None):
    task = _checked(resolve_task, conn, suite, task_id, dataset_id)
    stock = curation.ledger_inventory(_checked(curation.source_dataset,conn,dataset_id))
    return curation.saved_decisions(LEDGER_PATH, stock, collection, suite, task["task_id"])


@app.get("/api/curation/history")
def decision_history(suite: str, task_id: str, episode_id: str, request: Request,
                     collection: CollectionName = "default", conn=Depends(production), dataset_id: str | None=None):
    task = _checked(resolve_task, conn, suite, task_id, dataset_id)
    stock = curation.ledger_inventory(_checked(curation.source_dataset,conn,dataset_id))
    return curation.history(LEDGER_PATH, stock, collection, suite, task["task_id"], episode_id)


def download(payload):
    return JSONResponse(payload, headers={"Content-Disposition": 'attachment; filename="safetraj-cleaning-manifest.json"',
                                          "Cache-Control": "no-store"})


@app.post("/api/curation/export")
def export_review(payload: ReviewRequest, request: Request, conn=Depends(production)):
    source = _checked(curation.source_dataset,conn,payload.rule.dataset_id)
    result = effective_query(conn, payload, source)
    return download(curation.manifest(LEDGER_PATH, source, payload.collection, result))


@app.post("/api/export")
def export(payload: ReviewRequest | ExportRequest, request: Request, conn=Depends(database)):
    if isinstance(payload, ReviewRequest):
        if not request.app.state.supports_policy_queries:
            raise HTTPException(409, "This catalog does not support bound review manifests.")
        return export_review(payload, request, conn)
    if request.app.state.supports_policy_queries:
        raise HTTPException(409, "Use a task-scoped rule and collection. Submit bound decisions before exporting.")
    return download(_checked(export_manifest, conn, payload.rule, payload.keep, payload.exclude))


dist = project_path("SAFETRAJ_FRONTEND_DIST", ROOT / "frontend/dist").resolve()
if dist.is_dir():
    # 最后挂载根路径，确保 API 和媒体路由优先匹配。
    app.mount("/", StaticFiles(directory=dist, html=True), name="workbench")
