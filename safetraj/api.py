# HTTP 入口负责查询、回放和清单下载；同一服务还提供静态界面与视频。
"""FastAPI endpoints for scene selection, query evidence, playback and cleaning manifests."""
import os
from contextlib import asynccontextmanager
from pathlib import Path, PurePosixPath
from urllib.parse import quote

import duckdb
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .engine import Rule, export_manifest, metadata, query

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = Path(os.environ.get("SAFETRAJ_DB", ROOT / "data/safetraj.duckdb")).resolve()


@asynccontextmanager
async def lifespan(app):
    # 服务只读打开当前数据版本，DuckDB 线程数限制在进程可用 CPU 范围内。
    threads = max(1, min(4, len(os.sched_getaffinity(0))))
    database = duckdb.connect(str(DB_PATH), read_only=True, config={"threads": threads})
    app.state.database = database
    try:
        yield
    finally:
        database.close()


app = FastAPI(title="SafeTraj-SQL", lifespan=lifespan)
app.mount("/media", StaticFiles(directory=DB_PATH.parent / "videos", check_dir=False), name="media")


def database(request: Request):
    # 每个请求使用独立游标，结束时归还资源，主连接随服务关闭。
    cursor = request.app.state.database.cursor()
    try:
        yield cursor
    finally:
        cursor.close()


@app.get("/api/meta")
def get_meta(conn=Depends(database)):
    return metadata(conn)


@app.post("/api/query")
def post_query(rule: Rule, conn=Depends(database)):
    # Rule 已由 FastAPI 校验；两条执行路径使用相同的响应结构。
    return query(conn, rule)


@app.get("/api/episode/{episode_id:path}")
def get_episode(episode_id: str, conn=Depends(database)):
    # episode_id 包含分片及记录序号等路径段，用完整来源键取回视频和有序帧。
    meta = conn.execute("""
        SELECT episode_id, suite, task_prompt, num_frames, has_video, video_path, time_base_note
        FROM episodes WHERE episode_id = ?
    """, [episode_id]).fetchone()
    if meta is None:
        raise HTTPException(404, "Episode not found.")
    rows = conn.execute("""
        SELECT step, ee_x, ee_y, ee_z, step_disp
        FROM frames WHERE episode_id = ? ORDER BY step
    """, [episode_id]).fetchall()
    video_url = None
    if meta[4] and meta[5]:
        # 数据库存相对路径，API 返回浏览器可访问的 URL。
        media_path = PurePosixPath(meta[5]).relative_to("videos")
        video_url = "/media/" + quote(str(media_path), safe="/")
    return dict(episode_id=meta[0], suite=meta[1], task_prompt=meta[2], num_frames=meta[3],
                has_video=meta[4], video_url=video_url, video_fps=20, time_base_note=meta[6],
                frames=[dict(step=s, ee_x=x, ee_y=y, ee_z=z, step_disp=d) for s, x, y, z, d in rows])


class ExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rule: Rule
    keep: list[str] = Field(default_factory=list)
    exclude: list[str] = Field(default_factory=list)


@app.post("/api/export")
def export(payload: ExportRequest, conn=Depends(database)):
    try:
        # 人工决定绑定稳定轨迹键，清单同时记录当前规则以供复核。
        manifest = export_manifest(conn, payload.rule, payload.keep, payload.exclude)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return JSONResponse(manifest, headers={
        "Content-Disposition": 'attachment; filename="safetraj-cleaning-manifest.json"',
        "Cache-Control": "no-store",
    })


dist = ROOT / "frontend/dist"
# 最后挂载根路径，确保前面的 API 和媒体路由优先匹配。
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="workbench")
