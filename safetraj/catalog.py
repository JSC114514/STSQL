"""Read a dataset descriptor and bind dataset identifiers on every scoped relation."""
from dataclasses import dataclass
import json
import re



@dataclass(frozen=True)
class Dataset:
    id: str
    modern: bool
    record: dict

    def predicate(self, alias=""):
        return (alias + "dataset_id=?") if self.modern else "TRUE"

    @property
    def args(self):
        return [self.id] if self.modern else []

    def task_filter(self, alias=""):
        return f"{self.predicate(alias)} AND {alias}suite=? AND {alias}task_id=?"

    def signals(self, conn):
        if self.modern:
            rows = conn.execute("SELECT signal_name,available,description FROM dataset_capabilities "
                                "WHERE dataset_id=? ORDER BY signal_name", self.args).fetchall()
        else:
            rows = conn.execute("SELECT signal,available,'' FROM dataset_capabilities ORDER BY signal").fetchall()
        return [dict(signal=s,signal_name=s,available=avail,description=note,dataset_id=self.id) for s,avail,note in rows]


def dataset_list(conn):
    modern = conn.execute("SELECT count(*) FROM information_schema.tables WHERE table_name='datasets' "
                          "AND table_schema='main'").fetchone()[0]
    if not modern:
        from .adapters.rlds_libero import legacy_descriptor
        record = legacy_descriptor()
        return [Dataset(record["dataset_id"],False,record)]
    result = conn.execute("SELECT * FROM datasets ORDER BY is_default DESC,dataset_id")
    keys = [c[0] for c in result.description]
    datasets = []
    for values in result.fetchall():
        row = dict(zip(keys,values))
        if isinstance(row.get("calibration_preset"), str):
            row["calibration_preset"] = json.loads(row["calibration_preset"])
        datasets.append(Dataset(row["dataset_id"],True,row))
    return datasets


def dataset(conn, requested=None):
    records = dataset_list(conn)
    for d in records:
        if d.id == requested or (requested is None and d.record["is_default"]):
            return d
    raise LookupError(f"Unknown dataset: {requested}")


def task_record(conn, ds, suite, task_id):
    # Exact identifiers take precedence over the historical eight-hex shorthand.
    where=ds.predicate()
    fields="task_id,task_prompt,table_z" + (",scene_path" if ds.modern else "")
    sql=f"SELECT {fields} FROM tasks WHERE {where} AND suite=? AND task_id=?"
    args=ds.args+[suite,task_id]
    rows=conn.execute(sql,args).fetchall()
    if not rows and re.fullmatch("[a-f0-9]{8}",task_id):
        rows=conn.execute(f"SELECT {fields} FROM tasks WHERE {where} AND suite=? AND starts_with(task_id,?) "
                          "ORDER BY task_id",args).fetchall()
    if not rows:
        raise LookupError(f"Unknown task: {ds.id}/{suite}/{task_id}")
    if len(rows)!=1:
        raise ValueError("Ambiguous task abbreviation; supply the full ID")
    key,prompt,z,*scene=rows[0]
    return dict(dataset_id=ds.id,suite=suite,task_id=key,task_prompt=prompt,table_z=z,
                scene_path=scene[0] if scene else None)
