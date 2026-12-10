# STSQL: Safety Auditing for an Embodied Trajectory Database

**English** · [简体中文](README_zh.md)

![Python 3.10–3.12](https://img.shields.io/badge/Python-3.10%E2%80%933.12-3776AB)
![DuckDB 1.4.3](https://img.shields.io/badge/DuckDB-1.4.3-444444)
[![MIT License](https://img.shields.io/badge/License-MIT-26734D)](LICENSE)

**Abstract.** Reliable embodied agents require clean demonstration data, yet robot archives mostly offer coarse task-success labels and uneven sensors.
When force is missing, SQL WHERE filters drop unknown results, leaking unverified runs or forcing blanket rejection.
We demonstrate STSQL, a DuckDB-backed auditing and cleaning system with format adapters, a sensor catalog, a Strong Kleene three-valued query engine, and a review workbench.
On real-robot FMB and simulated LIBERO, STSQL passes all 410 checks and finishes pruned full-archive audits in 106.1 ms at p95.
On FMB, same-step rules remove 874 false alarms; on force-free LIBERO, three-valued auditing blocks silent leaks while resolving roughly half the archive from 3D motion alone.
Attendees tune force limits, switch connectors, inspect synced 3D and video evidence, log overrides, and export cleaned training manifests.
Code, demo data, and video: <https://github.com/JSC114514/STSQL>.

## Demo Video

[Watch the STSQL demo on YouTube](https://youtu.be/LLEN3QJGlt0)

The walkthrough follows a real-robot force audit in FMB and a missing-force audit in LIBERO.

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
git clone https://github.com/JSC114514/STSQL.git
cd STSQL
```

**Linux or macOS** — download the data and open the workbench.

```sh
./start.sh --download-url https://github.com/JSC114514/STSQL/releases/latest/download/stsql-demo-data.zip --open
```

**Windows PowerShell** — from the same checkout.

```powershell
.\start.ps1 --download-url https://github.com/JSC114514/STSQL/releases/latest/download/stsql-demo-data.zip --open
```

**Offline ZIP** — install the dependencies before disconnecting.
Place the unopened bundle beside `run_demo.py` and use the prepared Python environment.

```sh
python -m pip install -r requirements-demo.txt
python run_demo.py --bundle stsql-demo-data.zip --open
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

Each rule combines a task-specific 3D keep-out box with a force threshold of 15 N. E is the number of audited episodes in that archive. All percentages use E as the denominator.
H, U and S are the shares of hits, unknowns and passes under the rule on recorded samples. *Leaks blocked* counts unknowns that the SQL WHERE complement would pass. *Recovered* counts episodes with a definite hit or pass that blanket rejection would discard.

| Archive and rule | E | H | U | S | Leaks blocked | Recovered |
|---|---:|---:|---:|---:|---:|---:|
| FMB · Box AND Force | 1,804 | 15.2% | 0.0% | 84.8% | 0.0% | 0.0% |
| LIBERO · Box AND Force | 1,693 | 0.0% | 51.9% | 48.1% | 51.9% | 48.1% |
| LIBERO · Box OR Force | 1,693 | 51.9% | 48.1% | 0.0% | 48.1% | 51.9% |

On FMB, independent checks flag 1,149 episodes. Requiring both conditions at the same step isolates 275 hits and removes 874 false alarms. Review covers 1,393 of 338,188 recorded steps (0.4%), a 99.6% reduction.
On LIBERO, 814 of 1,693 episodes stay outside the box and pass under AND. Under OR, the other 879 episodes are confirmed hits from position alone.

- **Exactness & Alignment.** All 410 configurations matched across Full Scan, Summary Pruning and independent scalar verification, with zero symmetric difference. Across the 40 static LIBERO reference scenes, maximum alignment error was 0.08 mm.
- **Latency & Million-Step Scaling.** Full Scan SQL execution and fetch took 39.2 ms at p95 on the 36-episode LIBERO wine-bottle task and 36.7 ms on the 36-episode FMB assembly task. Pruned batch p95 was 106.1 ms over all 3,497 episodes. On a separate 1.62M-step, 10,000-episode workload (1,693 recorded and 8,307 derived), the in-database SEMI JOIN reduced median latency by 34.1% relative to full scan for a two-box segment query (136.0 → 89.7 ms), and by 88.9% relative to Python-bound candidate IDs for a single-box point query (675.9 → 75.3 ms).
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
  author = {Cai, Jiasheng and Li, Xidong and Fan, Jiluan and Li, Bing and Lu, Zhigang and Pang, Shuchao},
  title  = {{STSQL}: Safety Auditing for an Embodied Trajectory Database},
  year   = {2026},
  url    = {https://github.com/JSC114514/STSQL}
}
```
