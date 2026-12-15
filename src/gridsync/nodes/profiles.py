"""Deterministic daily demand and renewable profiles for the simulation clock."""

import random
from math import cos, pi, sin


def demand_factor(hour: int) -> float:
    """Daily load shape: low at night, peak in the evening (about 0.85 to 1.12)."""
    h = hour % 24
    evening = 0.12 * cos(2 * pi * (h - 20) / 24)
    morning = 0.04 * cos(2 * pi * (h - 10) / 12)
    return 1.0 + evening + morning - 0.02


def solar_factor(hour: int) -> float:
    """Clear-sky bell between 06:00 and 18:00."""
    h = hour % 24
    if h <= 6 or h >= 18:
        return 0.0
    return sin(pi * (h - 6) / 12)


def wind_factor(hour: int, seed: int, node_id: str) -> float:
    """Reproducible wind availability in [0.1, 0.9]."""
    rng = random.Random(f"{seed}:{node_id}:{hour}")
    base = 0.5 + 0.25 * sin(2 * pi * hour / 24 + len(node_id))
    return min(0.9, max(0.1, base + rng.uniform(-0.15, 0.15)))


def renewable_mw(hour: int, solar_mw: float, wind_mw: float, seed: int, node_id: str) -> float:
    return solar_mw * solar_factor(hour) + wind_mw * wind_factor(hour, seed, node_id)


def demand_mw(hour: int, base_demand_mw: float) -> float:
    return base_demand_mw * demand_factor(hour)
