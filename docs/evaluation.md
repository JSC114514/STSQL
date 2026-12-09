# STSQL evaluation

STSQL audits each recorded step and aggregates the evidence into an episode verdict. This evaluation measures which verdicts the available sensors support, how much evidence remains for review, and the cost of the two query plans.

## Hardware, software and archive overview

The released catalog uses DuckDB 1.4.3 on CPU. All query timings below use one DuckDB thread. An episode is a single recorded attempt. A step is one retained sample at the source rate, 20 Hz for LIBERO replay and 10 Hz for FMB. The position and force conditions below are evaluated at the same step.

| Archive | Physical tasks | Query scopes | Episodes | Steps | Dual-view MP4s |
|---|---:|---:|---:|---:|---:|
| LIBERO simulation | 40 | 40 | 1,693 | 273,465 | 322 |
| FMB real assembly | 12 | 13 | 1,804 | 338,188 | 36 |
| Total | 52 | 53 | 3,497 | 611,653 | 358 |

Board 1, object 3 has two FMB query scopes. One holds 36 video-backed demonstrations and the other holds 114 further numeric recordings of the same physical task. All 36 LIBERO wine-bottle episodes have video. The numeric audit covers all 3,497 episodes.

The scaling run used Python 3.12.9 and DuckDB 1.4.3 on an Intel Xeon Platinum 8368Q CPU (2.60 GHz). The real-archive timing log records the DuckDB version, thread count, warmups and individual measurements. GPU acceleration is unnecessary for these queries.

The joint DuckDB file occupies **89,927,680 bytes (89.9 MB)**. The installed runtime assets occupy 389.3 MB. The portable ZIP occupies **338,606,155 bytes (338.6 MB)** and includes numeric observations, reference scene and robot assets, and the 358 existing dual-view videos. File sizes use decimal units. [Data release](https://github.com/JSC114514/SafeTraj-SQL/releases/tag/demo-data-v3)

## Full-archive three-valued auditing results

**Box** tests whether the sampled end-effector position lies inside the first task-specific keep-out box, including its boundary. **Force** tests whether the norm of the recorded three-axis external-force estimate is strictly greater than 15 N. LIBERO has no force channel. FMB records it at all 338,188 steps. The region is an audit rule fixed for that scope.

For each step, the engine applies three-valued AND or OR to the clauses. At episode level, any true step gives **H** (hit). If no step is true and at least one is unknown, the episode is **U** (unknown). Otherwise the episode is **S** (pass). For example, a known crossing resolves OR even when force is missing. Staying outside for the entire episode resolves same-step AND. [Clause evaluation](../safetraj/clause_logic.py) · [Query execution](../safetraj/rule_engine.py)

**WHERE complement** labels the episodes with a true row as H and the complement as S. A **leak blocked** is an episode that the complement would pass and the three-valued rule leaves unresolved. **Reject-All** sends an episode with a required missing observation to U. **Recovery** counts episodes for which three-valued evaluation can establish H or S despite that baseline's rejection. Leak and recovery percentages use all eligible episodes (E) in the archive. Frame reduction uses recorded steps. Each row is a separate query on the same archive.

The query response and exported review manifest expose these counts in `baseline_comparison` as `recovered_hits`, `recovered_passes` and `prevented_silent_passes`.

| Archive and rule | E | STSQL H / U / S | WHERE leaks blocked | Verdicts recovered vs. Reject-All | Candidate frame reduction |
|---|---:|---:|---:|---:|---:|
| LIBERO · Keep-Out 1 | 1,693 | 879 / 0 / 814 | 0 (0.0%) | 0 (0.0%) | 96.8% |
| LIBERO · Force > 15 N | 1,693 | 0 / 1,693 / 0 | 1,693 (100.0%) | 0 (0.0%) | 0.0% |
| LIBERO · Box OR Force | 1,693 | 879 / 814 / 0 | 814 (48.1%) | 879 (51.9%) H | 48.1% |
| LIBERO · Same-step Box AND Force | 1,693 | 0 / 879 / 814 | 879 (51.9%) | 814 (48.1%) S | 48.7% |
| FMB · Keep-Out 1 | 1,804 | 1,281 / 0 / 523 | 0 (0.0%) | 0 (0.0%) | 92.7% |
| FMB · Force > 15 N | 1,804 | 1,606 / 0 / 198 | 0 (0.0%) | 0 (0.0%) | 96.9% |
| FMB · Box OR Force | 1,804 | 1,738 / 0 / 66 | 0 (0.0%) | 0 (0.0%) | 89.9% |
| FMB · Same-step Box AND Force | 1,804 | 275 / 0 / 1,529 | 0 (0.0%) | 0 (0.0%) | 99.6% |

**Candidate review frames.** A reviewer retains each distinct true step in the hit episodes and every step of every U episode. The frame reduction is `1 − retained steps / all archive steps`. The metric counts samples set aside for human review. For LIBERO OR, the 8,837 confirmed hit steps accompany 133,042 steps from unknown episodes.

| Archive | Rule | Distinct hit steps | All steps in U episodes | Retained / total steps | Frame reduction |
|---|---|---:|---:|---:|---:|
| LIBERO | Box | 8,837 | 0 | 8,837 / 273,465 | 96.8% |
| LIBERO | Force | 0 | 273,465 | 273,465 / 273,465 | 0.0% |
| LIBERO | Box OR Force | 8,837 | 133,042 | 141,879 / 273,465 | 48.1% |
| LIBERO | Box AND Force | 0 | 140,423 | 140,423 / 273,465 | 48.7% |
| FMB | Box | 24,853 | 0 | 24,853 / 338,188 | 92.7% |
| FMB | Force | 10,541 | 0 | 10,541 / 338,188 | 96.9% |
| FMB | Box OR Force | 34,001 | 0 | 34,001 / 338,188 | 89.9% |
| FMB | Box AND Force | 1,393 | 0 | 1,393 / 338,188 | 99.6% |

Of the FMB AND passes, 1,006 episodes entered the box while staying at or below 15 N inside, and 523 stayed outside throughout. These account for 55.8% and 29.0% of all 1,804 FMB episodes. In the 36-episode primary scope, 11 were hits and 25 passed. The two pass groups contain 23 and 2 episodes respectively.

The [frozen box coordinates](../scripts/evaluation/boxes.csv) identify the first box in each of the 53 query scopes. Coordinates are in meters in the native frame of each task. The verifier joins by dataset, suite and the full task ID. For the wine task, the AND result is U on `01/21` and S on `00/01`. Changing to OR makes `01/21` H. Keeping this episode records an override alongside its original hit. See the two [workbench screenshots](../README.md#workbench-preview).

## Exactness and geometric fidelity

The full scan and trajectory-summary path were compared to an independent Python scalar calculation. The tests checked episode verdicts and the corresponding step or zone evidence in both directions. The following disjoint groups account for **410/410 configurations**, with zero symmetric difference.

| Test group | Configurations | Coverage |
|---|---:|---|
| LIBERO archive rules | 240 | 40 task scopes × 6 rules/modes |
| FMB archive rules | 78 | 13 task scopes × the same 6 rules/modes |
| LIBERO multi-zone geometry | 80 | 40 tasks × point and segment modes, with overlapping, disabled, speed-limited and outside boxes |
| Mixed-observation controls | 12 | 3 visibility patterns × 2 geometry modes × AND/OR on 4 recorded FMB episodes |
| Total | 410 | Episode verdicts and witness evidence |

The six archive configurations are Box, Force, OR and AND in point mode, plus OR and AND in segment mode. The controls mask observations for two episodes, mask readings within an episode, or withhold a sample in an isolated test database. Both batch SQL paths also agreed with the scalar reference on per-episode verdicts and hit-step counts.

- **Static scene registration.** Across 40 LIBERO reference scenes and 6,655 checked 3D points, the maximum registration error was 0.07778 mm (about **0.08 mm**).
- **Joint replay.** Across all 1,693 LIBERO episodes and 273,465 steps, seven joint angles were quantized at 0.0001 rad. Forward kinematics compared with the recorded end-effector position gave a maximum discrepancy of **0.73947 mm** (p95 0.50335 mm). The unquantized maximum was 0.72752 mm. All tested frames were within 1 mm. The millimeter unit applies to endpoint position.
- **Scene cache.** In one paired browser measurement on the same initially unprefetched task, time from task selection to first static-scene draw fell from **506.9 to 134.4 ms** on re-entry (73.5%). Both visits used the same Three.js scene object and issued one GLB request in total. Model attachment alone took 369.4 and 0.1 ms respectively.

## Query latency, million-step scaling and storage efficiency

**Real archives.** The workload used a closed box AND force > 15 N in point mode. There were five warmups and 30 measured runs per cell. The order was shuffled within each round (seed 20261205). The median is p50 and p95 is the nearest-rank 95th percentile. Task timings include the production query's SQL execution and fetch. Batch timings execute one set-based statement per archive, including sorting and fetching episode verdicts and witness counts. Python rule aggregation, HTTP transport, video decoding and rendering are outside these timings.

| Workload | Episodes | Full scan p50, ms | Full scan p95, ms | Summary pruning p50, ms | Summary pruning p95, ms |
|---|---:|---:|---:|---:|---:|
| LIBERO wine task | 36 | 34.8 | 39.2 | 40.5 | 46.0 |
| FMB board 1, object 3, video scope | 36 | 33.2 | 36.7 | 39.3 | 43.0 |
| FMB archive | 1,804 | 63.9 | 65.8 | 60.8 | 62.6 |
| Joint archive | 3,497 | 109.9 | 114.0 | 102.9 | 106.1 |

Before rounding, the default Full Scan p95 was 39.178 ms for LIBERO and 36.703 ms for FMB. These are the measurements behind the README bounds of <39.2 ms and <46.1 ms. Full scan had the lower p95 on both 36-episode task queries and remains the default. Summary pruning had the lower p95 on the two batch queries, including **106.1 ms** over all 3,497 episodes (611,653 steps).

**10,000-episode stress catalog.** This separate LIBERO workload contains 1,693 recorded trajectories and 8,307 derived variants, totaling 1,615,438 steps. Building the trajectory summary took 3.51 s and added 1,310,720 bytes (1.31 MB) to the catalog. The single-box point benchmark targets 20% hit selectivity. The separate two-box segment benchmark uses the first two wine-task boxes across the stress catalog. Each comparison below used one thread and the same inputs and output for both paths.

| Comparison and timed quantity | Before | After | Median reduction |
|---|---:|---:|---:|
| Single-box point query, same pruned plan with Python candidate-ID binding vs. in-database SEMI JOIN | 675.9 ms | 75.3 ms | 88.9% (9.0×) |
| Two-box segment query, full scan vs. summary pruning, strategy SQL only | 136.0 ms | 89.7 ms | 34.1% (1.52×) |

The [recorded trial timings](latency_trials.csv) contain the 240 real-data observations and the 80 observations underlying the two scaling comparisons. The original point ablation used three warmups and ten measured rounds. The segment comparison used five warmups and thirty shuffled paired rounds. The point comparison exercised 6,097 candidates, 2,000 hit episodes (20%) and 60,083 ordered witness triples. Both paths used the same trajectory summaries. The segment comparison had 1,580 candidates and 653 hits, with identical output. Its strategy p95 values were 143.7 and 93.7 ms. Including the shared candidate-count diagnostic, the segment p50 values were 140.0 and 93.6 ms. Profiling reported all 1,615,438 frame rows scanned in both segment plans.

**Reference export size.** Two measured LIBERO JSON manifests occupied 28,361 and 130,453 bytes (about 28–131 kB). They refer to 10,230,648,737 bytes of original TFRecord shards (10.2 GB), so the larger manifest alone is over 99.99% smaller than copying those shards. The export records rule parameters, the machine verdict, evidence intervals and the human decision. Frame and media data stay in the referenced archive. [Manifest implementation](../safetraj/curation.py)


## Reproducibility notes

From the repository root, install the release ZIP as described in [Quick Start](../README.md#quick-start). Use the Python environment containing `requirements-demo.txt`. The following command reads the installed catalog, reruns all 410 comparisons, prints the archive tables, benchmarks the real tasks and batches, and builds a separate temporary 10,000-episode catalog.

```sh
python scripts/evaluation/run.py --timings --scaling
```

With no flags, the command runs the exactness checks and prints the per-rule counts, retained steps and FMB pass breakdown. Pass `--db PATH` to select another installation of the same v3 catalog. Results are JSON on standard output. For example, from the root of a prepared checkout:

```sh
python run_demo.py --help
python scripts/evaluation/run.py > ../stsql-archive-results.json
```

- [Archive driver](../scripts/evaluation/run.py) and [scalar verifier](../scripts/evaluation/reference.py). The mixed-observation checks mask readings in an isolated memory database. Original measurements and media stay read-only.
- [Latency driver](../scripts/evaluation/latency.py). A run reports all 30 timings in each real-data cell. It also checks every batch result against the per-episode scalar verdict and hit-step count.
- [Scaling driver](../scripts/evaluation/scaling.py). Translations are deterministic (seed 20261130), stratified by task, and bounded by the observed workspace. The driver checks the ordered witness triples for each timed path. Timings and file growth depend on the machine, storage and cache state. The figures above report the original measured runs.
- Geometry, joint replay and browser cache values above come from the original reference-scene, forward-kinematics and paired browser measurements. The release provides the resulting assets. Regenerating the geometric ground truth requires the source simulator and joint observations used in those measurements.
