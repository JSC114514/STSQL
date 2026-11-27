# SafeTraj-SQL

SafeTraj-SQL is a CPU-only workbench for reviewing robot demonstrations, prepared for the DASFAA 2027 Demo Track. Select a LIBERO task, draw a region on the tabletop, and set a minimum end-effector displacement. The workbench finds the steps where **both conditions hold**, links each interval to synchronized front and wrist video, and exports the reviewer's keep/exclude decisions as JSON. A match records a violation of the selected rule. Its physical significance depends on the task.

## Run the eight-episode demo

Use Linux with Bash, Python 3.12 with `venv`, and Node.js 22 with npm on `PATH`. The encoder uses FFmpeg with libx264. It looks for `FFMPEG` or a system `ffmpeg`, then falls back to the binary supplied by the Python dependency `imageio-ffmpeg`. The first installation downloads dependencies. Once the database, videos and frontend are built, the demo runs locally.

Obtain the four suites in the [OpenVLA modified LIBERO RLDS dataset](https://huggingface.co/datasets/openvla/modified_libero_rlds). Choose the **parent directory** containing `libero_spatial_no_noops/`, `libero_object_no_noops/`, `libero_goal_no_noops/`, and `libero_10_no_noops/`. Each suite must contain its original `1.0.0/` TFRecord shards. Run these commands from the repository root.

```bash
bash scripts/bootstrap.sh
.venv/bin/python -m safetraj.ingest --rlds-dir "/path/to/modified_libero_rlds" --per-suite 2
./start.sh
```

Open [the workbench](http://127.0.0.1:8000/) in a browser with H.264 support. The importer takes the first two episodes in shard/record order from each suite, writes the DuckDB catalog and eight 20 fps MP4s under `data/`, and records per-episode encoding time and file sizes in `data/calibration.json`.

### Try the reference query

1. Click **一键加载 Spatial 经典案例** to load the task of moving the black bowl beside the cookie box onto the plate. The preset uses closed world-coordinate bounds of x ∈ [−0.25, 0.05], y ∈ [−0.15, 0.15] and z ∈ [0.85, 1.10] metres, with displacement strictly greater than 0.010 metres per recorded step.
2. Toggle **两阶段剪枝** to switch between a direct frame scan and a plan that first filters episodes by bounding box and maximum displacement. Both plans apply the same predicate to individual steps. For record 0 of the first Spatial shard, they return one interval, **steps 20–26 inclusive**. Click it to seek to 1.00 seconds.
3. Click **标记排除**, then **导出 JSON 清单**. For the eight-episode demo the manifest has one excluded episode and seven remaining. It records the rule, evidence intervals and explicit decisions using stable source IDs. Source demonstrations stay intact.

With the service running, verify the reference case, query-plan equivalence, video files and export in a second terminal at the repository root.

```bash
.venv/bin/python scripts/selfcheck.py --url http://127.0.0.1:8000 --calibration
```

## Data and service options

- Set `SAFETRAJ_RLDS_DIR` to reuse the dataset path. An explicit `--rlds-dir` (also accepted as `--source-root`) takes precedence.
- Use `--per-suite 75` for 300 episodes, or `--all --video-per-suite 75` to import all numerical records and encode up to 75 videos per suite.
- To import into another directory, pass `--data-dir DIR` and set `SAFETRAJ_DB=DIR/safetraj.duckdb` when starting the service and running checks. Restart the service after publishing a new catalog.
- `PORT=8001 ./start.sh` changes the API and production UI port. `./start.sh --dev` starts the API and the Vite development server (UI on port 5173 by default).

## Repository layout

| Path | Contents |
| --- | --- |
| `safetraj/rlds.py`, `safetraj/ingest.py` | Read-only RLDS reader, motion measures, dual-view video encoding and catalog creation |
| `safetraj/engine.py`, `safetraj/api.py` | DuckDB query plans, interval grouping, FastAPI endpoints and cleaning manifests |
| `frontend/src/` | React rule editor, playback, motion chart and review decisions |
| `start.sh`, `scripts/` | Launch and build scripts, API self-check, browser check and optional CPU Slurm template |
| `data/` (generated) | Local DuckDB catalog, videos and calibration report |

The project code is distributed under the [MIT License](LICENSE). The demonstration data is obtained separately from its upstream publisher.
