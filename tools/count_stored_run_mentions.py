#!/usr/bin/env python3
"""Count where stored model responses mention a function, at every level of the response.

The matrix counts admitted division names only. This reads the same stored
responses and also counts rejected candidates, seat functions and terminality
tasks. It makes no model call and changes no matrix, tier or gate.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TERMS = 'reference/stored-run-mention-terms.v1.json'
OUTPUT = 'reference/stored-run-mentions.v1.json'
LEVELS = ('division_name', 'seat_function', 'terminality', 'rejected_name', 'rejected_note')


def parse(raw):
    """Return the response object, or None. A Markdown code fence is removed; nothing else is repaired."""
    text = raw.strip()
    if text.startswith('```'):
        text = text.split('\n', 1)[-1].rsplit('```', 1)[0]
    try:
        value = json.loads(text)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def sample_mentions(obj, pattern):
    found = {level: [] for level in LEVELS}
    for division in obj.get('divisions') or []:
        seat = division.get('a4_seat') or {}
        if pattern.search(division.get('name') or ''):
            found['division_name'].append({'name': division['name'],
                                           'addressable_seat_cost': seat.get('addressable_seat_cost')})
        if pattern.search(seat.get('function') or ''):
            found['seat_function'].append({'division': division.get('name')})
        tasks = sum(1 for t in seat.get('terminality') or [] if pattern.search(json.dumps(t)))
        if tasks:
            found['terminality'].append({'division': division.get('name'), 'tasks': tasks})
    for rejected in obj.get('rejected') or []:
        row = {'name': rejected.get('name'), 'reason_codes': rejected.get('reason_codes')}
        if pattern.search(rejected.get('name') or ''):
            found['rejected_name'].append(row)
        elif pattern.search(rejected.get('note') or ''):
            found['rejected_note'].append(row)
    return {level: rows for level, rows in found.items() if rows}


def count_run(root, run, pattern):
    excluded = {e['model_id'] for e in json.loads((root / run / 'exclusions.json').read_text())['excluded']}
    models = {}
    for path in sorted((root / run / 'runs').glob('*/*/*.json')):
        record = json.loads(path.read_text())
        raw = record.get('response_raw') or ''
        model = models.setdefault(record['model_id'], {'eligible': record['model_id'] not in excluded, 'samples': []})
        sample = {'path': path.relative_to(root).as_posix(), 'response_sha256': record.get('response_sha256'),
                  'status': record.get('status')}
        obj = parse(raw) if raw else None
        if obj is None:
            sample.update(readable=False, raw_mentions=len(pattern.findall(raw)))
        else:
            sample.update(readable=True, mentions=sample_mentions(obj, pattern))
        model['samples'].append(sample)

    def with_level(*levels, eligible_only=False):
        return sorted(m for m, v in models.items() if (v['eligible'] or not eligible_only) and any(
            set(levels) & set(s.get('mentions', {})) for s in v['samples']))
    with_content = sorted(m for m, v in models.items() if any(s['readable'] for s in v['samples']))
    return {'run': run, 'models': models, 'summary': {
        'models_with_readable_content': with_content,
        'eligible_models': sorted(m for m, v in models.items() if v['eligible']),
        'any_level': with_level(*LEVELS),
        'any_level_eligible': with_level(*LEVELS, eligible_only=True),
        'division_name': with_level('division_name'),
        'division_name_eligible': with_level('division_name', eligible_only=True),
        'rejected_name': with_level('rejected_name'),
        'rejected_note': with_level('rejected_note')}}


def build(root=ROOT):
    raw = (root / TERMS).read_bytes()
    config = json.loads(raw)
    result = {'schema': 'bocg.stored-run-mentions/v1', 'status': 'COUNT_ONLY',
              'note': 'A count of what stored responses say. It is not a consensus result, and it admits no area.',
              'terms_sha256': hashlib.sha256(raw).hexdigest(), 'functions': {}}
    for key, expression in sorted(config['terms'].items()):
        pattern = re.compile(expression, re.I)
        result['functions'][key] = {'term': expression, 'runs': [count_run(root, run, pattern) for run in config['runs']]}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Fail if the stored count is stale; write nothing')
    args = parser.parse_args()
    text = json.dumps(build(), indent=2, ensure_ascii=False) + '\n'
    path = ROOT / OUTPUT
    if args.check:
        if not path.is_file() or path.read_text() != text:
            raise SystemExit('Stale stored-run count')
    else:
        path.write_text(text)
    for key, function in json.loads(text)['functions'].items():
        for run in function['runs']:
            print(key, run['run'], json.dumps(run['summary']))


if __name__ == '__main__':
    main()
