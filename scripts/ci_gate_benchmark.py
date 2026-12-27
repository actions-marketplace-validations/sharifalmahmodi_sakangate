#!/usr/bin/env python3
"""CI re-occupancy gate benchmark (0.6.0). Legacy measured live on 0.5.0
2026-12-27: `gate` invalid choice exit 2; Turkey 2023 day-7 assess exit 0
both calibrated (p_upper 0.5926, Aleppo INSPECT_FIRST) and --no-safety
(0.4923, Aleppo RESTRICTED). Fixed column verified here via shipped CLI,
including refusals by name. Writes docs/ci-gate.json."""
import copy
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
env = {**os.environ, "PYTHONPATH": os.path.join(ROOT, "src")}


def run(*args):
    r = subprocess.run([sys.executable, "-m", "sakangate", *args],
                       capture_output=True, text=True, env=env, cwd=ROOT)
    return r.returncode, (r.stdout + r.stderr).strip()


base = "examples/ci-gate/baseline.json"
reg = "examples/ci-gate/regressed.json"
out = {"legacy_0.5.0": {"gate_exit": 2, "assess_calibrated_exit": 0,
                        "assess_no_safety_exit": 0,
                        "p_upper_calibrated": 0.5926,
                        "p_upper_no_safety": 0.4923,
                        "aleppo_calibrated": "INSPECT_FIRST",
                        "aleppo_no_safety": "RESTRICTED"},
       "fixed_0.6.0": {}}
cases = [("identical", ["gate", "--baseline", base, "--candidate", base]),
         ("regressed", ["gate", "--baseline", base, "--candidate", reg]),
         ("missing_file", ["gate", "--baseline", base,
                           "--candidate", "examples/ci-gate/nope.json"])]
payload = json.load(open(os.path.join(ROOT, base)))["input"]
with tempfile.TemporaryDirectory() as tmp:
    def scenario(name, mutate):
        sc = {"input": copy.deepcopy(payload)}
        mutate(sc)
        path = os.path.join(tmp, name + ".json")
        json.dump(sc, open(path, "w"))
        return path
    refusals = {
        "different_districts": scenario(
            "districts", lambda sc: sc["input"]["districts"][0].update(fragility=0.1)),
        "unknown_key": scenario("unknown", lambda sc: sc.update(no_saftey=True)),
        "no_safety_not_bool": scenario(
            "bool", lambda sc: sc.update(no_safety="yes")),
        "missing_input": scenario("noinput", lambda sc: sc.pop("input")),
    }
    for name, path in refusals.items():
        cases.append((name, ["gate", "--baseline", base, "--candidate", path]))
    for name, args in cases:
        code, text = run(*args)
        out["fixed_0.6.0"][name] = {"exit": code, "output": text}
json.dump(out, open(os.path.join(ROOT, "docs/ci-gate.json"), "w"), indent=2)
print(json.dumps(out, indent=2))
