# CLI reference

```
sakangate assess INPUT.json [--json] [--no-safety]
sakangate gate --baseline B.json --candidate C.json [--max-gate-drop 0]
               [--max-p-upper-drop-pp 2] [--max-scheduled-drop-pct 2]
               [--allow-protective-change] [--format text|json]
```

- `INPUT.json`: `mainshock {magnitude, depth_km, days_since}`,
  `aftershocks [{days_after, magnitude, distance_km, depth_km}]`,
  `districts [{name, distance_km, occupants, fragility, buildings}]`,
  optional `crews` (default 3), `buildings_per_crew_day` (default 25).
- Default output: human sheet — probability, safety upper bound, Omori
  expectations, per-district gate and completion day, day-by-day crew
  schedule, Arabic re-occupancy sheet, safety disclaimer.
- Aftershocks outside the training catalog contract (magnitude < 4.5 or
  `distance_km` > 300) are excluded before feature derivation, counted as
  `dropped_small` / `dropped_far` in the result, and printed on the sheet
  when non-zero (0.2.0; measured in `docs/catalog-extract.json`). A
  missing `distance_km` keeps the declared 75 km default.
- Exact-duplicate aftershock records (identical `days_after`,
  `magnitude`, `distance_km`, `depth_km`) are counted once and reported
  as `dropped_duplicates`, printed on the sheet when non-zero (0.3.0;
  measured in `docs/duplicate-identity.json`). Near-duplicates are not
  merged.
- District `name`s must be unique: the name is the district's identity
  on the sheet and crew schedule. Duplicates are refused with a named
  error (0.3.0).
- `--json`: full machine-readable result including the 21 features.
- `--no-safety`: gate on the raw probability instead of the κ-inflated
  upper bound. For analysis; not recommended for public announcements.

Exit code 0 on success, 2 when the input is refused (e.g. duplicate
district names), with the reason on stderr. The tool reads only the input file and the bundled
model JSON; it never touches the network.

- Text door (0.8.0): every JSON file the tool reads (assess input,
  gate scenarios, model artifact) is decoded strictly — duplicate
  keys at any depth (identical values too), `NaN`/`Infinity`
  constants, float overflow (`1e999`), integers over 30 digits,
  nesting over 100, invalid UTF-8 and lone surrogates are refused by
  name before scoring (assess exit 2; gate/model exit 3). Measured:
  `docs/text-door.json`.

- `gate` (0.6.0; gate contract 0.7.0): scenario files are
  `{input: <assessment payload>, no_safety?: bool}`. Scenario identity
  is the whole input payload minus an allowlist: only `crews` may
  differ in the input (plus `_`-prefixed metadata keys at any level)
  and `no_safety` at scenario level; any other difference — including
  `buildings_per_crew_day` (a throughput assumption, not a config
  decision; absent compares as its effective default 25), `date`, or an
  unknown key — is refused by differing path name, exit 3, before
  scoring. A genuine throughput change requires regenerating the
  baseline. Gate parameters are likewise validated before scoring and
  refused by name (exit 3): `--max-gate-drop` an integer ≥ 0,
  `--max-p-upper-drop-pp` / `--max-scheduled-drop-pct` finite numbers
  ≥ 0 (`nan`/`inf` refused; a large finite value is the explicit way
  to disable a threshold). Exit 1 with named violations when protection
  weakens beyond the thresholds, 0 on pass. Examples:
  `examples/ci-gate/`; measured contract: `docs/gate-contract.json`.

GitHub Action: `uses: sharifalmahmodi/sakangate@v0.8.0` with
`input: path/to/assessment.json` runs the assessment in CI, or with
`baseline:`/`candidate:` scenario paths runs the re-occupancy gate.
