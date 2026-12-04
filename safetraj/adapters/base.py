"""Contract shared by source adapters and the multi-dataset DuckDB writer."""
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class DatasetMetadata:
    dataset_id: str
    display_name: str
    source_format: str
    version: str
    split: str
    has_scene_glb: bool
    default_fps: float
    coordinate_frame_note: str


@dataclass
class NormalizedDataset:
    """Each SELECT returns the named columns declared by the staging schema (without dataset_id).

    Source episode IDs are unique within a dataset. Angles are rad, positions and widths
    are m, external-force magnitude is nullable DOUBLE in N. No metric width is inferred
    from a binary gripper. Missing channels or an unknown support height use SQL NULL.
    """
    tasks_sql: str
    episodes_sql: str
    frames_sql: str
    presets_sql: str
    capabilities: dict[str, tuple[bool, str]]
    fingerprint: str
    calibration_preset: dict | None = None


class DatasetAdapter(Protocol):
    metadata: DatasetMetadata

    def prepare(self, conn, assets: Path) -> NormalizedDataset:
        """Register source relations on conn and materialize this dataset's media in assets."""
        ...


def sql_text(value):
    return "'" + str(value).replace("'", "''") + "'"
