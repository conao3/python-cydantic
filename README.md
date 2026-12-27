<p align="center"><img src="docs/assets/banner.png" alt="cydantic: Generate JSON schemas and validate data with Pydantic models in your terminal" width="880"></p>
<p align="center"><strong>Generate JSON schemas and validate data with Pydantic models in your terminal</strong></p>
<p align="center"><a href="LICENSE"><img src="https://img.shields.io/github/license/conao3/python-cydantic" alt="License"></a> <a href="https://github.com/conao3/python-cydantic/stargazers"><img src="https://img.shields.io/github/stars/conao3/python-cydantic?style=flat" alt="GitHub stars"></a></p>
<p align="center"><a href="#installation">Installation</a> | <a href="#quick-start">Quick Start</a> | <a href="#documentation">Documentation</a> | <a href="#license">License</a></p>

Validating JSON or YAML files against Pydantic models from shell scripts or CI pipelines usually requires writing ad-hoc Python wrapper scripts. cydantic exposes Pydantic model validation, sample generation, and JSON Schema export as direct terminal commands for Python 3.12 and newer.

## Installation

Install with `pipx`:

```bash
pipx install cydantic
```

Or with `pip`:

```bash
pip install cydantic
```

## Quick Start

Define a Pydantic model in `schema.py`:

```python
from pydantic import BaseModel


class Config(BaseModel):
    host: str = "localhost"
    port: int = 8080
```

Generate sample data, validate input files or standard input, and export JSON Schema:

```bash
cydantic generate -s schema.py -m Config -f json
cydantic validate -s schema.py -i input.json
cat input.json | cydantic validate -s schema.py --stdin
cydantic export-schema -s schema.py -m Config
```

Sample output from `cydantic generate -s schema.py -m Config -f yaml`:

```yaml
host: localhost
port: 8080
```

Security note: cydantic imports and executes the target Python schema file locally. Run it only against trusted schema files.

## Capabilities

- `generate`: emit JSON or YAML templates (`-f json|yaml`) from a Pydantic model
- `validate`: validate JSON or YAML payloads from a file (`-i`) or standard input (`--stdin`)
- `export-schema`: print standard JSON Schema definitions directly from model classes

## Documentation

See [docs/commands.md](docs/commands.md) for the full command reference, options, and exit codes.

## License

Apache-2.0. See [LICENSE](LICENSE) for details.
