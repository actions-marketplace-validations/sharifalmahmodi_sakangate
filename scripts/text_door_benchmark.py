#!/usr/bin/env python3
"""Text-door benchmark (0.8.0). Legacy measured live on unmodified
0.7.0, 2026-12-30, by feeding mutated *text* of the shipped Turkey
2023 day-7 example / ci-gate baseline / model.json through the three
JSON text doors (assess input, gate scenario, model artifact), all of
which used plain json.load: the parsed-dict contracts (0.4.0-0.7.0)
never saw what the text actually said.

Legacy 0.7.0 (control: p_upper 0.5926, Aleppo INSPECT_FIRST,
scheduled 3360, exit 0):
  * duplicate district "fragility": 0.9 then 0.05 -> last wins silently,
    Aleppo INSPECT_FIRST -> REOCCUPY_MONITOR, exit 0.
  * duplicate mainshock "magnitude": 7.8 then 3.5 -> p_upper
    0.5926 -> 0.5202, exit 0.
  * duplicate "crews": 6 then 1 (also via escaped key "\\u0063rews")
    -> scheduled 3360 -> 560, exit 0.
  * NaN / Infinity / -Infinity / 1e999 in a "_"-metadata key -> exit 0
    (in a known field the 0.5.0 contract already refused them, exit 2).
  * 5000-digit integer -> unnamed ValueError traceback, exit 1
    (assess and gate). Depth-10000 nesting -> RecursionError, exit 1.
    Invalid UTF-8 -> UnicodeDecodeError traceback, exit 1 (all three
    doors). Lone surrogate in a district name -> UnicodeEncodeError
    traceback at print time, exit 1.
  * gate candidate with duplicate "no_safety": true then false ->
    PASS, exit 0; duplicate identical "crews": 6, "crews": 6 -> PASS.
  * model.json duplicate "safety_kappa": 1.0 then 1.5 -> loaded
    (checksum matches the parsed dict); weak-last and NaN/deep extras
    were caught by the sha256, invalid UTF-8 crashed unnamed.

Pre-registered bars for 0.8.0, fixed before the fix was written:
  B1  assess door: duplicate keys at any depth (fragility, magnitude,
      crews, escaped-key, identical-value) refused by key name,
      exit 2, no traceback.
  B2  assess door: NaN/Infinity/-Infinity/1e999 constants, oversized
      integer, depth > 100 nesting, invalid UTF-8 and lone surrogates
      refused by name, exit 2, no traceback.
  B3  gate door: duplicate no_safety (both orders), duplicate crews,
      NaN metadata, oversized integer, deep nesting, invalid UTF-8
      in the candidate refused by name, exit 3, no traceback.
  B4  model door: duplicate safety_kappa (both orders), NaN extra,
      deep nesting, oversized integer, invalid UTF-8 refused as
      ModelContractError by name; shipped model loads, fingerprint
      unchanged.
  B5  controls unchanged byte-for-byte vs 0.7.0: Turkey assess --json
      and sheet stdout sha256, Morocco assess --json sha256, gate
      baseline-vs-baseline stdout sha256, regressed still fails;
      valid metadata / Arabic name / surrogate-pair name / depth-50
      metadata / 30-digit metadata integer still accepted.

Writes docs/text-door.json; exits 1 if any bar fails."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "src"))
from sakangate.model import (ModelContractError, load_model,  # noqa: E402
                             model_fingerprint)

TURKEY = open(os.path.join(ROOT, "examples/turkey-2023-day7.json"),
              encoding="utf-8").read()
BASELINE = open(os.path.join(ROOT, "examples/ci-gate/baseline.json"),
                encoding="utf-8").read()
MODEL = open(os.path.join(ROOT, "src/sakangate/data/model.json"),
             encoding="utf-8").read()
TMP = tempfile.mkdtemp(prefix="sakangate-text-door-")
ENV = dict(os.environ, PYTHONPATH=os.path.join(ROOT, "src"))


def run_cli(name, data, args):
    path = os.path.join(TMP, name)
    mode = "wb" if isinstance(data, bytes) else "w"
    with open(path, mode) as fh:
        fh.write(data)
    argv = [a.replace("{f}", path) for a in args]
    r = subprocess.run([sys.executable, "-m", "sakangate"] + argv,
                       capture_output=True, env=ENV)
    return {"exit": r.returncode,
            "stdout_sha256": hashlib.sha256(r.stdout).hexdigest(),
            "stderr": r.stderr.decode("utf-8", "replace").strip()[-300:]}


def assess(name, data):
    return run_cli(name, data, ["assess", "{f}", "--json"])


def gate(name, data):
    return run_cli(name, data, ["gate", "--baseline",
                                os.path.join(ROOT, "examples/ci-gate/"
                                                   "baseline.json"),
                                "--candidate", "{f}"])


def refused(result, exit_code, needle):
    return (result["exit"] == exit_code and needle in result["stderr"]
            and "Traceback" not in result["stderr"])


out = {"legacy_0.7.0": {
           "control": {"p_upper": 0.5926, "aleppo": "INSPECT_FIRST",
                       "scheduled_buildings": 3360, "exit": 0},
           "duplicate_fragility_0.9_then_0.05":
               "exit 0, Aleppo INSPECT_FIRST->REOCCUPY_MONITOR",
           "duplicate_magnitude_7.8_then_3.5":
               "exit 0, p_upper 0.5926->0.5202",
           "duplicate_crews_6_then_1_plain_and_escaped_key":
               "exit 0, scheduled 3360->560",
           "nan_infinity_overflow_in_metadata": "exit 0 (all four)",
           "known_field_nan_and_1e999": "already refused exit 2 (0.5.0)",
           "integer_5000_digits": "unnamed ValueError traceback, exit 1",
           "nesting_depth_10000": "RecursionError traceback, exit 1",
           "invalid_utf8": "UnicodeDecodeError traceback, exit 1 "
                           "(assess, gate, model)",
           "lone_surrogate_district_name":
               "UnicodeEncodeError traceback at print, exit 1",
           "gate_duplicate_no_safety_true_then_false": "PASS, exit 0",
           "gate_duplicate_identical_crews": "PASS, exit 0",
           "model_duplicate_kappa_1.0_then_1.5":
               "loaded (sha256 matches parsed dict)",
           "model_weak_last_nan_deep_extras":
               "already caught by sha256 (0.4.0)"},
       "fixed_0.8.0": {}}
fixed = out["fixed_0.8.0"]

# B1: assess-door duplicates refused by key name, exit 2.
b1_cases = {
    "duplicate_fragility": TURKEY.replace(
        '"fragility": 0.9', '"fragility": 0.9, "fragility": 0.05', 1),
    "duplicate_magnitude": TURKEY.replace(
        '"magnitude": 7.8,', '"magnitude": 7.8, "magnitude": 3.5,', 1),
    "duplicate_crews": TURKEY.replace(
        '"crews": 6', '"crews": 6, "crews": 1', 1),
    "duplicate_crews_escaped_key": TURKEY.replace(
        '"crews": 6', '"crews": 6, "\\u0063rews": 1', 1),
    "duplicate_identical_crews": TURKEY.replace(
        '"crews": 6', '"crews": 6, "crews": 6', 1),
}
fixed["B1_assess_duplicates"] = {
    k: assess(k + ".json", v) for k, v in b1_cases.items()}
b1 = all(refused(v, 2, "duplicate key")
         for v in fixed["B1_assess_duplicates"].values())

# B2: assess-door constants / oversized / deep / utf8 / surrogate.
b2_cases = {
    "nan_metadata": (TURKEY.replace('"mainshock"', '"_probe": NaN, '
                                    '"mainshock"', 1), "NaN"),
    "infinity_metadata": (TURKEY.replace(
        '"mainshock"', '"_probe": Infinity, "mainshock"', 1), "Infinity"),
    "neg_infinity_metadata": (TURKEY.replace(
        '"mainshock"', '"_probe": -Infinity, "mainshock"', 1), "Infinity"),
    "overflow_1e999_metadata": (TURKEY.replace(
        '"mainshock"', '"_probe": 1e999, "mainshock"', 1), "1e999"),
    "integer_5000_digits": (TURKEY.replace(
        '"mainshock"', '"_probe": ' + "9" * 5000 + ', "mainshock"', 1),
        "integer"),
    "nesting_depth_10000": (TURKEY.replace(
        '"mainshock"', '"_probe": ' + "[" * 10000 + "]" * 10000 +
        ', "mainshock"', 1), "nesting"),
    "nesting_depth_101": (TURKEY.replace(
        '"mainshock"', '"_probe": ' + "[" * 101 + "]" * 101 +
        ', "mainshock"', 1), "nesting"),
    "invalid_utf8": (b'{"mainshock": {"magnitude": 7.8, "depth_km": 10,'
                     b' "days_since": 7}, "districts": [{"name": "X\xff",'
                     b' "distance_km": 1, "occupants": 1, "fragility":'
                     b' 0.5, "buildings": 1}]}', "UTF-8"),
    "lone_surrogate_name": (TURKEY.replace(
        '"Aleppo (Syria)"', '"Aleppo \\ud800"', 1), "surrogate"),
}
fixed["B2_assess_text"] = {k: assess(k + ".json", v[0])
                           for k, v in b2_cases.items()}
b2 = all(refused(fixed["B2_assess_text"][k], 2, needle)
         for k, (_, needle) in b2_cases.items())

# B3: gate-door candidate text refused by name, exit 3.
b3_cases = {
    "duplicate_no_safety_true_then_false": (
        BASELINE.rstrip()[:-1] +
        ', "no_safety": true, "no_safety": false}', "duplicate key"),
    "duplicate_no_safety_false_then_true": (
        BASELINE.rstrip()[:-1] +
        ', "no_safety": false, "no_safety": true}', "duplicate key"),
    "duplicate_identical_crews": (BASELINE.replace(
        '"crews": 6', '"crews": 6, "crews": 6', 1), "duplicate key"),
    "nan_metadata": (BASELINE.replace(
        '"input"', '"_probe": NaN, "input"', 1), "NaN"),
    "integer_5000_digits": ('{"_probe": ' + "9" * 5000 +
                            ', "input": {}}', "integer"),
    "nesting_depth_10000": ('{"_probe": ' + "[" * 10000 + "]" * 10000 +
                            ', "input": {}}', "nesting"),
    "invalid_utf8": (b'{"input": {"x": "\xff"}}', "UTF-8"),
}
fixed["B3_gate_text"] = {k: gate(k + ".json", v[0])
                         for k, v in b3_cases.items()}
b3 = all(refused(fixed["B3_gate_text"][k], 3, needle)
         for k, (_, needle) in b3_cases.items())

# B4: model door refused as ModelContractError by name.
b4_cases = {
    "duplicate_kappa_1.0_then_1.5": (
        MODEL.replace('"safety_kappa": 1.5',
                      '"safety_kappa": 1.0, "safety_kappa": 1.5'),
        "duplicate key"),
    "duplicate_kappa_1.5_then_1.0": (
        MODEL.replace('"safety_kappa": 1.5',
                      '"safety_kappa": 1.5, "safety_kappa": 1.0'),
        "duplicate key"),
    "nan_trained_on_extra": (MODEL.replace(
        '"trained_on": {', '"trained_on": {"_probe": NaN,'), "NaN"),
    "deep_trained_on_extra": (MODEL.replace(
        '"trained_on": {',
        '"trained_on": {"_probe": ' + "[" * 10000 + "]" * 10000 + ","),
        "nesting"),
    "integer_5000_digits": (MODEL.replace(
        '"trained_on": {',
        '"trained_on": {"_probe": ' + "9" * 5000 + ","), "integer"),
    "invalid_utf8": (b'{"x": "\xff"}', "UTF-8"),
}
fixed["B4_model_text"] = {}
for name, (data, needle) in b4_cases.items():
    path = os.path.join(TMP, "model_" + name + ".json")
    with open(path, "wb" if isinstance(data, bytes) else "w") as fh:
        fh.write(data)
    try:
        load_model(path)
        fixed["B4_model_text"][name] = {"outcome": "loaded"}
    except ModelContractError as exc:
        fixed["B4_model_text"][name] = {"outcome": "refused",
                                        "error": str(exc)[:300]}
    except Exception as exc:  # unnamed crash = bar failure, recorded
        fixed["B4_model_text"][name] = {
            "outcome": "unnamed " + type(exc).__name__,
            "error": str(exc)[:200]}
shipped = load_model()
fixed["B4_shipped_fingerprint"] = model_fingerprint(shipped)
b4 = (all(fixed["B4_model_text"][k]["outcome"] == "refused"
          and needle in fixed["B4_model_text"][k]["error"]
          for k, (_, needle) in b4_cases.items())
      and fixed["B4_shipped_fingerprint"] == "f96be1c0fe1dc680")

# B5: controls byte-identical to 0.7.0 + valid text still accepted.
controls = {
    "turkey_assess_json": run_cli(
        "c1.json", TURKEY, ["assess", "{f}", "--json"]),
    "turkey_assess_sheet": run_cli("c2.json", TURKEY, ["assess", "{f}"]),
    "morocco_assess_json": run_cli(
        "c3.json",
        open(os.path.join(ROOT, "examples/morocco-2023-day7.json"),
             encoding="utf-8").read(), ["assess", "{f}", "--json"]),
    "gate_baseline_vs_baseline": gate("c4.json", BASELINE),
    "gate_regressed": run_cli(
        "c5.json", BASELINE,
        ["gate", "--baseline", "{f}", "--candidate",
         os.path.join(ROOT, "examples/ci-gate/regressed.json")]),
    "valid_metadata_depth50_bigint30": assess("c6.json", TURKEY.replace(
        '"mainshock"',
        '"_probe": {"deep": ' + "[" * 50 + "1" + "]" * 50 +
        ', "n": ' + "9" * 30 + '}, "mainshock"', 1)),
    "arabic_and_emoji_pair_name": assess("c7.json", TURKEY.replace(
        '"Aleppo (Syria)"',
        '"\\u062d\\u0644\\u0628 \\ud83d\\ude00"', 1)),
}
expected = {
    "turkey_assess_json": (0, "f69b8c740c8beb18cfa25b578e03393748988be3"
                              "f851161a84f8b5317fd7a310"),
    "turkey_assess_sheet": (0, "14d487199c8959442dbf5ae89fda782e7f0c18c"
                               "891caca5d06357e182572433a"),
    "morocco_assess_json": (0, "27794193abcf5eff3db97932018e5377b011f68"
                               "615fb38eaa49637377b2a4391"),
    "gate_baseline_vs_baseline": (0, "487817be0504062d27b657dd19e2801d3"
                                     "aa5cf6abaeb587482455cf01b9a0a9f"),
    "gate_regressed": (1, None),
    "valid_metadata_depth50_bigint30": (0, None),
    "arabic_and_emoji_pair_name": (0, None),
}
fixed["B5_controls"] = controls
b5 = all(controls[k]["exit"] == code
         and (sha is None or controls[k]["stdout_sha256"] == sha)
         for k, (code, sha) in expected.items())

bars = {"B1": b1, "B2": b2, "B3": b3, "B4": b4, "B5": b5}
out["bars"] = bars
out["residuals"] = [
    "identical-value duplicates are refused too: the text is "
    "ambiguous even when both copies agree today",
    "dict-API callers (assess(payload), compare_scenarios, "
    "validate_model on an already-parsed dict) bypass the text door "
    "by construction; the parsed-dict contracts still apply",
    "integers over 30 digits and nesting over 100 are refused at "
    "the text door even inside _-metadata",
    "headline LOSO metrics unchanged, not re-run",
]
with open(os.path.join(ROOT, "docs/text-door.json"), "w",
          encoding="utf-8") as fh:
    json.dump(out, fh, indent=2, ensure_ascii=False)
    fh.write("\n")
for name, ok in bars.items():
    print(f"{name}: {'PASS' if ok else 'FAIL'}")
print("text-door benchmark:", "ALL BARS PASS" if all(bars.values())
      else "BARS FAILED")
sys.exit(0 if all(bars.values()) else 1)
