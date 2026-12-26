import argparse
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import sys
from types import CodeType, ModuleType
from typing import Any

import pydantic
import yaml
from pydantic_core import PydanticSerializationError

from cydantic.schema_gate import canonical_json, export_schema, verify_counterexamples


class CydanticError(Exception):
    """An expected CLI failure."""


class _UncachedSourceLoader(importlib.machinery.SourceFileLoader):
    """Compile every load: bytecode can miss an edit with equal size and mtime."""

    def get_code(self, fullname: str) -> CodeType:
        return self.source_to_code(self.get_data(self.path), self.path)


def load_module_from_path(path: str) -> ModuleType:
    absolute_path = pathlib.Path(path).absolute()
    name = '_cydantic_schema_' + hashlib.sha256(os.fsencode(absolute_path)).hexdigest()
    spec = importlib.util.spec_from_file_location(name, absolute_path)
    if spec is None or spec.loader is None:
        raise ImportError(f'Failed to load module from path: {path}')

    if isinstance(spec.loader, importlib.machinery.SourceFileLoader):
        spec.loader = _UncachedSourceLoader(name, spec.loader.path)
    module = importlib.util.module_from_spec(spec)
    previous = sys.modules.get(name)
    # Dataclasses and Pydantic can resolve annotations through sys.modules.
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        if previous is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = previous
        raise

    return module


def load_json_or_yaml(content: str) -> Any:
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        return yaml.safe_load(content)


def output_object(obj: object, format: str) -> str:
    if format == 'json':
        return json.dumps(obj, indent=2, ensure_ascii=False)

    if format == 'yaml':
        return yaml.safe_dump(obj, allow_unicode=True).strip()

    raise ValueError(f'Unknown format: {format}')


def _load_model(path: str, name: str) -> type[pydantic.BaseModel]:
    try:
        module = load_module_from_path(path)
    except Exception as error:
        raise CydanticError(f'Cannot load schema {path!r}: {error}') from error

    model = getattr(module, name, None)
    if not isinstance(model, type) or not issubclass(model, pydantic.BaseModel):
        raise CydanticError(
            f'Schema {path!r} does not define a Pydantic model {name!r}'
        )
    return model


def _read_stdin() -> str:
    # Some locales make stdin hide malformed bytes with surrogateescape.
    data = sys.stdin.read().encode('utf-8', 'surrogateescape')
    return data.decode('utf-8-sig')


def _read_input(args: argparse.Namespace) -> Any:
    use_stdin = getattr(args, 'stdin', False)
    source = 'stdin' if use_stdin else repr(args.input)
    try:
        content = (
            _read_stdin()
            if use_stdin
            else pathlib.Path(args.input).read_text(encoding='utf-8-sig')
        )
        input_format = getattr(args, 'input_format', 'auto')
        if input_format == 'json':
            return json.loads(content)
        if input_format == 'yaml':
            return yaml.safe_load(content)
        return load_json_or_yaml(content)
    except Exception as error:
        # PyYAML constructors leak ValueError, KeyError and AttributeError.
        raise CydanticError(f'Cannot read input from {source}: {error}') from error


def _write_output(obj: object, format: str) -> None:
    try:
        print(output_object(obj, format))
    except (TypeError, ValueError, RecursionError, yaml.YAMLError) as error:
        raise CydanticError(f'Cannot write {format} output: {error}') from error


def command_validate(args: argparse.Namespace) -> None:
    model = _load_model(args.schema, args.model)
    obj = model.model_validate(_read_input(args))
    try:
        data = obj.model_dump(mode='json', by_alias=True)
    except ValueError as error:
        raise CydanticError(f'Cannot write {args.format} output: {error}') from error
    _write_output(data, args.format)


def command_generate(args: argparse.Namespace) -> None:
    model = _load_model(args.schema, args.model)
    model_schema = model.model_json_schema(by_alias=True)
    _write_output(model_schema, args.format)


def command_export_schema(args: argparse.Namespace) -> None:
    print(export_schema(_load_model(args.schema, args.model)))


def command_verify(args: argparse.Namespace) -> int:
    old = _load_model(args.old_schema, args.old_model)
    new = _load_model(args.new_schema, args.new_model)
    documents = (
        [_read_stdin()]
        if args.stdin
        else (pathlib.Path(path).read_text(encoding='utf-8-sig') for path in args.input)
    )
    report = verify_counterexamples(old, new, documents, leanpact=args.leanpact)
    print(canonical_json(report))
    return {'compatible': 0, 'breaking': 1, 'inconclusive': 2}[report['result']]


def parse_args() -> tuple[argparse.ArgumentParser, argparse.Namespace]:
    parser = argparse.ArgumentParser(
        description='Generate JSON schemas and validate data with Pydantic models.',
    )
    subparsers = parser.add_subparsers()

    parser_validate = subparsers.add_parser('validate', help='validate input data')
    parser_validate.set_defaults(handler=command_validate)
    parser_validate.add_argument('-s', '--schema', required=True)
    parser_validate.add_argument('-m', '--model', default='Model')
    inputs = parser_validate.add_mutually_exclusive_group(required=True)
    inputs.add_argument('-i', '--input', help='read data from this UTF-8 file')
    inputs.add_argument(
        '--stdin', action='store_true', help='read data from standard input'
    )
    parser_validate.add_argument(
        '--input-format',
        choices=['auto', 'json', 'yaml'],
        default='auto',
        help='parse as JSON, YAML, or try JSON first (default: auto)',
    )
    parser_validate.add_argument(
        '-f', '--format', choices=['json', 'yaml'], default='json'
    )

    parser_generate = subparsers.add_parser('generate', help='generate a JSON schema')
    parser_generate.set_defaults(handler=command_generate)
    parser_generate.add_argument('-s', '--schema', required=True)
    parser_generate.add_argument('-m', '--model', default='Model')
    parser_generate.add_argument(
        '-t', '--type', choices=['jsonschema'], default='jsonschema'
    )
    parser_generate.add_argument(
        '-f', '--format', choices=['json', 'yaml'], default='json'
    )

    export = subparsers.add_parser(
        'export-schema', help='export canonical Draft 2020-12 JSON Schema'
    )
    export.set_defaults(handler=command_export_schema, error_status=2)
    export.add_argument('-s', '--schema', required=True)
    export.add_argument('-m', '--model', default='Model')

    verify = subparsers.add_parser(
        'verify-counterexamples', help='replay JSON against old and new models'
    )
    verify.set_defaults(handler=command_verify, error_status=2)
    verify.add_argument('--old-schema', required=True)
    verify.add_argument('--new-schema', required=True)
    verify.add_argument('--old-model', default='Model')
    verify.add_argument('--new-model', default='Model')
    sources = verify.add_mutually_exclusive_group(required=True)
    sources.add_argument(
        '-i', '--input', action='append', help='JSON file (repeatable)'
    )
    sources.add_argument('--stdin', action='store_true', help='read one JSON document')
    verify.add_argument(
        '--leanpact', action='store_true', help='read leanpact check --json reports'
    )

    return parser, parser.parse_args()


def main() -> None:
    parser, args = parse_args()
    if not hasattr(args, 'handler'):
        parser.print_help()
        return
    try:
        status = args.handler(args)
    except (
        CydanticError,
        OSError,
        ValueError,
        TypeError,
        RecursionError,
        RuntimeError,
        pydantic.PydanticUserError,
        PydanticSerializationError,
    ) as error:
        parser.exit(
            getattr(args, 'error_status', 1), f'{parser.prog}: error: {error}\n'
        )
    if status:
        parser.exit(status)


if __name__ == '__main__':
    main()
