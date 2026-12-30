"""Input contract for SakanGate assessment payloads (0.5.0).

Catalog (0.2.0), identity (0.3.0) and artifact (0.4.0) contracts closed
how extracts are filtered, deduplicated and how model.json is loaded —
but the assessment payload itself was trusted. Measured live on
unmodified 0.4.0 with 42 one-field corruptions of the real Turkey 2023
day-7 example (clean safety upper bound 0.5926, reference district
DO_NOT_REOCCUPY): 37 scored silently, 13 harmful, 5 unnamed crashes.
Worst: district fragility -0.5 flipped the reference gate to
REOCCUPY_MONITOR; a misspelled "district" key (or missing/empty
districts) printed an empty sheet with exit 0; crews=0/-2/true silently
became 1 crew and cut the schedule 3360 -> 560 buildings;
days_since=9999 dropped the upper bound to 0.1203 and downgraded the
gate; magnitude=true scored as M1.0. See docs/input-contract.json.

validate_payload() refuses a malformed payload whole, by field name,
before any scoring. Ranges are wide physical/planning bounds: they
catch corruption (sign flips, unit slips, string/bool coercion, typo
keys), not seismological implausibility. Declared residuals: keys
starting with "_" are operator metadata and ignored; aftershocks with
days_after > days_since are still excluded by derive() by design (no
future leakage), not refused; a fully in-range but wrong value (e.g.
fragility 0.1 typed for 0.9) cannot be detected by any contract.

Text door (0.8.0): every contract above validates an already-parsed
dict, but the three JSON text doors (assess input file, gate scenario
files, model artifact) used plain json.load — so the text could say
two things and only the last was scored. Measured live on unmodified
0.7.0 (Turkey 2023 day-7 control p_upper 0.5926, Aleppo
INSPECT_FIRST, scheduled 3360): duplicate district fragility
0.9-then-0.05 downgraded Aleppo to REOCCUPY_MONITOR with exit 0,
duplicate magnitude 7.8-then-3.5 cut p_upper to 0.5202, duplicate
crews 6-then-1 (also via an escaped key) cut the schedule to 560;
NaN/Infinity/1e999 in _-metadata scored; a 5000-digit integer,
depth-10000 nesting, invalid UTF-8 and a lone surrogate each crashed
with an unnamed traceback; a gate candidate with duplicate
no_safety true-then-false passed; model.json with duplicate
safety_kappa 1.0-then-1.5 loaded (checksum sees only the parsed
dict). strict_json_loads() now decodes every text door: duplicate
keys at any depth (identical values too — the text is ambiguous),
NaN/Infinity constants, float overflow (1e999), integers over 30
digits, nesting over 100, invalid UTF-8 and lone surrogates are
refused by name before any contract or scoring runs. Declared
residuals: dict-API callers bypass the text door by construction
(the parsed-dict contracts still apply); the digit/depth limits
apply inside _-metadata too. See docs/text-door.json.
"""
import datetime
import json
import math

TOP_KEYS = {"mainshock", "aftershocks", "districts", "crews",
            "buildings_per_crew_day", "date"}
MAINSHOCK_KEYS = {"magnitude", "depth_km", "days_since"}
AFTERSHOCK_KEYS = {"days_after", "magnitude", "distance_km", "depth_km"}
DISTRICT_KEYS = {"name", "distance_km", "occupants", "fragility", "buildings"}


class InputContractError(ValueError):
    """Payload refused by the 0.5.0 input contract; message names the field."""


def _fail(field, why):
    raise InputContractError(f"{field}: {why}")


MAX_JSON_DEPTH = 100
MAX_JSON_INT_DIGITS = 30


def strict_json_loads(data, source="input"):
    """Decode JSON text at a text door, refusing ambiguity by name (0.8.0).

    `data` is bytes (decoded as strict UTF-8) or str. Raises
    InputContractError naming the defect; callers map it to their
    existing exit code (assess 2, gate 3, model artifact 3). Valid
    documents parse to exactly what json.loads produced before.
    """
    if isinstance(data, (bytes, bytearray)):
        try:
            text = bytes(data).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise InputContractError(
                f"{source}: not valid UTF-8 ({exc}); re-save the file "
                "as UTF-8 JSON") from None
    else:
        text = data

    # Depth pre-scan (string-aware): json's own recursion limit would
    # otherwise crash unnamed on deeply nested text.
    depth = 0
    in_string = escaped = False
    for ch in text:
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
        elif ch in "[{":
            depth += 1
            if depth > MAX_JSON_DEPTH:
                raise InputContractError(
                    f"{source}: JSON nesting deeper than "
                    f"{MAX_JSON_DEPTH} levels refused (text door)")
        elif ch in "]}":
            depth -= 1

    def no_duplicates(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise InputContractError(
                    f"{source}: duplicate key {key!r} — the file says "
                    "two things and only the last would be scored; "
                    "keep one value per key")
            obj[key] = value
        return obj

    def no_constant(name):
        raise InputContractError(
            f"{source}: {name} is not valid JSON and is refused at "
            "the text door (write a finite number)")

    def finite_float(token):
        value = float(token)
        if not math.isfinite(value):
            raise InputContractError(
                f"{source}: number {token[:32]} overflows to infinity "
                "and is refused at the text door")
        return value

    def bounded_int(token):
        if len(token.lstrip("-")) > MAX_JSON_INT_DIGITS:
            raise InputContractError(
                f"{source}: integer with more than "
                f"{MAX_JSON_INT_DIGITS} digits refused at the text "
                "door (oversized integer)")
        return int(token)

    try:
        parsed = json.loads(text, object_pairs_hook=no_duplicates,
                            parse_constant=no_constant,
                            parse_float=finite_float,
                            parse_int=bounded_int)
    except InputContractError:
        raise
    except json.JSONDecodeError as exc:
        raise InputContractError(
            f"{source}: not valid JSON ({exc})") from None
    except RecursionError:
        raise InputContractError(
            f"{source}: JSON nesting too deep (text door)") from None

    def check_strings(value):
        if isinstance(value, str):
            if any(0xD800 <= ord(c) <= 0xDFFF for c in value):
                raise InputContractError(
                    f"{source}: lone surrogate in a string refused at "
                    "the text door (it cannot be printed or encoded "
                    "as UTF-8)")
        elif isinstance(value, dict):
            for k, v in value.items():
                check_strings(k)
                check_strings(v)
        elif isinstance(value, list):
            for v in value:
                check_strings(v)

    check_strings(parsed)
    return parsed


def _check_keys(obj, allowed, field):
    if not isinstance(obj, dict):
        _fail(field, f"must be an object, got {type(obj).__name__}")
    unknown = sorted(k for k in obj
                     if k not in allowed and not str(k).startswith("_"))
    if unknown:
        _fail(field, "unknown key(s) " + ", ".join(repr(k) for k in unknown)
              + " (misspelled field? keys starting with _ are metadata)")


def _number(value, field, lo, hi, lo_open=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _fail(field, f"must be a number, got {value!r}")
    v = float(value)
    if not math.isfinite(v):
        _fail(field, f"must be finite, got {value!r}")
    if v < lo or (lo_open and v == lo) or v > hi:
        _fail(field, f"{v:g} outside allowed range "
                     f"{'(' if lo_open else '['}{lo:g}, {hi:g}]")
    return v


def _integer(value, field, lo, hi):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _fail(field, f"must be an integer, got {value!r}")
    if isinstance(value, float):
        if not math.isfinite(value) or value != int(value):
            _fail(field, f"must be a whole number, got {value!r}")
        value = int(value)
    if value < lo or value > hi:
        _fail(field, f"{value} outside allowed range [{lo}, {hi}]")
    return value


def _required(obj, key, field):
    if key not in obj:
        _fail(f"{field}.{key}" if field else key, "missing required field")
    return obj[key]


def validate_payload(payload):
    """Refuse a malformed assessment payload by field name (0.5.0).

    Returns the payload unchanged when valid; assess() then scores
    exactly as before, so clean inputs are bit-identical to 0.4.0.
    """
    _check_keys(payload, TOP_KEYS, "payload")
    main = _required(payload, "mainshock", "")
    _check_keys(main, MAINSHOCK_KEYS, "mainshock")
    _number(_required(main, "magnitude", "mainshock"),
            "mainshock.magnitude", 3.0, 10.5)
    _number(_required(main, "depth_km", "mainshock"),
            "mainshock.depth_km", 0.0, 700.0)
    _number(_required(main, "days_since", "mainshock"),
            "mainshock.days_since", 0.0, 365.0, lo_open=True)

    aftershocks = payload.get("aftershocks", [])
    if not isinstance(aftershocks, list):
        _fail("aftershocks", f"must be a list, got {type(aftershocks).__name__}")
    for i, a in enumerate(aftershocks):
        f = f"aftershocks[{i}]"
        _check_keys(a, AFTERSHOCK_KEYS, f)
        _number(_required(a, "days_after", f), f"{f}.days_after", 0.0, 3650.0)
        _number(_required(a, "magnitude", f), f"{f}.magnitude", -2.0, 10.5)
        if "distance_km" in a:
            _number(a["distance_km"], f"{f}.distance_km", 0.0, 20000.0)
        if "depth_km" in a:
            _number(a["depth_km"], f"{f}.depth_km", 0.0, 700.0)

    districts = _required(payload, "districts", "")
    if not isinstance(districts, list) or not districts:
        _fail("districts", "must be a non-empty list — an assessment with "
                           "no districts prints an empty sheet families "
                           "could mistake for an all-clear")
    for i, d in enumerate(districts):
        f = f"districts[{i}]"
        _check_keys(d, DISTRICT_KEYS, f)
        name = _required(d, "name", f)
        if not isinstance(name, str) or not name.strip():
            _fail(f"{f}.name", f"must be a non-empty string, got {name!r}")
        _number(_required(d, "distance_km", f), f"{f}.distance_km", 0.0, 2000.0)
        _number(_required(d, "occupants", f), f"{f}.occupants", 0.0, 1e9)
        _number(_required(d, "fragility", f), f"{f}.fragility", 0.0, 1.0)
        _integer(_required(d, "buildings", f), f"{f}.buildings", 0, 10_000_000)

    if "crews" in payload:
        _integer(payload["crews"], "crews", 1, 100_000)
    if "buildings_per_crew_day" in payload:
        _integer(payload["buildings_per_crew_day"],
                 "buildings_per_crew_day", 1, 1_000_000)
    if "date" in payload and payload["date"] is not None:
        date = payload["date"]
        if not isinstance(date, str):
            _fail("date", f"must be a YYYY-MM-DD string, got {date!r}")
        try:
            parsed = datetime.date.fromisoformat(date)
        except ValueError:
            _fail("date", f"not a real YYYY-MM-DD date: {date!r}")
        if parsed.isoformat() != date:
            _fail("date", f"must be YYYY-MM-DD, got {date!r}")
    return payload
