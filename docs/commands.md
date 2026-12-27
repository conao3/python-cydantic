# cydantic Command Reference

Command reference, requirements, and tests. See [README.md](../README.md).

## Command Reference

### generate

Generate a JSON schema from a Pydantic model.

| Option | Description |
|--------|-------------|
| `-s, --schema` | Path to Python file containing the model (required) |
| `-m, --model` | Model class name (default: `Model`) |
| `-f, --format` | Output format: `json` or `yaml` (default: `json`) |
| `-t, --type` | Schema type: `jsonschema` (the only supported type) |

### validate

Validate input data against a Pydantic model.

| Option | Description |
|--------|-------------|
| `-s, --schema` | Path to Python file containing the model (required) |
| `-m, --model` | Model class name (default: `Model`) |
| `-i, --input` | Read a UTF-8 file (use exactly one of `--input` or `--stdin`) |
| `--stdin` | Read standard input instead of a file |
| `--input-format` | Input parser: `auto`, `json`, or `yaml` (default: `auto`) |
| `-f, --format` | Output format: `json` or `yaml` (default: `json`) |

### export-schema

Export a Draft 2020-12 validation schema for a trusted Python module. Select
the class with `-m` or `--model` (default `Model`). The output is compact UTF-8
JSON with sorted object keys, validation aliases, and a trailing newline.

```bash
cydantic export-schema -s old.py > old.json
cydantic export-schema -s new.py > new.json
leanpact check --json old.json new.json > report.json
```

### verify-counterexamples

When Leanpact exits 1 with an `incompatible` report, replay its
`counterexample` against both models. The gate calls Pydantic's compiled
JSON decoder via `model_validate_json`, including custom validators and
coercion rules. Leanpact's diagnostic does not determine the result.

```bash
cydantic verify-counterexamples --old-schema old.py --new-schema new.py \
  --leanpact -i report.json
```

Omit `--leanpact` for raw JSON. Each UTF-8 file holds one value, including
arrays and null. Repeat `-i` or `--input` for several files, or use `--stdin`
for one document. Object keys must be unique. Both model names default to
`Model` and can be set independently.

```bash
echo '{"age":17}' | cydantic verify-counterexamples --stdin \
  --old-schema old.py --old-model Before --new-schema new.py --new-model After
```

The JSON report lists `cases` in input order with zero-based `index`,
`oldAccepted`, `newAccepted`, `oldErrors`, and `newErrors`. Each error includes
Pydantic's `type`, `msg`, and field location `loc`, such as `["people",0,"age"]`.
An empty location denotes the root.

| Exit | Result | Meaning |
|------|--------|---------|
| 0 | `compatible` | Both decoders accepted every supplied case. This does not prove compatibility for other inputs. |
| 1 | `breaking` | At least one case passed the old decoder and failed the new one. |
| 2 | `inconclusive` | The old decoder rejected at least one case and no break was confirmed. |

Usage, input, and model loading errors exit 2 with a diagnostic on stderr.
The library functions in `cydantic.schema_gate` accept model classes.
`export_schema(Model)` returns JSON text and
`verify_counterexamples(Before, After, ['{"age":17}'])` returns the report
as a dictionary. Pass `leanpact=True` for Leanpact reports.

## Requirements

- Python 3.12+
- Pydantic 2.x

## Tests

After installing the project and its dependencies, run the test suite:

```bash
poetry run python -m unittest discover -s tests -v
```

With pytest installed, run the same suite with `python -m pytest -q`.
The tests use local fixtures and do not require network access.
