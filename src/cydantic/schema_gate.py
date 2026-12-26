"""Export validation schemas and replay JSON witnesses against Pydantic models."""

import json
from collections.abc import Iterable
from typing import Any

from pydantic import BaseModel, ValidationError


def canonical_json(value: object) -> str:
    """Encode compact JSON with recursively sorted object keys."""
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        allow_nan=False,
        separators=(',', ':'),
    )


def export_schema(model: type[BaseModel]) -> str:
    """Return the model's Draft 2020-12 validation schema as canonical JSON."""
    schema = model.model_json_schema(mode='validation', by_alias=True)
    schema['$schema'] = 'https://json-schema.org/draft/2020-12/schema'
    return canonical_json(schema)


def _reject_constant(value: str) -> None:
    raise ValueError(f'Invalid JSON constant {value}')


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('Duplicate JSON object key')
    return obj


def _payload(document: str, leanpact: bool) -> str:
    # Pydantic accepts non-JSON constants such as NaN by default.
    value = json.loads(
        document, parse_constant=_reject_constant, object_pairs_hook=_unique_object
    )
    if not leanpact:
        return document
    if (
        not isinstance(value, dict)
        or value.get('result') != 'incompatible'
        or 'counterexample' not in value
    ):
        raise ValueError(
            'Expected an incompatible Leanpact check with a counterexample'
        )
    # Slice the validated document so re-encoding cannot round numbers or
    # reorder object members before custom validators see the witness.
    decoder = json.JSONDecoder()
    position = document.index('{') + 1
    for _ in range(len(value)):
        start = document.index('"', position)
        key, end = decoder.raw_decode(document, start)
        start = document.index(':', end) + 1
        while document[start].isspace():
            start += 1
        _, position = decoder.raw_decode(document, start)
        if key == 'counterexample':
            return document[start:position]
    raise ValueError('Missing Leanpact counterexample')


def _errors(model: type[BaseModel], payload: str) -> list[dict[str, Any]]:
    try:
        model.model_validate_json(payload)
    except ValidationError as error:
        return error.errors(
            include_input=False, include_context=False, include_url=False
        )
    return []


def verify_counterexamples(
    old: type[BaseModel],
    new: type[BaseModel],
    documents: Iterable[str],
    *,
    leanpact: bool = False,
) -> dict[str, Any]:
    """Replay one JSON document per case, preserving order and decoder locations."""
    if isinstance(documents, str):
        documents = [documents]
    cases = []
    for index, document in enumerate(documents):
        try:
            payload = _payload(document, leanpact)
        except ValueError as error:
            raise ValueError(f'Case {index}: {error}') from error
        old_errors = _errors(old, payload)
        new_errors = _errors(new, payload)
        cases.append(
            {
                'index': index,
                'oldAccepted': not old_errors,
                'newAccepted': not new_errors,
                'oldErrors': old_errors,
                'newErrors': new_errors,
            }
        )

    if not cases:
        raise ValueError('At least one counterexample is required')
    if any(case['oldAccepted'] and not case['newAccepted'] for case in cases):
        result = 'breaking'
    elif any(not case['oldAccepted'] for case in cases):
        result = 'inconclusive'
    else:
        result = 'compatible'
    return {'result': result, 'cases': cases}
