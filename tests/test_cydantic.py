import argparse
import contextlib
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest import mock

import yaml

from cydantic.main import command_validate, load_json_or_yaml, load_module_from_path


class CydanticTests(unittest.TestCase):
    def setUp(self):
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.directory = pathlib.Path(temporary_directory.name)
        self.schema = self.write_text(
            'test schema.py',
            """
            from typing import Any
            from pydantic import BaseModel, Field, RootModel

            class Model(BaseModel):
                name: str = Field(alias='名前')
                age: int = 20

            class Numbers(RootModel[list[int]]):
                pass

            class Text(RootModel[str]):
                pass

            class Anything(RootModel[Any]):
                pass

            NotModel = 123
            """,
        )

    def write_text(self, name, content, encoding='utf-8'):
        path = self.directory / name
        path.write_text(textwrap.dedent(content).lstrip('\n'), encoding=encoding)
        return path

    def cli(self, *args, input=None):
        return subprocess.run(
            [sys.executable, '-m', 'cydantic.main', *args],
            cwd=self.directory,
            input=input,
            capture_output=True,
            encoding='utf-8',
            timeout=10,
            check=False,
        )

    def assert_failure(self, result, *details, returncode=1):
        self.assertEqual(result.returncode, returncode, result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertNotIn('Traceback', result.stderr)
        for detail in details:
            self.assertIn(detail, result.stderr)

    def test_generate_json_schema_preserves_aliases_and_legacy_type_flag(self):
        result = self.cli('generate', '-s', str(self.schema), '-t', 'jsonschema')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')
        schema = json.loads(result.stdout)
        self.assertEqual(schema['properties']['名前']['type'], 'string')
        self.assertEqual(schema['properties']['age']['default'], 20)

    def test_generate_yaml_with_custom_model_name(self):
        result = self.cli(
            'generate', '-s', str(self.schema), '-m', 'Numbers', '-f', 'yaml'
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(yaml.safe_load(result.stdout)['items']['type'], 'integer')

    def test_validate_json_default_with_utf8_bom(self):
        data = self.write_text('data.json', '{"名前": "雪"}', encoding='utf-8-sig')
        result = self.cli('validate', '-s', str(self.schema), '-i', str(data))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')
        self.assertEqual(json.loads(result.stdout), {'名前': '雪', 'age': 20})

    def test_validate_yaml_auto_detection_and_yaml_output(self):
        # Existing behavior is content-based, not based on the filename suffix.
        data = self.write_text('data.json', '名前: 雪\nage: "18"\n')
        result = self.cli(
            'validate', '-s', str(self.schema), '-i', str(data), '-f', 'yaml'
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(yaml.safe_load(result.stdout), {'名前': '雪', 'age': 18})

    def test_stdin_with_json_root_model(self):
        result = self.cli(
            'validate',
            '-s',
            str(self.schema),
            '-m',
            'Numbers',
            '--stdin',
            '--input-format',
            'json',
            input='["1", 2]',
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [1, 2])

    def test_explicit_yaml_can_differ_from_auto(self):
        # JSON recognizes 1e2 as a number; PyYAML treats it as a string.
        args = ('validate', '-s', str(self.schema), '-m', 'Text', '--stdin')
        self.assert_failure(self.cli(*args, input='1e2'), 'valid string')
        result = self.cli(*args, '--input-format', 'yaml', input='1e2')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), '1e2')

    def test_json_mode_rejects_yaml_even_if_the_model_would_validate(self):
        data = self.write_text('input', '名前: 雪\n')
        result = self.cli(
            'validate',
            '-s',
            str(self.schema),
            '-i',
            str(data),
            '--input-format',
            'json',
        )
        self.assert_failure(result, 'Cannot read input', str(data), 'line 1 column 1')

    def test_invalid_yaml_reports_source_and_snippet(self):
        result = self.cli(
            'validate',
            '-s',
            str(self.schema),
            '--stdin',
            '--input-format',
            'yaml',
            input='名前: [',
        )
        self.assert_failure(result, 'Cannot read input from stdin', 'line 1')

    def test_unparsable_scalars_report_an_input_error(self):
        for content in (
            '2024-13-45',
            '!!timestamp "invalid"',
            '!!bool "invalid"',
            '!!int "invalid"',
            '9' * 5000,
            '[' * 100000,
        ):
            with self.subTest(content=content[:30]):
                result = self.cli(
                    'validate',
                    '-s',
                    str(self.schema),
                    '-m',
                    'Anything',
                    '--stdin',
                    input=content,
                )
                self.assert_failure(result, 'Cannot read input from stdin')

    def test_stdin_accepts_utf8_bom_in_every_input_format(self):
        for input_format in ('auto', 'json', 'yaml'):
            with self.subTest(input_format=input_format):
                result = self.cli(
                    'validate',
                    '-s',
                    str(self.schema),
                    '--stdin',
                    '--input-format',
                    input_format,
                    input='\ufeff{"名前": "雪"}',
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout), {'名前': '雪', 'age': 20})

    def test_unserializable_data_reports_an_output_error(self):
        for content in ('&a [*a]', '!!binary /w==', r'"\ud800"'):
            with self.subTest(content=content):
                result = self.cli(
                    'validate',
                    '-s',
                    str(self.schema),
                    '-m',
                    'Anything',
                    '--stdin',
                    input=content,
                )
                self.assert_failure(result, 'Cannot write json output')

    def test_unserializable_schema_reports_an_output_error(self):
        schema = self.write_text(
            'extra schema.py',
            """
            from pydantic import BaseModel, ConfigDict

            class Model(BaseModel):
                model_config = ConfigDict(json_schema_extra={'example': object()})
            """,
        )
        for output_format in ('json', 'yaml'):
            with self.subTest(output_format=output_format):
                self.assert_failure(
                    self.cli('generate', '-s', str(schema), '-f', output_format),
                    f'Cannot write {output_format} output',
                )

    def test_pydantic_validation_error_keeps_details_and_stderr(self):
        result = self.cli(
            'validate',
            '-s',
            str(self.schema),
            '--stdin',
            input='{"名前": "雪", "age": "invalid"}',
        )
        self.assert_failure(result, 'validation error for Model', 'age', 'int_parsing')

    def test_schema_generation_reports_unsupported_field_type(self):
        schema = self.write_text(
            'callable schema.py',
            """
            from collections.abc import Callable
            from pydantic import BaseModel

            class Model(BaseModel):
                callback: Callable[[], int]
            """,
        )
        self.assert_failure(
            self.cli('generate', '-s', str(schema)), 'Cannot generate a JsonSchema'
        )

    def test_schema_import_errors_name_the_schema(self):
        missing = self.directory / 'absent.py'
        self.assert_failure(
            self.cli('generate', '-s', str(missing)), 'Cannot load schema', 'absent.py'
        )
        broken = self.write_text('broken.py', 'class Model(')
        self.assert_failure(
            self.cli('generate', '-s', str(broken)), 'Cannot load schema', 'broken.py'
        )

    def test_schema_must_define_a_pydantic_model_with_requested_name(self):
        for name in ('Missing', 'NotModel'):
            with self.subTest(model=name):
                self.assert_failure(
                    self.cli('generate', '-s', str(self.schema), '-m', name),
                    'does not define a Pydantic model',
                    name,
                )

    def test_missing_and_non_utf8_input(self):
        missing = self.directory / 'absent.yml'
        self.assert_failure(
            self.cli('validate', '-s', str(self.schema), '-i', str(missing)),
            'Cannot read input',
            'absent.yml',
        )
        non_utf8 = self.directory / 'non-UTF-8.yml'
        non_utf8.write_bytes(b'\xff')
        self.assert_failure(
            self.cli('validate', '-s', str(self.schema), '-i', str(non_utf8)),
            'Cannot read input',
            'non-UTF-8.yml',
            'decode',
        )

    def test_stdin_rejects_malformed_utf8_hidden_by_surrogateescape(self):
        verify = ('verify-counterexamples', '--old-schema', str(self.schema))
        verify += ('--new-schema', str(self.schema), '--stdin')
        witness = '{"名前":"雪"}'
        report = f'{{"result":"incompatible","counterexample":{witness}'
        for args, content, returncode in (
            (
                ('validate', '-s', str(self.schema), '--stdin'),
                witness[:-1],
                1,
            ),
            ((*verify, '--leanpact'), report, 2),
        ):
            with self.subTest(command=args[0]):
                result = subprocess.run(
                    [sys.executable, '-m', 'cydantic.main', *args],
                    cwd=self.directory,
                    env={**os.environ, 'PYTHONIOENCODING': 'utf-8:surrogateescape'},
                    input=content.encode() + b',"extra":"\xff"}',
                    capture_output=True,
                    timeout=10,
                    check=False,
                )
                self.assertEqual(result.returncode, returncode, result.stderr)
                self.assertEqual(result.stdout, b'')
                self.assertIn(b"can't decode byte 0xff", result.stderr)
                self.assertNotIn(b'Traceback', result.stderr)

    def test_validate_requires_exactly_one_input_source(self):
        for extra in ((), ('--stdin', '-i', 'data.json')):
            with self.subTest(extra=extra):
                self.assert_failure(
                    self.cli('validate', '-s', str(self.schema), *extra),
                    'usage:',
                    returncode=2,
                )

    def test_dash_filename_still_reads_a_file(self):
        self.write_text('-', '{"名前": "雪"}')
        result = self.cli('validate', '-s', str(self.schema), '-i', '-')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['名前'], '雪')

    def test_no_subcommand_still_shows_help(self):
        result = self.cli()
        self.assertEqual(result.returncode, 0)
        self.assertIn(
            '{validate,generate,export-schema,verify-counterexamples}', result.stdout
        )
        self.assertEqual(result.stderr, '')

    def test_module_registration_supports_postponed_dataclass_annotations(self):
        schema = self.write_text(
            'dataclass schema.py',
            """
            from __future__ import annotations
            from dataclasses import dataclass
            from typing import ClassVar
            from pydantic import BaseModel

            @dataclass
            class Detail:
                label: str
                ignored: ClassVar[str] = 'metadata'

            class Model(BaseModel):
                detail: Detail
            """,
        )
        result = self.cli('generate', '-s', str(schema))
        self.assertEqual(result.returncode, 0, result.stderr)
        detail = json.loads(result.stdout)['$defs']['Detail']['properties']
        self.assertEqual(set(detail), {'label'})

    def test_module_loads_have_distinct_names_and_failed_reload_rolls_back(self):
        first = load_module_from_path(str(self.schema))
        self.addCleanup(sys.modules.pop, first.__name__, None)
        other = self.write_text('other.py', 'value = 1')
        second = load_module_from_path(str(other))
        self.addCleanup(sys.modules.pop, second.__name__, None)
        self.assertNotEqual(first.__name__, second.__name__)
        self.assertIs(sys.modules[first.__name__], first)
        self.assertIs(sys.modules[second.__name__], second)
        other.write_text('raise RuntimeError("reload failed")', encoding='utf-8')
        with self.assertRaisesRegex(RuntimeError, 'reload failed'):
            load_module_from_path(str(other))
        self.assertIs(sys.modules[second.__name__], second)

    def test_reload_ignores_stale_bytecode(self):
        path = self.directory / 'reload.py'
        with mock.patch.object(sys, 'dont_write_bytecode', False):
            for value in (1, 2):
                path.write_text(f'value = {value}', encoding='utf-8')
                os.utime(path, (1700000000, 1700000000))
                module = load_module_from_path(str(path))
                self.addCleanup(sys.modules.pop, module.__name__, None)
                self.assertEqual(module.value, value)

    def test_validate_helper_still_accepts_old_namespace(self):
        data = self.write_text('data.json', '{"名前": "雪"}')
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            command_validate(
                argparse.Namespace(
                    schema=str(self.schema),
                    model='Model',
                    input=str(data),
                    format='json',
                )
            )
        self.assertEqual(json.loads(output.getvalue())['age'], 20)
        self.assertEqual(load_json_or_yaml('[1, 2]'), [1, 2])
        self.assertIsNone(load_json_or_yaml('null'))


if __name__ == '__main__':
    unittest.main()
