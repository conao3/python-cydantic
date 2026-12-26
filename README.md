<p align="center"><img src="docs/assets/banner.png" alt="cydantic: Generate JSON schemas and validate data with Pydantic models in your terminal" width="880"></p>

<p align="center"><strong>Generate JSON schemas and validate data with Pydantic models in your terminal</strong></p>

<p align="center"><a href="LICENSE"><img src="https://img.shields.io/github/license/conao3/python-cydantic" alt="License"></a> <a href="https://github.com/conao3/python-cydantic/stargazers"><img src="https://img.shields.io/github/stars/conao3/python-cydantic?style=flat" alt="GitHub stars"></a></p>

<p align="center"><a href="#installation">Installation</a> | <a href="#quick-start">Quick Start</a> | <a href="#command-reference">Command Reference</a> | <a href="#license">License</a></p>

<h1>cydantic</h1>

A lightweight CLI tool for working with Pydantic models. Generate JSON schemas and validate data directly from the command line.

## Features

- **Schema Generation**: Export JSON schemas from Pydantic models
- **Data Validation**: Validate JSON or YAML from a file or standard input against Pydantic models
- **Multiple Formats**: Output in JSON or YAML format

## Installation

### From PyPI (Recommended)

Install using [pipx](https://pipx.pypa.io/stable/) for isolated CLI tool management:

```bash
pipx install cydantic
```

### From Source

```bash
poetry install
```

## Quick Start

### Define a Pydantic Model

Create a Python file with your Pydantic model (e.g., `schema.py`):

```python
import pydantic

class Model(pydantic.BaseModel):
    name: str = "John Doe"
    age: int = 20
```

### Generate JSON Schema

```bash
$ cydantic generate -s sample/schema01.py
{
  "properties": {
    "name": {
      "default": "John Doe",
      "title": "Name",
      "type": "string"
    },
    "age": {
      "default": 20,
      "title": "Age",
      "type": "integer"
    }
  },
  "title": "Model",
  "type": "object"
}
```

Use `--format yaml` for YAML output:

```bash
$ cydantic generate -s sample/schema01.py --format yaml
properties:
  age:
    default: 20
    title: Age
    type: integer
  name:
    default: John Doe
    title: Name
    type: string
title: Model
type: object
```

### Validate Input Data

Validate a UTF-8 JSON or YAML file against your schema:

```bash
$ cydantic validate -s sample/schema01.py -f yaml -i sample/inpt01.json
age: 20
name: conao3

$ cydantic validate -s sample/schema01.py -f yaml -i sample/inpt02.json
age: 18
name: conao3
```

To read from a pipe, use `--stdin` instead of `--input`:

```bash
printf '%s\n' '{"name":"conao3","age":18}' |
  cydantic validate -s sample/schema01.py --stdin --input-format json
```

By default, validation tries JSON first, then YAML. Use `--input-format json`
to prevent fallback to YAML, or `--input-format yaml` to always use YAML.
This option is independent of the output format (`--format`).

Input, validation, and output errors go to standard error (exit status 1), so
standard output is still safe to pipe to another command. For example, the invalid age
in `sample/inpt03.json` is reported under `age` with Pydantic's `int_parsing`
error. CLI usage errors have exit status 2.

Only use trusted Python schema files: all commands execute the file to load
its model.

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

## License

Apache-2.0
