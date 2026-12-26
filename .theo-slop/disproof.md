# Stage 2 independent disproof

Audited `0da607af951ef067fea87f27c3f76e7495477f1d`. **2 survived, 3 disproved, 1 vetoed** across four audit findings and two separate performance proposals. Only A1 and A2 warrant fixes.

Python 3.12.14 with the six locked dependency versions. All 34 unittest cases passed in 12.748 s. Reviewed both test modules, source, CLI entry point, README, API snapshot and workflow. No sleep calls or purge candidates. The two subprocess timeouts cap execution without delaying successful calls. The Victim-Sleep Veto Rule has no target.

## A1 (survived) - Schema reload uses stale bytecode

`src/cydantic/main.py:22-42`

Loaded a temporary BaseModel three times with bytecode writes enabled during loading. For x defaults 1, 2, 2 and mtimes 1700000000, 1700000000, 1700000001 the observed defaults were 1, 1, 2. The pyc existed on every load. A fresh module object still uses the timestamp and size cache in exec_module. All four commands use _load_model. The rollback test at tests/test_cydantic.py:320 changes size. Preserve path-derived names, registration for annotations and rollback on failure.

## A2 (survived) - Malformed UTF-8 can pass through stdin

`src/cydantic/main.py:80-89,126-131`

Piped a literal byte 0xff inside the extra string of a JSON object to validate --input-format json and inside the other string of an incompatible Leanpact report with counterexample {} to verify-counterexamples --leanpact. Used sample/schema01.py throughout. UTF-8 surrogateescape let both exit 0 with defaults and compatible respectively. Identical files failed decoding with exits 1 and 2 and empty stdout. The ignored field and discarded report metadata hide the surrogate. Check decoding before either path discards data. Preserve BOM handling, text streams and existing error statuses. Tests at tests/test_cydantic.py:168,258 and tests/test_schema_gate.py:244 miss malformed piped bytes.

## A3 (disproved) - Explicit JSON parser accepts extensions

`src/cydantic/main.py:85-90`

Confirmed NaN, Infinity and -Infinity in extra each exit 0 with the sample model. NaN in age exits 1 with a Pydantic finite_number error. The gate rejects NaN at Case 0 with exit 2. README.md:109-111 promises to disable YAML fallback, which json.loads does. The JSON mode test at tests/test_cydantic.py:122 checks that distinction. Strict constant rejection is explicit in schema_gate._payload and tests/test_schema_gate.py:109. Extending that policy to validate would change accepted inputs for consumers using Python JSON extensions. No demonstrated violation of the validation command's documented parser choice.

## A4 (disproved) - Defensive missing-key exception

`src/cydantic/schema_gate.py:40-67`

Confirmed the invariant for ordinary JSON strings. The first parse rejects duplicate keys and requires counterexample. The second pass decodes the same keys for the full member count. All six permutations of result, nested metadata containing a decoy key and `counter\u0065xample` returned the exact slice [1.2300,2e+4]. Missing keys already fail earlier as tested at tests/test_schema_gate.py:244. The final raise guards against parser divergence and prevents implicit None. Replacing it with an assertion changes failure handling for no demonstrated benefit. Retain the guard and raw slice.

## 10wh (vetoed) - Deferred imports break direct consumers

`.theo-slop/10wh.md`

Replayed the supplied 12 paired help runs with matching stdout and empty stderr. Median 6.461x, third smallest 5.997x. Importing prototype B without running main left canonical_json, export_schema and verify_counterexamples absent from cydantic.main. Calling load_json_or_yaml('a: b') raised NameError for yaml. The API snapshot records those re-exports and tests/test_cydantic.py:14,334 use direct imports and calls. The console entry point imports main before parsing. No API-preserving implementation was measured. The help result alone cannot justify the change.

## ci-wins (disproved) - Poetry install cache savings remain unverified

`.github/workflows/ci.yml`

The single Ubuntu job uses Python 3.14 and pipx install without a backend flag. The 33.514 s local difference used forced pip on 3.12. The default pair did not isolate pip caching. Neither measures hosted restore and save costs or establishes which backend consumes the cache. No verified net saving of at least one second. Leave the workflow and actions.lock unchanged.
