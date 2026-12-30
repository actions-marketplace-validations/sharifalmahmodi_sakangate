"""CI re-occupancy gate (0.6.0) + gate contract (0.7.0).

`assess` cannot see a *config* regression: dropping the calibrated
safety upper bound (--no-safety) on the real Turkey 2023 day-7 example
cuts p_upper 0.5926 -> 0.4923 and downgrades Aleppo (Syria) from
INSPECT_FIRST to RESTRICTED while assess still exits 0 (measured on
0.5.0, where `gate` was an invalid choice). The gate assesses both
scenarios on the identical sequence and fails by name when protection
weakens, a district gate downgrades, p_upper drops, or scheduled
inspections fall beyond thresholds.

0.7.0 closes two holes measured on unmodified 0.6.0 with the shipped
examples/ci-gate/baseline.json (crews 6, buildings_per_crew_day 40,
capacity 240/day, scheduled 3360, p_upper 0.5926):

* Masked crew cut. An honest cut 6 -> 2 crews at 40 buildings/crew/day
  failed (capacity 240 -> 80, scheduled 3360 -> 1120), but inflating
  the throughput assumption to 120 passed with the identical product;
  over crews 1..5 x buildings_per_crew_day multipliers 2/3/4/6/10,
  21 passed / 4 failed / 0 refused. buildings_per_crew_day is a
  throughput *assumption*, not a config decision, so scenario identity
  is now the whole input payload minus an allowlist: only `crews` may
  differ in the input (plus `_`-prefixed metadata keys at any level,
  as in contracts.py), and `no_safety` may differ at scenario level
  under the existing protective-change check. Any other difference —
  buildings_per_crew_day, date, mainshock, aftershocks, districts,
  unknown keys — is refused by differing path name before scoring.
  Effective-value rule: an absent buildings_per_crew_day means the
  default 25, so explicit 25 vs absent is identical, not a difference.
  A genuine throughput change therefore requires regenerating the
  baseline, which is the honest, reviewable act.

* Unvalidated gate parameters. regressed.json (no_safety, p_upper
  0.4923, Aleppo INSPECT_FIRST -> RESTRICTED) *passed* when the gate
  was disarmed with max_gate_drop=NaN, max_p_upper_drop_pp=NaN,
  max_scheduled_drop_pct=inf, allow_protective_change="false" (a
  truthy string), and a string threshold crashed with an unnamed
  TypeError. Parameters are now validated before scoring and refused
  by name: max_gate_drop must be an int >= 0 (bool refused; float
  refused even when integral — gate ranks are integers, and a float
  here is a type slip, not a policy), max_p_upper_drop_pp and
  max_scheduled_drop_pct must be finite numbers >= 0 (bool/NaN/inf/
  string refused), allow_protective_change must be a real bool.

Declared residuals: large *finite* thresholds or a large max_gate_drop
remain an explicit operator disable — visible in the command line,
unlike NaN/inf/string accidents; `assess` alone is unchanged.
Headline LOSO metrics unchanged, not re-run.
"""
from __future__ import annotations

import math

from .contracts import InputContractError, strict_json_loads

_KEYS = {"input", "no_safety"}
_RANK = {"REOCCUPY_MONITOR": 0, "RESTRICTED": 1,
         "INSPECT_FIRST": 2, "DO_NOT_REOCCUPY": 3}
_DEFAULT_BUILDINGS_PER_CREW_DAY = 25


def load_scenario(path):
    try:
        with open(path, "rb") as fh:
            # 0.8.0 text door: duplicate keys / NaN / overflow /
            # oversized / deep / invalid UTF-8 refused by name.
            data = strict_json_loads(fh.read(),
                                     source=f"scenario {path}")
    except FileNotFoundError:
        raise InputContractError(f"scenario file not found: {path}") from None
    except OSError as exc:
        raise InputContractError(
            f"scenario {path}: cannot read ({exc.strerror or exc})") from None
    if not isinstance(data, dict) or {
            k for k in data if not str(k).startswith("_")} - _KEYS:
        raise InputContractError(
            f"scenario {path}: expected object with only {sorted(_KEYS)} "
            "(keys starting with _ are metadata)")
    if "input" not in data or not isinstance(data["input"], dict):
        raise InputContractError(
            f"scenario {path}: 'input' assessment object is required")
    sc = {"no_safety": False, **data}
    if not isinstance(sc["no_safety"], bool):
        raise InputContractError(f"scenario {path}: no_safety must be true/false")
    return sc


def _validate_params(max_gate_drop, max_p_upper_drop_pp,
                     max_scheduled_drop_pct, allow_protective_change):
    """Refuse malformed gate parameters by name, before any scoring."""
    if type(max_gate_drop) is not int or max_gate_drop < 0:
        raise InputContractError(
            f"max_gate_drop: must be an integer >= 0, got {max_gate_drop!r} "
            "(bool and float refused, even integral floats)")
    for name, value in (("max_p_upper_drop_pp", max_p_upper_drop_pp),
                        ("max_scheduled_drop_pct", max_scheduled_drop_pct)):
        if (isinstance(value, bool) or not isinstance(value, (int, float))
                or not math.isfinite(value) or value < 0):
            raise InputContractError(
                f"{name}: must be a finite number >= 0, got {value!r} "
                "(bool/NaN/inf/string refused; a large finite value is "
                "the explicit way to disable a threshold)")
    if type(allow_protective_change) is not bool:
        raise InputContractError(
            f"allow_protective_change: must be true/false, "
            f"got {allow_protective_change!r}")


def _identity(payload):
    """Payload identity for the gate: everything except the allowlist.

    `crews` may differ (it is the config under test); `_`-prefixed keys
    are operator metadata at any level (contracts.py) and are stripped;
    buildings_per_crew_day is compared by effective value (absent = 25).
    """
    def strip(value):
        if isinstance(value, dict):
            return {k: strip(v) for k, v in value.items()
                    if not str(k).startswith("_")}
        if isinstance(value, list):
            return [strip(v) for v in value]
        return value

    ident = strip(payload)
    ident.pop("crews", None)
    ident["buildings_per_crew_day"] = ident.get(
        "buildings_per_crew_day", _DEFAULT_BUILDINGS_PER_CREW_DAY)
    return ident


def _first_diff(base, cand, path):
    """First differing path between two identity payloads, or None."""
    if isinstance(base, dict) and isinstance(cand, dict):
        for key in sorted(set(base) | set(cand), key=str):
            if key not in base or key not in cand:
                return f"{path}.{key}", base.get(key), cand.get(key)
            diff = _first_diff(base[key], cand[key], f"{path}.{key}")
            if diff:
                return diff
        return None
    if isinstance(base, list) and isinstance(cand, list):
        if len(base) != len(cand):
            return path, f"{len(base)} entries", f"{len(cand)} entries"
        for i, (b, c) in enumerate(zip(base, cand)):
            diff = _first_diff(b, c, f"{path}[{i}]")
            if diff:
                return diff
        return None
    if base != cand or type(base) is not type(cand) and (
            isinstance(base, bool) or isinstance(cand, bool)):
        return path, base, cand
    return None


def _check_identity(base, cand):
    diff = _first_diff(_identity(base["input"]), _identity(cand["input"]),
                       "input")
    if diff:
        path, b, c = diff
        detail = ""
        if not isinstance(b, (dict, list)) and not isinstance(c, (dict, list)):
            detail = f" (baseline {b!r} vs candidate {c!r})"
        raise InputContractError(
            f"baseline and candidate differ at {path}{detail}; the gate "
            "compares configurations on the identical input payload — "
            "only crews (and scenario-level no_safety) may differ, and "
            "_-prefixed keys are metadata. buildings_per_crew_day is a "
            "throughput assumption, not a config decision: a genuine "
            "throughput change requires regenerating the baseline")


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
    _validate_params(max_gate_drop, max_p_upper_drop_pp,
                     max_scheduled_drop_pct, allow_protective_change)
    _check_identity(base, cand)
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
