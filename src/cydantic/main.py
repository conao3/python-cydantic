import argparse
import hashlib
import importlib.util
import json
import os
import pathlib
import sys
from types import ModuleType
from typing import Any

import pydantic
import yaml
from pydantic_core import PydanticSerializationError


class CydanticError(Exception):
    """An expected CLI failure."""


def load_module_from_path(path: str) -> ModuleType:
    absolute_path = pathlib.Path(path).absolute()
    name = '_cydantic_schema_' + hashlib.sha256(os.fsencode(absolute_path)).hexdigest()
    spec = importlib.util.spec_from_file_location(name, absolute_path)
    if spec is None or spec.loader is None:
        raise ImportError(f'Failed to load module from path: {path}')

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


def _read_input(args: argparse.Namespace) -> Any:
    use_stdin = getattr(args, 'stdin', False)
    source = 'stdin' if use_stdin else repr(args.input)
    try:
        content = (
            sys.stdin.read().removeprefix('\ufeff')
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

    return parser, parser.parse_args()


def main() -> None:
    parser, args = parse_args()
    if not hasattr(args, 'handler'):
        parser.print_help()
        return
    try:
        args.handler(args)
    except (
        CydanticError,
        pydantic.ValidationError,
        pydantic.PydanticUserError,
        PydanticSerializationError,
    ) as error:
        parser.exit(1, f'{parser.prog}: error: {error}\n')


if __name__ == '__main__':
    main()
