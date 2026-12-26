import json
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, RootModel, field_validator

from cydantic.schema_gate import export_schema, verify_counterexamples


class Person(BaseModel):
    age: int = Field(alias='年齢', ge=17)


class Request(BaseModel):
    people: list[Person]


class SchemaGateTests(unittest.TestCase):
    def test_canonical_validation_schema(self):
        schema = json.loads(export_schema(Request))
        self.assertEqual(
            schema['$schema'], 'https://json-schema.org/draft/2020-12/schema'
        )
        self.assertEqual(
            schema['properties']['people']['items'], {'$ref': '#/$defs/Person'}
        )
        person = schema['$defs']['Person']
        self.assertEqual(person['required'], ['年齢'])
        self.assertEqual(person['properties']['年齢']['minimum'], 17)
        self.assertEqual(
            export_schema(Request),
            json.dumps(
                schema, sort_keys=True, ensure_ascii=False, separators=(',', ':')
            ),
        )

    def test_strict_json_and_coercion(self):
        class StrictDate(RootModel[date]):
            model_config = ConfigDict(strict=True)

        for model, value in [(StrictDate, '"2025-01-01"'), (RootModel[int], '"17"')]:
            with self.subTest(value=value):
                report = verify_counterexamples(model, model, [value])
                self.assertEqual(report['result'], 'compatible')

    def test_validator_can_break_even_when_schema_constraints_match(self):
        class New(Person):
            @field_validator('age')
            @classmethod
            def adult(cls, value):
                if value < 18:
                    raise ValueError('must be an adult')
                return value

        report = verify_counterexamples(Person, New, ['{"年齢":17}'])
        self.assertEqual(report['result'], 'breaking')
        self.assertEqual(
            report['cases'][0]['newErrors'],
            [
                {
                    'loc': ('年齢',),
                    'type': 'value_error',
                    'msg': 'Value error, must be an adult',
                }
            ],
        )

    def test_raw_root_values_and_leanpact_null(self):
        model = RootModel[object]
        report = verify_counterexamples(
            model, model, ['null', 'false', '42', '[]', '{"counterexample": 1}']
        )
        self.assertEqual(report['result'], 'compatible')
        self.assertEqual(len(report['cases']), 5)
        report = verify_counterexamples(
            model,
            RootModel[int],
            ['{"result":"incompatible","counterexample":null}'],
            leanpact=True,
        )
        self.assertEqual(report['cases'][0]['newErrors'][0]['loc'], ())

    def test_leanpact_preserves_witness_order(self):
        class Ordered(BaseModel):
            items: dict[str, int]

            @field_validator('items')
            @classmethod
            def check_order(cls, value):
                if list(value) != ['z', 'a']:
                    raise ValueError('unexpected key order')
                return value

        document = json.dumps(
            {
                'result': 'incompatible',
                'diagnostic': {'counterexample': None},
                'counterexample': {'items': {'z': 0, 'a': 1}},
            },
            indent=2,
        )
        report = verify_counterexamples(Ordered, Ordered, document, leanpact=True)
        self.assertEqual(report['result'], 'compatible')

    def test_invalid_inputs_cannot_pass(self):
        with self.assertRaisesRegex(ValueError, 'At least one'):
            verify_counterexamples(Person, Person, [])
        for value in ['NaN', 'age: 17', '{} {}', '', '{"a":1,"a":2}']:
            with (
                self.subTest(value=value),
                self.assertRaisesRegex(ValueError, 'Case 1'),
            ):
                verify_counterexamples(Person, Person, ['{}', value])


class GateCliTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        for name, age, model in [('old', 17, 'Before'), ('new', 18, 'After')]:
            path = self.directory / f'{name}.py'
            path.write_text(
                'from pydantic import BaseModel, Field\n'
                'class Person(BaseModel):\n'
                f'    age: int = Field(alias="年齢", ge={age})\n'
                f'class {model}(BaseModel):\n'
                '    people: list[Person]\n',
                encoding='utf-8',
            )

    def cli(self, *args, stdin='', status=0):
        result = subprocess.run(
            [sys.executable, '-m', 'cydantic.main', *args],
            input=stdin,
            check=False,
            cwd=self.directory,
            encoding='utf-8',
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertNotIn('Traceback', result.stderr)
        return result

    def verify(self, *args, reverse=False, **kwargs):
        old, new = ('old.py', 'Before'), ('new.py', 'After')
        if reverse:
            old, new = new, old
        return self.cli(
            'verify-counterexamples',
            '--old-schema',
            old[0],
            '--old-model',
            old[1],
            '--new-schema',
            new[0],
            '--new-model',
            new[1],
            *args,
            **kwargs,
        )

    def test_export_matches_library(self):
        result = self.cli('export-schema', '-s', 'old.py', '-m', 'Before')
        self.assertEqual(result.stderr, '')
        self.assertEqual(
            result.stdout,
            export_schema(Request).replace('"Request"', '"Before"') + '\n',
        )

    def test_widening_accepts_old_payload(self):
        result = self.verify('--stdin', reverse=True, stdin='{"people":[{"年齢":18}]}')
        self.assertEqual(result.stderr, '')
        self.assertEqual(
            json.loads(result.stdout),
            {
                'result': 'compatible',
                'cases': [
                    {
                        'index': 0,
                        'oldAccepted': True,
                        'newAccepted': True,
                        'oldErrors': [],
                        'newErrors': [],
                    }
                ],
            },
        )

    def test_leanpact_break_reports_all_exact_locations(self):
        result = self.verify(
            '--stdin',
            '--leanpact',
            status=1,
            stdin=json.dumps(
                {
                    'result': 'incompatible',
                    'counterexample': {
                        'people': [{'年齢': 17}, {'年齢': 20}, {'年齢': 17}]
                    },
                    'diagnostic': {'instancePointer': '/untrusted'},
                }
            ),
        )
        self.assertEqual(result.stderr, '')
        report = json.loads(result.stdout)
        self.assertEqual(report['result'], 'breaking')
        case = report['cases'][0]
        self.assertTrue(case['oldAccepted'])
        self.assertFalse(case['newAccepted'])
        self.assertEqual(
            case['newErrors'],
            [
                {
                    'loc': ['people', index, '年齢'],
                    'type': 'greater_than_equal',
                    'msg': 'Input should be greater than or equal to 18',
                }
                for index in [0, 2]
            ],
        )

    def test_old_rejection_and_mixed_batch(self):
        (self.directory / 'invalid.json').write_text('{}')
        (self.directory / 'break.json').write_text(
            '{"people":[{"年齢":17}]}', encoding='utf-8-sig'
        )
        result = self.verify('-i', 'invalid.json', status=2)
        report = json.loads(result.stdout)
        self.assertEqual(report['result'], 'inconclusive')
        self.assertEqual(report['cases'][0]['oldErrors'][0]['type'], 'missing')
        result = self.verify('-i', 'invalid.json', '-i', 'break.json', status=1)
        report = json.loads(result.stdout)
        self.assertEqual(report['result'], 'breaking')
        self.assertEqual(
            [case['oldAccepted'] for case in report['cases']], [False, True]
        )

    def test_bad_documents_and_usage(self):
        for args, stdin, detail in [
            (['--stdin'], 'people: []', 'Case 0'),
            (['--stdin', '--leanpact'], '{"result":"compatible"}', 'counterexample'),
            (['--stdin', '--leanpact'], '{"result":"incompatible"}', 'counterexample'),
            (['-i', 'absent.json'], '', 'absent.json'),
            (['-i', 'x', '--stdin'], '', 'usage:'),
        ]:
            with self.subTest(args=args, stdin=stdin):
                result = self.verify(*args, stdin=stdin, status=2)
                self.assertEqual(result.stdout, '')
                self.assertIn(detail, result.stderr)
