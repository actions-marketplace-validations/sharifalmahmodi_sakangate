"""CI re-occupancy gate (0.6.0): baseline vs candidate scenario.

`assess` cannot see a *config* regression: dropping the calibrated
safety upper bound (--no-safety) on the real Turkey 2023 day-7 example
cuts p_upper 0.5926 -> 0.4923 and downgrades Aleppo (Syria) from
INSPECT_FIRST to RESTRICTED while assess still exits 0 (measured on
0.5.0, where `gate` was an invalid choice). The gate assesses both
scenarios on the identical mainshock, aftershock catalog and districts
and fails by name when protection weakens, a district gate downgrades,
p_upper drops, or scheduled inspections fall beyond thresholds.
Only no_safety / crews / buildings_per_crew_day may differ.
"""
from __future__ import annotations

import json

from .contracts import InputContractError

_KEYS = {"input", "no_safety"}
_RANK = {"REOCCUPY_MONITOR": 0, "RESTRICTED": 1,
         "INSPECT_FIRST": 2, "DO_NOT_REOCCUPY": 3}
_IDENTICAL = ("mainshock", "aftershocks", "districts")


def load_scenario(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        raise InputContractError(f"scenario file not found: {path}") from None
    except json.JSONDecodeError as exc:
        raise InputContractError(f"scenario {path}: invalid JSON ({exc})") from None
    except OSError as exc:
        raise InputContractError(
            f"scenario {path}: cannot read ({exc.strerror or exc})") from None
    if not isinstance(data, dict) or set(data) - _KEYS:
        raise InputContractError(
            f"scenario {path}: expected object with only {sorted(_KEYS)}")
    if "input" not in data or not isinstance(data["input"], dict):
        raise InputContractError(
            f"scenario {path}: 'input' assessment object is required")
    sc = {"no_safety": False, **data}
    if not isinstance(sc["no_safety"], bool):
        raise InputContractError(f"scenario {path}: no_safety must be true/false")
    return sc


def _capacity(payload):
    return (int(payload.get("crews", 3))
            * int(payload.get("buildings_per_crew_day", 25)))


def _run(sc):
    from .cli import assess  # lazy: cli imports this module for `gate`
    result = assess(sc["input"], use_safety=not sc["no_safety"])
    return {
        "no_safety": sc["no_safety"],
        "capacity_per_day": _capacity(sc["input"]),
        "p_damaging": round(result["p_damaging"], 4),
        "p_upper": round(result["p_upper"], 4),
        "districts": {d["name"]: d["gate"] for d in result["districts"]},
        "scheduled_buildings": sum(s["buildings_done"]
                                   for s in result["schedule"]),
    }


def compare_scenarios(base, cand, *, max_gate_drop=0,
                      max_p_upper_drop_pp=2.0, max_scheduled_drop_pct=2.0,
                      allow_protective_change=False):
    for field in _IDENTICAL:
        if base["input"].get(field) != cand["input"].get(field):
            raise InputContractError(
                f"baseline and candidate {field} differ; the gate compares "
                "safety/crew configurations on the identical mainshock, "
                "aftershock catalog and districts only")
    b, c = _run(base), _run(cand)
    violations = []
    if not allow_protective_change:
        if c["no_safety"] and not b["no_safety"]:
            violations.append(
                "protective change: safety upper bound removed "
                "(no_safety false->true; calibrated kappa inflation dropped)")
        if c["capacity_per_day"] < b["capacity_per_day"]:
            violations.append(
                f"protective change: inspection capacity lowered "
                f"{b['capacity_per_day']}->{c['capacity_per_day']} "
                "buildings/day (crews x buildings_per_crew_day)")
    for name, gate in b["districts"].items():
        drop = _RANK[gate] - _RANK[c["districts"][name]]
        if drop > max_gate_drop:
            violations.append(
                f"district gate downgrade {name}: {gate}->"
                f"{c['districts'][name]} on the identical sequence "
                f"(drop {drop} > {max_gate_drop})")
    pp = (b["p_upper"] - c["p_upper"]) * 100.0
    if pp > max_p_upper_drop_pp:
        violations.append(
            f"p_upper {b['p_upper']}->{c['p_upper']} "
            f"(-{pp:.2f}pp > {max_p_upper_drop_pp}pp)")
    if b["scheduled_buildings"]:
        pct = ((b["scheduled_buildings"] - c["scheduled_buildings"])
               / b["scheduled_buildings"] * 100.0)
        if pct > max_scheduled_drop_pct:
            violations.append(
                f"scheduled buildings {b['scheduled_buildings']}->"
                f"{c['scheduled_buildings']} (-{pct:.2f}% > "
                f"{max_scheduled_drop_pct}%)")
    return {"passed": not violations, "violations": violations,
            "baseline": b, "candidate": c}
