"""Stable public identifiers and reading of the optional, offline-generated layouts."""
import hashlib
import json
import math
from pathlib import Path


def task_id(prompt: str) -> str:
    # 同一套件下，任务键与轨迹的抽样顺序、分片和本机路径无关。
    return hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:20]


def layout_path(directory, suite, prompt):
    return Path(directory) / suite / (task_id(prompt) + ".json")


def load_layout(directory, suite, prompt):
    empty = dict(suite=suite, task_id=task_id(prompt), task_prompt=prompt,
                 available=False, table_z=None, objects=[])
    try:
        layout = json.loads(layout_path(directory, suite, prompt).read_text(encoding="utf-8"))
        if (layout["suite"] != suite or layout["task_id"] != empty["task_id"]
                or layout["task_prompt"] != prompt or layout.get("available") is not True
                or layout["source"]["kind"] != "task_reference"
                or not isinstance(layout["source"]["initial_state_index"], int)
                or not math.isfinite(layout["table_z"]) or not layout["objects"]):
            return empty
        for obj in layout["objects"]:
            if (not isinstance(obj["name"], str) or len(obj["center"]) != 3 or len(obj["size"]) != 3
                    or not all(map(math.isfinite, obj["center"] + obj["size"]))
                    or min(obj["size"]) <= 0):
                return empty
        return layout
    except (OSError, ValueError, KeyError, TypeError):
        return empty
