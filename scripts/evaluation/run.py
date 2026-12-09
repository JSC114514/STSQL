"""Reproduce the audit tables and exactness checks on the installed demo bundle."""
import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import duckdb

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from reference import (DEMO, MODES, OPS, check, check_scalar, libero_matrix,
                       mixed_real, sampled_episodes, single_clause)


def read_boxes():
    with (HERE / "boxes.csv").open(encoding="utf-8", newline="") as file:
        rows = csv.DictReader(file)
        return {(r["dataset_id"], r["suite"], r["task_id"]):
                [float(r[axis + edge]) for axis in "xyz" for edge in ("_min", "_max")]
                for r in rows}


def add_result(total, result):
    f = result["funnel"]
    for field in ("E", "H", "U", "S", "total_frames", "hit_frames", "unknown_frames"):
        total[field] += f[field]
    for field, value in result["baseline_comparison"].items():
        if field in ("recovered_hits", "recovered_passes", "prevented_silent_passes"):
            total[field] += value


def audit(database, timed):
    boxes = read_boxes()
    rows = defaultdict(Counter)
    groups = Counter()
    passed = Counter()
    batch_reference = []
    with duckdb.connect(str(database), read_only=True, config={"threads": 1}) as db:
        scopes = db.sql("SELECT dataset_id, suite, task_id FROM tasks ORDER BY ALL").fetchall()
        check(len(scopes) == 53 and set(scopes) == set(boxes), "Expected the v3 task inventory")
        for dataset, suite, task in scopes:
            scope = dict(dataset_id=dataset, suite=suite, task_id=task)
            samples = sampled_episodes(db, dataset, suite, task)
            bounds = boxes[dataset, suite, task]
            for name in ("Box", "Force"):
                result = single_clause(db, scope, samples, bounds, name == "Force")
                add_result(rows[dataset, name], result)
                groups[dataset] += 1
            for mode in MODES:
                for op in OPS:
                    result, expected = check_scalar(db, scope, samples, bounds, 15, mode, op)
                    groups[dataset] += 1
                    if mode != "point":
                        continue
                    add_result(rows[dataset, op], result)
                    if op == "AND":
                        for eid, (verdict, _, inside, _, _, hits) in expected.items():
                            batch_reference.append((dataset, suite, task, eid, verdict, len(hits)))
                            if dataset == "fmb" and verdict == "S":
                                passed["entered_below" if inside else "always_outside"] += 1
        groups["multi_zone"] = len(libero_matrix(db))
        if timed:
            from latency import measure
            timing = measure(db, boxes, batch_reference)
    # Attach the source read-only to an independent in-memory database.
    prefix = "fmb/4ae121df98f0/"
    witnesses = {"hit": {"episode_id": prefix + "000034", "peak_step": 170},
                 "low": {"episode_id": prefix + "000025", "step": 114},
                 "another_hit": prefix + "000029", "around": prefix + "000032"}
    mixed = mixed_real(database, boxes[("fmb",) + DEMO], witnesses)
    groups["mixed_observation"] = mixed["configurations"]
    check(groups == {"libero": 240, "fmb": 78, "multi_zone": 80, "mixed_observation": 12},
          "Unexpected check inventory")
    table = []
    for (dataset, name), values in rows.items():
        retained = values["hit_frames"] + values["unknown_frames"]
        table.append(dict(dataset=dataset, policy=name, **values, retained_steps=retained,
                          frame_reduction_pct=round(100 * (1 - retained / values["total_frames"]), 1)))
    report = dict(archive_table=table, fmb_passes=passed, exactness=groups,
                  configurations=sum(groups.values()), symmetric_difference=0)
    if timed:
        report["timings_ms"] = timing["cells"]
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=ROOT / "data/current/safetraj.duckdb")
    parser.add_argument("--timings", action="store_true", help="Also measure task and batch latency")
    parser.add_argument("--scaling", action="store_true", help="Also build and time the temporary 10,000-episode catalog")
    args = parser.parse_args()
    report = audit(args.db.resolve(), args.timings)
    if args.scaling:
        from scaling import benchmark
        report["scaling"] = benchmark(args.db.resolve())
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
