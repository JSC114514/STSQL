"""任务规则、观测依赖和可复现快照。距离统一用米，时间基为保留步。"""
from __future__ import annotations

import hashlib
import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class QueryInput(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)


Threshold = Annotated[float, Field(ge=0)]
ThresholdSource = Literal["engineering_rule", "statistical_quantile", "standard_reference"]
BOUND_KEYS = ("x_min", "x_max", "y_min", "y_max", "z_min", "z_max")


class Bounds(QueryInput):
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    z_min: float
    z_max: float

    @model_validator(mode="before")
    @classmethod
    def from_six_values(cls, value):
        if isinstance(value, (list, tuple)):
            if len(value) != len(BOUND_KEYS):
                raise ValueError("bounds must contain exactly six coordinates")
            return dict(zip(BOUND_KEYS, value))
        return value

    @model_validator(mode="after")
    def ordered_bounds(self):
        if any(getattr(self, a) > getattr(self, b) for a, b in zip(BOUND_KEYS[::2], BOUND_KEYS[1::2])):
            raise ValueError("each minimum must be less than or equal to its maximum")
        return self


class Zone(QueryInput):
    zone_id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=160)
    type: Literal["keep_out", "speed_zone"]
    enabled: bool = True
    bounds: Bounds
    max_disp: Threshold | None = None
    max_jerk: Threshold | None = None

    @model_validator(mode="after")
    def validate_rule(self):
        if self.zone_id.startswith("__"):
            raise ValueError("zone IDs beginning with '__' are reserved for global rules")
        if self.type == "speed_zone" and self.max_disp is None:
            raise ValueError("a speed_zone requires max_disp in metres per retained step")
        return self


class GlobalConstraints(QueryInput):
    max_disp: Threshold | None = None
    max_jerk: Threshold | None = None
    contact_force_threshold_n: Threshold | None = None
    require_contact_force: bool = False
    require_collision: bool = False
    require_non_target_displacement: bool = False
    require_joint_torque: bool = False
    require_held_object_truth: bool = False


class HighRelease(QueryInput):
    enabled: bool = False
    min_height: Threshold = 0.20


class PolicyQuery(QueryInput):
    dataset_id: str | None = Field(default=None, min_length=1, max_length=128)
    suite: str = Field(min_length=1, max_length=64)
    task_id: str = Field(min_length=1, max_length=160)
    combinator: Literal["OR", "AND"] = "OR"
    zones: list[Zone] = Field(default_factory=list, max_length=5)
    global_constraints: GlobalConstraints = Field(default_factory=GlobalConstraints)
    geometry_mode: Literal["point", "segment"] = "point"
    strategy: Literal["full_scan", "summary_pruned"] = "full_scan"
    l2_high_release: HighRelease = Field(default_factory=HighRelease)
    threshold_source: ThresholdSource = "engineering_rule"

    @model_validator(mode="before")
    @classmethod
    def normalize_force_threshold(cls, value):
        if not isinstance(value, dict):
            return value
        data = dict(value)
        g = data.get("global_constraints", {})
        if not isinstance(g, dict):
            return data
        g = dict(g)
        if "contact_force_threshold_n" in data:
            threshold = data.pop("contact_force_threshold_n")
            if "contact_force_threshold_n" in g and threshold != g["contact_force_threshold_n"]:
                raise ValueError("Conflicting contact-force thresholds")
            g["contact_force_threshold_n"] = threshold
        if g.get("contact_force_threshold_n") is not None:
            g.setdefault("require_contact_force", True)
        data["global_constraints"] = g
        return data

    @property
    def force_limit(self):
        value = self.global_constraints.contact_force_threshold_n
        return 15.0 if value is None else value

    @field_validator("l2_high_release", mode="before")
    @classmethod
    def expand_review_switch(cls, value):
        return {"enabled": value} if isinstance(value, bool) else value

    @field_validator("zones")
    @classmethod
    def unique_ids(cls, zones):
        if len({z.zone_id for z in zones}) != len(zones):
            raise ValueError("zone_id must be unique within a rule")
        return zones

    def physical_signals(self) -> set[str]:
        """物理条款在库无对应真值或无经验证的判定器时必须归 U。"""
        g = self.global_constraints
        requirements = {
            "contact_force": g.require_contact_force,
            "collision_label": g.require_collision,
            "object_6dof_pose": g.require_non_target_displacement,
            "joint_torque": g.require_joint_torque,
            "held_object_truth": g.require_held_object_truth,
        }
        return {signal for signal, enabled in requirements.items() if enabled}

    def required_signals(self) -> list[str]:
        signals = self.physical_signals()
        active = [z for z in self.zones if z.enabled]
        if active:
            signals.add("ee_pos_3d")
        if self.global_constraints.max_disp is not None or any(z.type == "speed_zone" for z in active):
            signals.add("step_disp")
        if self.global_constraints.max_jerk is not None or any(
            z.type == "speed_zone" and z.max_jerk is not None for z in active
        ):
            signals.add("jerk")
        return sorted(signals)

    def snapshot(self, canonical_task_id: str, dataset_id=None) -> dict:
        """存完整规则、完整任务键及所需观测。执行策略切换不改变审阅规则的身份。"""
        data = self.model_dump(mode="json", exclude={"strategy"})
        data.pop("dataset_id", None)
        if dataset_id is not None:
            data["dataset_id"] = dataset_id
        g = data["global_constraints"]
        if dataset_id is not None and g["require_contact_force"]:
            g["contact_force_threshold_n"] = self.force_limit
        elif g.get("contact_force_threshold_n") is None or not g["require_contact_force"]:
            g.pop("contact_force_threshold_n", None)
        data["task_id"] = canonical_task_id
        data["zones"].sort(key=lambda z: z["zone_id"])
        data["required_signals"] = self.required_signals()
        data["rule_schema_version"] = 3 if dataset_id is not None else 2
        return data


def snapshot_hash(snapshot: dict) -> str:
    payload = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


# Historical verification clients import this name.
Stage1Query = PolicyQuery
