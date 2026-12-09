"""把人工决定绑定到服务端当时计算的证据，账本独立于只读生产库。"""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from .catalog import dataset as get_dataset


MEDIA_LIFECYCLE = (
    "References identify source episodes and retained-step intervals. The manifest copies no media "
    "bytes. Media availability, retention and backups are managed by the source/asset holder."
)
RECOMMENDATION = {"S": "keep", "H": "exclude", "U": "pending"}
PARTITIONS = {"compliant": "S", "violating": "H", "unknown": "U"}


def now_utc():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def compact_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def initialize(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with _transaction(path, write=True) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS rule_snapshots (
                inventory TEXT NOT NULL, rule_hash TEXT NOT NULL, snapshot TEXT NOT NULL,
                PRIMARY KEY (inventory, rule_hash)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS decision_events (
                revision INTEGER PRIMARY KEY, inventory TEXT NOT NULL, collection TEXT NOT NULL,
                suite TEXT NOT NULL, task_id TEXT NOT NULL, episode_id TEXT NOT NULL,
                rule_hash TEXT NOT NULL, record TEXT NOT NULL,
                FOREIGN KEY(inventory,rule_hash) REFERENCES rule_snapshots(inventory,rule_hash)
            )
        """)
        db.execute("""
            CREATE INDEX IF NOT EXISTS decisions_by_episode ON decision_events
            (inventory,collection,suite,task_id,episode_id,revision)
        """)


@contextmanager
def _transaction(path, *, write=False):
    # 一批决定及其规则快照一起提交。读清单时所有查询使用同一个 SQLite 快照。
    db = sqlite3.connect(str(path), timeout=15, isolation_level=None)
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def source_dataset(conn, dataset_id=None):
    ds = get_dataset(conn, dataset_id)
    record = ds.record
    if ds.modern:
        inventory, episodes, frames = (record[k] for k in ("inventory_sha256","episode_count","frame_count"))
    else:
        inventory, episodes, frames = conn.execute(
            "SELECT inventory_sha256, episode_count, frame_count FROM dataset_info").fetchone()
    return {"name": record["display_name"], "format": record["source_format"], "version": record["version"],
            "dataset_id": ds.id, "catalog_version": 5 if ds.modern else 4, "split":record["split"],
            "inventory_sha256":inventory,"episode_count":episodes,"frame_count":frames,
            "media_lifecycle_note":MEDIA_LIFECYCLE}


def ledger_inventory(descriptor):
    if descriptor.get("catalog_version") == 5:
        return descriptor["dataset_id"] + ":" + descriptor["inventory_sha256"]
    return descriptor["inventory_sha256"]


def _machine_rows(result):
    return {row["episode_id"]: (verdict, row)
            for group, verdict in PARTITIONS.items() for row in result["partitions"][group]}


def _scope_key(result, dataset, collection):
    return (ledger_inventory(dataset), collection, result["scope"]["suite"], result["scope"]["task_id"])


def _latest(db, scope_key):
    rows = db.execute("""
        SELECT episode_id, record FROM decision_events WHERE revision IN (
            SELECT max(revision) FROM decision_events
            WHERE inventory=? AND collection=? AND suite=? AND task_id=? GROUP BY episode_id
        ) ORDER BY episode_id
    """, scope_key)
    return {episode_id: json.loads(record) for episode_id, record in rows}


def _record(result, episode_id, verdict, evidence, choice, origin, timestamp):
    decision = choice["human_decision"]
    return {
        "episode_id":episode_id, "source_key":evidence["source_key"], "dataset_id":result["scope"]["dataset_id"],
        "suite": result["scope"]["suite"], "task_id": result["scope"]["task_id"],
        "rule_version_hash": result["query_meta"]["rule_version_hash"],
        "rule_verdict": verdict, "rule_status": {"S":"compliant","H":"violating","U":"unknown"}[verdict],
        "geometry_mode": result["query_meta"]["geometry_mode"],
        "combinator": result["rule_snapshot"]["combinator"],
        "clause_results": evidence["clause_results"],
        "human_decision": decision, "is_override": decision != "pending" and decision != RECOMMENDATION[verdict],
        "evidence_intervals": evidence.get("intervals", []), "missing_signals": evidence.get("missing_signals", []),
        "note": choice.get("note", ""), "origin": origin, "decided_at": timestamp,
    }


def apply_decisions(path, dataset, collection, result, choices=None):
    """choices 为审核人的选择；None 表示对本次 S/H/U 全量采纳，未知项挂起。"""
    active_hash = result["query_meta"]["rule_version_hash"]
    machine = _machine_rows(result)
    origin = "rule_adoption" if choices is None else "manual"
    if choices is None:
        choices = [{"episode_id": eid, "human_decision": RECOMMENDATION[verdict]}
                   for eid, (verdict, _) in sorted(machine.items())]
    ids = [choice["episode_id"] for choice in choices]
    if len(set(ids)) != len(ids):
        raise ValueError("Each episode may appear only once per decision batch.")
    if any(eid not in machine for eid in ids):
        raise ValueError("An episode is outside the selected task.")
    if any(choice["human_decision"] not in RECOMMENDATION.values() for choice in choices):
        raise ValueError("Unknown human decision.")
    scope_key = _scope_key(result, dataset, collection)
    records, changed = [], 0
    with _transaction(path, write=True) as db:
        timestamp = now_utc()
        # 服务端签发语义哈希，规则的文本/证据从已执行查询取出，忽略客户端观测值。
        snapshot = compact_json(result["rule_snapshot"])
        db.execute("INSERT OR IGNORE INTO rule_snapshots VALUES (?, ?, ?)",
                   (scope_key[0], active_hash, snapshot))
        (saved_snapshot,) = db.execute(
            "SELECT snapshot FROM rule_snapshots WHERE inventory=? AND rule_hash=?", (scope_key[0], active_hash)
        ).fetchone()
        if saved_snapshot != snapshot:
            raise RuntimeError("The effective rule does not match the previously registered rule hash.")
        previous = _latest(db, scope_key)
        for eid, choice in zip(ids, choices):
            verdict, evidence = machine[eid]
            row = _record(result, eid, verdict, evidence, choice, origin, timestamp)
            old = previous.get(eid)
            if old is not None and all(row[k] == old.get(k) for k in row if k != "decided_at"):
                records.append(old)
                continue
            db.execute("""INSERT INTO decision_events
                (inventory,collection,suite,task_id,episode_id,rule_hash,record)
                VALUES (?,?,?,?,?,?,?)""", (*scope_key, eid, active_hash, compact_json(row)))
            changed += 1
            records.append(row)
    return {"collection": collection, "rule_version_hash": active_hash, "updated_count": changed,
            "submitted_count": len(records),
            "decisions": records}


def manifest(path, dataset, collection, result):
    """读取每条轨迹最后一次生效的决定，保留其原有规则；无人工记录者显式待复核。"""
    scope_key = _scope_key(result, dataset, collection)
    active_hash = result["query_meta"]["rule_version_hash"]
    machine = _machine_rows(result)
    snapshots = {active_hash: result["rule_snapshot"]}
    with _transaction(path) as db:
        latest = _latest(db, scope_key)
        for rule_hash in sorted({row["rule_version_hash"] for row in latest.values()} - {active_hash}):
            (snapshot,) = db.execute("SELECT snapshot FROM rule_snapshots WHERE inventory=? AND rule_hash=?",
                                     (scope_key[0], rule_hash)).fetchone()
            snapshots[rule_hash] = json.loads(snapshot)
    records = []
    for eid, (verdict, evidence) in sorted(machine.items()):
        row = latest.get(eid)
        if row is None:
            row = _record(result, eid, verdict, evidence, {"human_decision": "pending"}, "unreviewed", None)
        elif "clause_results" not in row:
            # Earlier ledger entries recorded only the final verdict. Preserve their evidence boundary.
            row = dict(row, clause_results=[], combinator=None, clause_evidence_state="not_recorded_in_v2")
        records.append(row)
    funnel = result["funnel"]
    summary = {key: funnel[key] for key in ("E", "E_elig", "S", "H", "U", "classified_count", "full_obs_episodes")}
    for decision, count_key in (("keep", "kept_count"), ("exclude", "excluded_count"), ("pending", "pending_count")):
        summary[count_key] = sum(r["human_decision"] == decision for r in records)
    summary["override_count"] = sum(r["is_override"] for r in records)
    classified = summary["classified_count"]
    summary["machine_compliance_rate"] = summary["S"] / classified if classified else None
    summary["final_retention_rate"] = summary["kept_count"] / summary["E"] if summary["E"] else None
    return {
        "schema_version": "safetraj-reference-curation/v3", "manifest_id": str(uuid4()),
        "exported_at": now_utc(), "collection": collection, "source_dataset": dataset,
        "scope": result["scope"], "query_meta": result["query_meta"], "active_rule_version_hash": active_hash,
        "rule_snapshots": snapshots, "decisions": records, "curation_summary": summary,
        "combinator": result["rule_snapshot"]["combinator"],
        "naive_baseline_summary": result["naive_baseline_summary"],
        "sql_where_baseline_summary":result["sql_where_baseline_summary"],
        "baseline_comparison": result["baseline_comparison"],
        "media_lifecycle_note": MEDIA_LIFECYCLE,
        "decision_semantics": ("S/H/U counts use the active rule. Each decision uses its recorded rule. "
                               "An explicit keep/exclude that differs from S→keep, H→exclude or U→pending "
                               "is an override. Pending defers a decision. Retention is kept_count / E."),
    }


def saved_decisions(path, inventory, collection, suite, task_id):
    with _transaction(path) as db:
        rows = _latest(db, (inventory, collection, suite, task_id))
    return {"collection": collection, "suite": suite, "task_id": task_id,
            "decisions": list(rows.values())}


def history(path, inventory, collection, suite, task_id, episode_id):
    """返回指定来源轨迹历次提交的决定及相应规则快照，按账本提交顺序排列。"""
    with _transaction(path) as db:
        rows = db.execute("""
            SELECT e.revision,e.record,e.rule_hash,s.snapshot FROM decision_events e
            JOIN rule_snapshots s ON e.inventory=s.inventory AND e.rule_hash=s.rule_hash
            WHERE e.inventory=? AND e.collection=? AND e.suite=? AND e.task_id=? AND e.episode_id=?
            ORDER BY e.revision
        """, (inventory, collection, suite, task_id, episode_id)).fetchall()
    return {"episode_id": episode_id, "collection": collection,
            "decisions": [dict(json.loads(record), revision=revision) for revision, record, _, _ in rows],
            "rule_snapshots": {rule_hash: json.loads(snapshot) for _, _, rule_hash, snapshot in rows}}
