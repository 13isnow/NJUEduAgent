"""Structured data for a historically scoped Rutherford model."""

from __future__ import annotations

from math import cos, pi, sin
from typing import TypedDict


class Position(TypedDict):
    """Cartesian position in schematic scene units."""

    x: float
    y: float
    z: float


class Particle(TypedDict):
    """Selectable particle or nucleus in the viewer."""

    id: str
    kind: str
    label: str
    charge: str
    position: Position


class RutherfordModel(TypedDict):
    """Transport contract shared by the agent tool and browser viewer."""

    schema_version: str
    model_id: str
    title: str
    year: int
    proposed_by: str
    historical_status: str
    historical_note: str
    scale_note: str
    particles: list[Particle]
    interactions: list[str]


def _electron_position(index: int, count: int) -> Position:
    angle = 2 * pi * index / count
    band = (index % 3) - 1
    radius = 4.0 + 0.35 * (index % 2)
    return {
        "x": round(radius * cos(angle), 4),
        "y": round(1.3 * band + 0.6 * sin(angle * 2), 4),
        "z": round(radius * sin(angle), 4),
    }


def build_rutherford_model(electron_count: int = 8) -> RutherfordModel:
    """Build a schematic, non-element-specific Rutherford model.

    Args:
        electron_count: Number of illustrative electrons, from 1 through 24.

    Raises:
        ValueError: If `electron_count` is outside the supported viewing range.
    """
    if not 1 <= electron_count <= 24:
        msg = "electron_count must be between 1 and 24"
        raise ValueError(msg)

    particles: list[Particle] = [
        {
            "id": "nucleus",
            "kind": "positive_nucleus",
            "label": "集中正电荷的原子核",
            "charge": "positive",
            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
        }
    ]
    particles.extend(
        {
            "id": f"electron-{index + 1}",
            "kind": "electron",
            "label": f"电子 {index + 1}",
            "charge": "negative",
            "position": _electron_position(index, electron_count),
        }
        for index in range(electron_count)
    )
    return {
        "schema_version": "1.0",
        "model_id": "rutherford-nuclear-atom-1911",
        "title": "卢瑟福核式原子模型",
        "year": 1911,
        "proposed_by": "Ernest Rutherford",
        "historical_status": "historically_influential",
        "historical_note": (
            "模型表达原子的正电荷和大部分质量集中在极小的原子核中，电子位于核外。"
            "轨迹线仅用于帮助观察空间关系，不表示玻尔式量子化轨道。"
        ),
        "scale_note": "粒子大小与距离均为示意，未按真实比例绘制。",
        "particles": particles,
        "interactions": ["rotate", "zoom", "pan", "select_particle"],
    }
