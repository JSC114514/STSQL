# STSQL: Safety Auditing for an Embodied Trajectory Database

**English** · [简体中文](README_zh.md)

![Python 3.10–3.12](https://img.shields.io/badge/Python-3.10%E2%80%933.12-3776AB)
![DuckDB 1.4.3](https://img.shields.io/badge/DuckDB-1.4.3-444444)
[![MIT License](https://img.shields.io/badge/License-MIT-26734D)](LICENSE)

**Abstract.** Reliable embodied agents require clean training trajectories, yet existing archives mostly provide coarse task-success labels and inconsistent physical sensors.
We demonstrate STSQL, a DuckDB-backed relational system combining format adapters, a capability catalog, an end-to-end Strong Kleene three-valued query engine, and a review workbench.
We evaluate STSQL on 3,497 episodes and 611,653 steps from real-robot FMB recordings and simulated LIBERO demonstrations.
On LIBERO, the box-or-force rule confirms 879 of 1,693 episodes as hits from position alone, recovering 51.9% of the archive relative to blanket rejection.
Code and reproducible demo data: <https://github.com/JSC114514/SafeTraj-SQL>.

## Demo Video

The 4 min 41 s walkthrough follows one measured-force assembly and one missing-force trajectory.
The two editions share English narration. One has English and Chinese subtitles, and one has no subtitles.
The offline data bundle is available from [GitHub Releases](https://github.com/JSC114514/SafeTraj-SQL/releases/tag/demo-data-v3).

<!-- After uploading the video, replace VIDEO_TAG in this download link and make it visible:
     [Download the clean MP4](https://github.com/JSC114514/SafeTraj-SQL/releases/download/VIDEO_TAG/STSQL-demo-v8.6-no-subs.mp4).
     Drag STSQL-demo-v8.6-preview-720p.mp4 into the GitHub Markdown editor on the next line for inline playback. -->

## System Architecture

![STSQL storage, three-valued query engine and interactive workbench](assets/architecture.png)

| Module | Responsibility and source |
|---|---|
| Ingest | Normalize RLDS and LeRobot demonstrations into episodes and steps. [Adapters](safetraj/adapters/) |
| Storage & Catalog | Resolve task scopes and identify the channels recorded by each archive. [Catalog](safetraj/catalog.py) |
| 3VL Query Engine | Combine step predicates and aggregate their evidence into episode verdicts. [Rule engine](safetraj/rule_engine.py) |
| Audit & Export | Review video and sensor traces, record overrides, and export rule-bound decisions. [Workbench](frontend/src/) · [Curation](safetraj/curation.py) |

## Workbench Preview

| FMB · recorded contact force | LIBERO · missing contact force |
|:---:|:---:|
| [![Franka arm, two cameras and aligned force trace](assets/workbench_fmb.png)](assets/workbench_fmb.png) | [![Wine-bottle episode with baseline comparison and human override](assets/workbench_libero.png)](assets/workbench_libero.png) |
| Episode `000034` reaches 24.1 N inside the box at step 170. | Episode `01/21` retains its machine hit after a human Keep decision. |

## Quick Start

Use Python 3.10–3.12 and a browser with WebGL.
The launchers install the Python dependencies in a local virtual environment.
The checkout includes the compiled interface in `frontend/dist/`.

Clone the code and enter the checkout.

```sh
git clone https://github.com/JSC114514/SafeTraj-SQL.git
cd SafeTraj-SQL
```

**Linux or macOS** — download the data and open the workbench.

```sh
./start.sh --download-url https://github.com/JSC114514/SafeTraj-SQL/releases/download/demo-data-v3/safetraj-sql-demo-data-v3.zip --open
```

**Windows PowerShell** — from the same checkout.

```powershell
.\start.ps1 --download-url https://github.com/JSC114514/SafeTraj-SQL/releases/download/demo-data-v3/safetraj-sql-demo-data-v3.zip --open
```

**Offline ZIP** — install the dependencies before disconnecting.
Place the unopened bundle beside `run_demo.py` and use the prepared Python environment.

```sh
python -m pip install -r requirements-demo.txt
python run_demo.py --bundle safetraj-sql-demo-data-v3.zip --open
```

The default address is [http://127.0.0.1:8000](http://127.0.0.1:8000).
The workbench opens in English. Add `--lang zh` for Chinese or `--port 8010` to select another port.
Once the bundle is installed in `data/current/`, restart with `python run_demo.py --open` in the same environment.

## Guided Walkthrough & Archive

**1. FMB real-robot assembly.** Select **Real Force AND (FMB)** for board 1, object 3.
The end effector must enter the box and exceed 15 N at the same step.
Episode `000034` reaches 24.1 N at step 170. Episode `000025` peaks at 5.9 N inside the box and passes.
Raise the limit to 25 N to clear all 11 hits, then restore 15 N.
Open **SQL Inspector** to compare Full Scan and Summary Pruning on the same evidence intervals.

**2. LIBERO missing force.** Select **Missing AND (LIBERO)** for Wine Bottle on Rack.
Episode `01/21` enters the box at steps 128–131. Its missing force leaves the AND verdict U.
Episode `00/01` stays outside and passes. Change only AND to OR. The observed crossing now makes `01/21` H.
Across these 36 episodes, STSQL recovers 17 hits from Reject-All and blocks 19 unverified passes from the SQL WHERE complement.
Review both cameras, click **Keep**, and export the manifest. **KEEP / OVR** records the decision alongside H.

The archive contains **52 tasks, 3,497 episodes, 611,653 steps and 358 dual-view videos**.
LIBERO contributes 40 tasks, 1,693 episodes and 322 videos. FMB contributes 12 physical tasks, 1,804 episodes and 36 videos.

## Key Results

Each rule uses the first task-specific closed box and a force threshold of 15 N.
E counts eligible episodes. H/U/S count confirmed hits, unknowns, and passes under that rule.
The last two columns use all episodes in the named archive as the denominator.

| Archive and rule | E | H / U / S | WHERE leaks blocked | Verdicts recovered vs. Reject-All |
|---|---:|---:|---:|---:|
| FMB · Box AND Force | 1,804 | 275 / 0 / 1,529 | 0 (0.0%) | 0 (0.0%) |
| LIBERO · Box AND Force | 1,693 | 0 / 879 / 814 | 879 (51.9%) | 814 passes (48.1%) |
| LIBERO · Box OR Force | 1,693 | 879 / 814 / 0 | 814 (48.1%) | 879 hits (51.9%) |

Separate episode-level box and force checks flag 1,149 FMB episodes. Requiring both conditions at the same recorded step flags 275.
On FMB, 1,393 of 338,188 steps met both conditions, a **99.6% reduction** in candidate review frames.

- **Exactness & Alignment.** All 410 configurations matched across Full Scan, Summary Pruning and independent scalar verification, with zero symmetric difference. Maximum 3D scene alignment error was 0.08 mm.
- **Latency & Million-Step Scaling.** Full Scan SQL execution and fetch took 39.2 ms at p95 on the 36-episode LIBERO wine-bottle task and 36.7 ms on the 36-episode FMB assembly task. Pruned batch p95 was 106.1 ms over all 3,497 episodes. On a separate 10,000-episode, 1.62M-step workload, an in-database SEMI JOIN reduced median latency by 88.9% (675.9 → 75.3 ms).
- **Zero-Copy Curation.** JSON manifests occupied 28–131 kB, over 99.99% smaller than the 10.2 GB of referenced source shards, while preserving rule hashes, verdicts and human overrides.

Full experimental methodology, per-rule breakdowns, and scaling benchmarks are documented in [docs/evaluation.md](docs/evaluation.md).

## Repository Layout, License & Citation

| Path | Contents |
|---|---|
| `safetraj/` | Data adapters, embedded database queries, API and review ledger |
| `frontend/src/`, `frontend/dist/` | React workbench and prebuilt browser assets |
| `scripts/evaluation/` | Reproducible archive checks, frozen boxes and CPU benchmarks |
| `assets/`, `docs/` | Paper figure, workbench screenshots and evaluation |
| `start.sh`, `start.ps1`, `run_demo.py` | Launchers and offline bundle installer |

The code is released under the [MIT License](LICENSE).
The source projects document data collection, preparation and their respective terms.
[LIBERO](https://github.com/Lifelong-Robot-Learning/LIBERO) · [OpenVLA LIBERO preparation](https://github.com/openvla/openvla/blob/main/experiments/robot/libero/regenerate_libero_dataset.py) · [FMB data](https://huggingface.co/datasets/robot-lev/fmb_multi)

```bibtex
@misc{stsql2026,
  author = {Cai, Jiasheng and Li, Xidong and Fan, Jiluan and Pang, Shuchao},
  title  = {{STSQL}: Safety Auditing for an Embodied Trajectory Database},
  year   = {2026},
  url    = {https://github.com/JSC114514/SafeTraj-SQL}
}
```
