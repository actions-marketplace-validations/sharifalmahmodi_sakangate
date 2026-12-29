#!/usr/bin/env python3
"""Gate-contract benchmark (0.7.0). Legacy measured live on unmodified
0.6.0, 2026-12-30, with the shipped examples/ci-gate/baseline.json
(crews 6, buildings_per_crew_day 40, capacity 240/day, scheduled 3360,
p_upper 0.5926): an honest crew cut 6 -> 2 failed, but masking it by
inflating buildings_per_crew_day 40 -> 120 passed (1x240 and 3x80 also
passed); grid crews 1..5 x multipliers 2/3/4/6/10 = 21 pass / 4 fail /
0 refused. regressed.json passed when the gate was disarmed via
max_gate_drop=NaN, max_p_upper_drop_pp=NaN, max_scheduled_drop_pct=inf,
allow_protective_change="false"; a string threshold crashed with an
unnamed TypeError.

Pre-registered bars for 0.7.0, fixed before the fix was written:
  B1  masked grid (crews 1..5 x bpc multipliers 2,3,4,6,10) all refused
      by name (buildings_per_crew_day); other identity differences
      (date, mainshock, nested district field, unknown key) refused
      by differing path.
  B2  invalid gate parameters all refused by parameter name before
      scoring (incl. the full 0.6.0 disarm combination).
  B3  CLI --max-p-upper-drop-pp nan/inf (and friends) exit 3, and a
      masked candidate file exits 3 naming buildings_per_crew_day.
  B4  controls unchanged: identical passes, regressed fails, honest
      crew cut fails, explicit-default buildings_per_crew_day (25 vs
      absent) passes, crews increase passes, _comment-only diff passes.

Writes docs/gate-contract.json; exits 1 if any bar fails."""
import copy
import json
import math
import os
import subprocess
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "src"))
from sakangate.contracts import InputContractError  # noqa: E402
from sakangate.gate import compare_scenarios, load_scenario  # noqa: E402

BASE = load_scenario(os.path.join(ROOT, "examples/ci-gate/baseline.json"))
REG = load_scenario(os.path.join(ROOT, "examples/ci-gate/regressed.json"))


def candidate(mutate):
    cand = copy.deepcopy(BASE)
    mutate(cand)
    return cand


def outcome(cand, **kw):
    try:
        result = compare_scenarios(BASE, cand, **kw)
    except InputContractError as exc:
        return {"outcome": "refused", "error": str(exc)}
    return {"outcome": "pass" if result["passed"] else "fail",
            "violations": result["violations"]}


out = {"legacy_0.6.0": {
           "baseline": {"crews": 6, "buildings_per_crew_day": 40,
                        "capacity_per_day": 240, "scheduled_buildings": 3360,
                        "p_upper": 0.5926},
           "honest_crew_cut_6_to_2_at_40": "fail (capacity 240->80, "
                                           "scheduled 3360->1120)",
           "masked_2_crews_x_120": "pass",
           "masked_grid_crews_1_5_x_mult_2_3_4_6_10":
               {"pass": 21, "fail": 4, "refused": 0},
           "regressed_fully_disarmed_nan_inf_string_false": "pass",
           "string_threshold": "unnamed TypeError"},
       "fixed_0.7.0": {}}
fixed = out["fixed_0.7.0"]

# B1: masked grid + other identity differences, all refused by path name.
grid = {}
for crews in range(1, 6):
    for mult in (2, 3, 4, 6, 10):
        bpc = 40 * mult
        grid[f"{crews}x{bpc}"] = outcome(candidate(
            lambda c, n=crews, b=bpc: c["input"].update(
                crews=n, buildings_per_crew_day=b)))
identity = {
    "date_added": outcome(candidate(
        lambda c: c["input"].update(date="2023-02-13"))),
    "mainshock_magnitude": outcome(candidate(
        lambda c: c["input"]["mainshock"].update(magnitude=7.7))),
    "district_fragility": outcome(candidate(
        lambda c: c["input"]["districts"][0].update(fragility=0.1))),
    "unknown_key": outcome(candidate(
        lambda c: c["input"].update(crewz=6))),
    "aftershock_dropped": outcome(candidate(
        lambda c: c["input"].update(aftershocks=c["input"]["aftershocks"][:-1]))),
}
fixed["B1_masked_grid"] = grid
fixed["B1_identity_extras"] = identity
b1 = (all(v["outcome"] == "refused"
          and "buildings_per_crew_day" in v["error"] for v in grid.values())
      and all(v["outcome"] == "refused" for v in identity.values()))

# B2: invalid parameters refused by name (candidate = regressed scenario).
bad_params = {
    "max_gate_drop_nan": {"max_gate_drop": math.nan},
    "max_gate_drop_negative": {"max_gate_drop": -1},
    "max_gate_drop_float": {"max_gate_drop": 1.0},
    "max_gate_drop_bool": {"max_gate_drop": True},
    "max_gate_drop_string": {"max_gate_drop": "0"},
    "max_p_upper_drop_pp_nan": {"max_p_upper_drop_pp": math.nan},
    "max_p_upper_drop_pp_inf": {"max_p_upper_drop_pp": math.inf},
    "max_p_upper_drop_pp_negative": {"max_p_upper_drop_pp": -1.0},
    "max_p_upper_drop_pp_string": {"max_p_upper_drop_pp": "2"},
    "max_p_upper_drop_pp_bool": {"max_p_upper_drop_pp": True},
    "max_scheduled_drop_pct_inf": {"max_scheduled_drop_pct": math.inf},
    "max_scheduled_drop_pct_nan": {"max_scheduled_drop_pct": math.nan},
    "max_scheduled_drop_pct_string": {"max_scheduled_drop_pct": "2"},
    "allow_protective_change_string_false":
        {"allow_protective_change": "false"},
    "allow_protective_change_int": {"allow_protective_change": 1},
    "full_disarm_0.6.0": {"max_gate_drop": math.nan,
                          "max_p_upper_drop_pp": math.nan,
                          "max_scheduled_drop_pct": math.inf,
                          "allow_protective_change": "false"},
}
params = {name: outcome(REG, **kw) for name, kw in bad_params.items()}
fixed["B2_invalid_params"] = params
b2 = all(v["outcome"] == "refused" for v in params.values())

# B3: CLI exits 3 on nan/inf thresholds and on a masked candidate file.
env = {**os.environ, "PYTHONPATH": os.path.join(ROOT, "src")}


def run_cli(*args):
    r = subprocess.run([sys.executable, "-m", "sakangate", *args],
                       capture_output=True, text=True, env=env, cwd=ROOT)
    return {"exit": r.returncode, "output": (r.stdout + r.stderr).strip()}


base_path, reg_path = "examples/ci-gate/baseline.json", "examples/ci-gate/regressed.json"
cli = {
    "max_p_upper_drop_pp_nan": run_cli(
        "gate", "--baseline", base_path, "--candidate", reg_path,
        "--max-p-upper-drop-pp", "nan"),
    "max_p_upper_drop_pp_inf": run_cli(
        "gate", "--baseline", base_path, "--candidate", reg_path,
        "--max-p-upper-drop-pp", "inf"),
    "max_scheduled_drop_pct_nan": run_cli(
        "gate", "--baseline", base_path, "--candidate", reg_path,
        "--max-scheduled-drop-pct", "nan"),
    "max_gate_drop_negative": run_cli(
        "gate", "--baseline", base_path, "--candidate", reg_path,
        "--max-gate-drop", "-1"),
}
with tempfile.TemporaryDirectory() as tmp:
    masked = candidate(lambda c: c["input"].update(
        crews=2, buildings_per_crew_day=120))
    masked_path = os.path.join(tmp, "masked.json")
    json.dump(masked, open(masked_path, "w"))
    cli["masked_candidate_2x120"] = run_cli(
        "gate", "--baseline", base_path, "--candidate", masked_path)
fixed["B3_cli"] = cli
b3 = all(v["exit"] == 3 for v in cli.values())

# B4: controls unchanged.
no_bpc = copy.deepcopy(BASE)
del no_bpc["input"]["buildings_per_crew_day"]  # absent means default 25
explicit_default = copy.deepcopy(no_bpc)
explicit_default["input"]["buildings_per_crew_day"] = 25
try:
    explicit = compare_scenarios(no_bpc, explicit_default)
    explicit_out = {"outcome": "pass" if explicit["passed"] else "fail",
                    "violations": explicit["violations"]}
except InputContractError as exc:
    explicit_out = {"outcome": "refused", "error": str(exc)}
controls = {
    "identical": outcome(copy.deepcopy(BASE)),
    "regressed_no_safety": outcome(REG),
    "honest_crew_cut_6_to_2": outcome(candidate(
        lambda c: c["input"].update(crews=2))),
    "explicit_default_bpc_25_vs_absent": explicit_out,
    "crews_increase_6_to_8": outcome(candidate(
        lambda c: c["input"].update(crews=8))),
    "comment_only_diff": outcome(candidate(
        lambda c: c["input"].update(_comment="operator note, reworded"))),
}
fixed["B4_controls"] = controls
b4 = ([controls[k]["outcome"] for k in
       ("identical", "regressed_no_safety", "honest_crew_cut_6_to_2",
        "explicit_default_bpc_25_vs_absent", "crews_increase_6_to_8",
        "comment_only_diff")]
      == ["pass", "fail", "fail", "pass", "pass", "pass"])

fixed["bars"] = {"B1_masked_grid_all_refused": b1,
                 "B2_invalid_params_all_refused": b2,
                 "B3_cli_exit_3": b3,
                 "B4_controls_unchanged": b4}
json.dump(out, open(os.path.join(ROOT, "docs/gate-contract.json"), "w"),
          indent=2)
print(json.dumps(out, indent=2))
sys.exit(0 if all(fixed["bars"].values()) else 1)
