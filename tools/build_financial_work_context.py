#!/usr/bin/env python3
"""Build BOCG's proposed financial-work context from public taxonomy snapshots.

No model calls, occurrence data, benchmark positions or seller coverage are inputs.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROPOSALS = 'reference/financial-work-context-proposals.v1.json'
OUTPUT = 'reference/financial-work-context.v1.json'
FACETS = {'equities', 'credit', 'governance', 'multi'}
CONCERN_STATUSES = {'OWNER_RULED', 'PROPOSED'}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(value).hexdigest()


def _require_known_areas(keys, areas, label):
    unknown = [key for key in keys if key not in areas]
    if unknown:
        raise ValueError(label + ' names an unknown area: ' + ', '.join(unknown))


def _build_concerns(proposals, areas, root):
    concerns = []
    seen = set()
    for key, raw in (proposals.get('cross_cutting_concerns') or {}).items():
        if key in seen:
            raise ValueError('Duplicate cross-cutting concern: ' + key)
        seen.add(key)
        if key in areas:
            raise ValueError('Cross-cutting concern collides with an area key: ' + key)
        status = raw['status']
        if status not in CONCERN_STATUSES:
            raise ValueError('Cross-cutting concern must be OWNER_RULED or PROPOSED: ' + key)
        if raw.get('model_consensus') is not False:
            raise ValueError('A cross-cutting concern cannot claim model consensus: ' + key)
        if status == 'OWNER_RULED':
            ruling = raw['ruling']
            if ruling.get('model_consensus') is not False or ruling.get('ruled_by') != 'owner':
                raise ValueError('An owner-ruled concern cannot claim model consensus: ' + key)
        else:
            proposal = raw['proposal']
            if proposal.get('model_consensus') is not False:
                raise ValueError('A proposed concern cannot claim model consensus: ' + key)
        facet_ids = {f['id'] for f in raw['facets']}
        if not facet_ids or not facet_ids <= FACETS:
            raise ValueError('Cross-cutting concern has an unknown facet: ' + key)
        spans = []
        for span in raw['spans']:
            division_key = span['division_key']
            _require_known_areas([division_key], areas, 'Concern ' + key)
            if not set(span['facets']) <= facet_ids:
                raise ValueError('Concern span uses a facet the concern does not declare: ' + key)
            area = areas[division_key]
            spans.append({
                'division_key': division_key,
                'reference_id': area['reference_id'],
                'current_presence': area['current_presence'],
                'facets': span['facets'],
                'functions': span['functions'],
                'tasks': span['tasks'],
                'basis': span['basis'],
                'relation': 'skos:related',
                'status': status,
            })
        cells = []
        for cell in raw.get('control_point_cells') or []:
            path = root / 'cells' / (cell['cell_id'] + '.json')
            if not path.is_file():
                raise ValueError('Concern links an unknown control-point cell: ' + cell['cell_id'])
            recorded = json.loads(path.read_text())
            if recorded['cell_id'] != cell['cell_id'] or recorded['division_key'] != cell['division_key']:
                raise ValueError('Concern cell link does not match the cell file: ' + cell['cell_id'])
            _require_known_areas([cell['division_key']], areas, 'Concern cell ' + cell['cell_id'])
            if cell['facet'] not in facet_ids:
                raise ValueError('Concern cell uses an unknown facet: ' + cell['cell_id'])
            cells.append({
                'cell_id': cell['cell_id'],
                'division_key': cell['division_key'],
                'facet': cell['facet'],
                'relation': 'skos:related',
                'status': status,
            })
        record = {
            'reference_id': 'concern:' + key,
            'concern_key': key,
            'label': raw['label'],
            'scope': raw['scope'],
            'includes': raw['includes'],
            'facets': raw['facets'],
            'product_axes': raw['product_axes'],
            'status': status,
            'model_consensus': False,
            'spans': spans,
            'control_point_cells': cells,
        }
        if status == 'OWNER_RULED':
            record['ruling'] = raw['ruling']
        else:
            record['proposal'] = raw['proposal']
        concerns.append(record)
    return concerns


def build_context(root=ROOT):
    proposal_bytes = (root / PROPOSALS).read_bytes()
    proposals = json.loads(proposal_bytes)
    snapshots, areas, sources = [], {}, [{'path': PROPOSALS, 'sha256': digest(proposal_bytes)}]
    for definition in proposals['snapshots']:
        raw = (root / definition['path']).read_bytes()
        matrix = json.loads(raw)
        rows = {r['division_key']: r for r in matrix['rows']}
        if set(rows) != set(matrix['division_keys']) or len(rows) != len(matrix['division_keys']):
            raise ValueError('Inconsistent public matrix: ' + definition['path'])
        source = {**definition, 'sha256': digest(raw), 'area_count': len(rows)}
        snapshots.append(source)
        sources.append({'path': definition['path'], 'sha256': source['sha256']})
        for key, row in sorted(rows.items()):
            area = areas.setdefault(key, {'reference_id': 'division:'+key, 'division_key': key,
                'labels_by_snapshot': {}, 'snapshot_bindings': []})
            area['labels_by_snapshot'][definition['id']] = sorted(set(row['names']))
            area['snapshot_bindings'].append({'snapshot_id': definition['id'],
                'matrix_sha256': source['sha256'], 'source_status': definition['source_status']})
    domain_ids = {d['reference_id'] for d in proposals['domains']}
    if len(domain_ids) != len(proposals['domains']):
        raise ValueError('Duplicate context domain identifier')
    for domain in proposals['domains']:
        if domain['broader'] and domain['broader'] not in domain_ids:
            raise ValueError('Unknown broader context: ' + domain['broader'])
        visited = {domain['reference_id']}; cursor = domain['broader']
        while cursor:
            if cursor in visited:
                raise ValueError('Context hierarchy cycle')
            visited.add(cursor)
            cursor = next(d['broader'] for d in proposals['domains'] if d['reference_id'] == cursor)
    current = next(s['id'] for s in snapshots if s['role'] == 'current_generation')
    for key, area in areas.items():
        placement = proposals['area_placements'].get(key)
        area.update(label=placement['label'] if placement else key.replace('_', ' '),
                    domain_links=[], context_status='PROPOSED' if placement else 'PENDING',
                    current_presence='present' if current in area['labels_by_snapshot'] else 'historical_only')
        if placement:
            for domain in placement['domains']:
                if domain not in domain_ids:
                    raise ValueError('Unknown contextual domain: ' + domain)
                area['domain_links'].append({'reference_id': domain, 'relation': 'skos:broader',
                    'status': 'PROPOSED', 'basis': placement['basis']})
        # Absence in a later run has no retirement, identity or equivalence semantics.
        area['absence_means_retired'] = False
    for key, ruled in proposals.get('owner_ruled_areas', {}).items():
        if key in areas:
            raise ValueError('Owner-ruled area already has a public snapshot binding: ' + key)
        if ruled['ruling']['model_consensus'] is not False:
            raise ValueError('An owner ruling cannot claim model consensus: ' + key)
        for domain in ruled['domains']:
            if domain not in domain_ids:
                raise ValueError('Unknown contextual domain: ' + domain)
        for ref in ruled['related']:
            if ref.removeprefix('division:') not in areas:
                raise ValueError('Owner-ruled area relates to an unknown area: ' + ref)
    # Checked against the generations first, so that one ruling cannot rest on another.
    for key, ruled in proposals.get('owner_ruled_areas', {}).items():
        areas[key] = {'reference_id': 'division:'+key, 'division_key': key,
            'labels_by_snapshot': {}, 'snapshot_bindings': [], 'label': ruled['label'],
            'domain_links': [{'reference_id': d, 'relation': 'skos:broader', 'status': 'PROPOSED',
                              'basis': ruled['ruling']['basis']} for d in ruled['domains']],
            'context_status': 'PROPOSED', 'current_presence': 'owner_ruled', 'absence_means_retired': False,
            'owner_ruling': {**ruled['ruling'], **{k: ruled[k] for k in
                             ('scope', 'includes', 'office', 'product', 'related')}}}
    stale = sorted(set(proposals['area_placements']) - set(areas))
    if stale:
        raise ValueError('Context proposal has no public snapshot binding: ' + ', '.join(stale))
    concerns = _build_concerns(proposals, areas, root)
    superseded = proposals.get('superseded_rulings') or []
    concern_ids = {c['reference_id'] for c in concerns}
    for ruling in superseded:
        if ruling.get('model_consensus') is not False:
            raise ValueError('A superseded ruling cannot claim model consensus')
        if ruling.get('superseded_by') not in concern_ids:
            raise ValueError('Superseded ruling does not name a current concern: ' + ruling.get('id', ''))
        if ruling.get('former_key') in areas:
            raise ValueError('Superseded area key is still present as an area: ' + ruling['former_key'])
    mentions = root / 'reference/stored-run-mentions.v1.json'
    if mentions.is_file():
        sources.append({'path': 'reference/stored-run-mentions.v1.json', 'sha256': digest(mentions.read_bytes())})
    context = {'schema': 'bocg.financial-work-context/v1', 'version': proposals['version'],
        'status': 'PROPOSED', 'root_ref': 'domain:institutional_finance',
        'public_definitions_only': True, 'institution_instances': False,
        'method': proposals['method'], 'semantics': proposals['semantics'],
        'sources': sources, 'snapshots': snapshots, 'domains': proposals['domains'],
        'capabilities': proposals['capabilities'], 'areas': [areas[k] for k in sorted(areas)],
        'cross_cutting_concerns': concerns, 'superseded_rulings': superseded,
        'counts': {'areas': len(areas), 'domains': len(domain_ids)-1,
            'capabilities': len(proposals['capabilities']),
            'current_areas': sum(a['current_presence']=='present' for a in areas.values()),
            'historical_only_areas': sum(a['current_presence']=='historical_only' for a in areas.values()),
            'owner_ruled_areas': sum(a['current_presence']=='owner_ruled' for a in areas.values()),
            'unplaced_areas': sum(not a['domain_links'] for a in areas.values()),
            'cross_cutting_concerns': len(concerns),
            'owner_ruled_concerns': sum(c['status']=='OWNER_RULED' for c in concerns),
            'proposed_concerns': sum(c['status']=='PROPOSED' for c in concerns)}}
    context['context_sha256'] = digest(canonical(context))
    return context


def verify_context(context):
    body = {k:v for k,v in context.items() if k != 'context_sha256'}
    if digest(canonical(body)) != context['context_sha256']:
        raise ValueError('Context digest differs from its content')
    return context


def resolve_area(context, division_key):
    """Unknown areas survive as unresolved; they never vanish from the funnel."""
    verify_context(context)
    area = next((a for a in context['areas'] if a['division_key']==division_key), None)
    if area is None:
        concern = next((c for c in context.get('cross_cutting_concerns', []) if c['concern_key']==division_key), None)
        if concern is not None:
            return {'division_key': division_key, 'resolved': False, 'context_status': 'PENDING',
                    'domain_links': [], 'snapshot_bindings': [],
                    'recast_as': concern['reference_id'],
                    'note': 'This key is a cross-cutting concern, not a division. Place the task on a spanned division and tag the concern.'}
        return {'division_key': division_key, 'resolved': False, 'context_status': 'PENDING',
                'domain_links': [], 'snapshot_bindings': []}
    return {'resolved': True, **area}


def resolve_concern(context, concern_key):
    verify_context(context)
    concern = next((c for c in context.get('cross_cutting_concerns', []) if c['concern_key']==concern_key), None)
    if concern is None:
        return {'concern_key': concern_key, 'resolved': False, 'status': 'PENDING'}
    return {'resolved': True, **concern}


def project_placement(context, placement):
    """Resolve a consumer sidecar without promoting any of its evidence claims."""
    verify_context(context)
    if placement['context_binding'] != {'version': context['version'], 'context_sha256': context['context_sha256']}:
        raise ValueError('Consumer placement names a different context revision')
    capabilities = {c['reference_id']: c for c in context['capabilities']}
    concerns = {c['concern_key']: c for c in context.get('cross_cutting_concerns', [])}
    areas = []
    for touch in placement['area_touchpoints']:
        projected = {**touch, 'context': resolve_area(context, touch['division_key'])}
        concern_key = touch.get('cross_cutting_concern')
        if concern_key:
            if concern_key not in concerns:
                raise ValueError('Unknown cross-cutting concern: ' + concern_key)
            concern = concerns[concern_key]
            spanned = {s['division_key'] for s in concern['spans']}
            if touch['division_key'] not in spanned:
                raise ValueError('Division is not spanned by concern ' + concern_key + ': ' + touch['division_key'])
            facet = touch.get('facet')
            declared = {f['id'] for f in concern['facets']}
            if facet not in declared:
                raise ValueError('Unknown facet for concern ' + concern_key + ': ' + str(facet))
            projected['concern'] = {'reference_id': concern['reference_id'], 'status': concern['status'],
                                    'model_consensus': False, 'facet': facet}
        areas.append(projected)
    links = []
    for touch in placement['capability_touchpoints']:
        ref = touch['capability_ref']
        if ref not in capabilities:
            raise ValueError('Unknown capability reference: ' + ref)
        links.append({**touch, 'definition': capabilities[ref]})
    return {'schema': 'bocg.financial-work-projection/v1', 'subject_ref': placement['subject_ref'],
        'subject_kind': placement['subject_kind'], 'context_binding': placement['context_binding'],
        'area_touchpoints': areas, 'capability_touchpoints': links,
        'mapping_statuses_preserved': True, 'coverage_promotion': False,
        'context_increases_evidence_depth': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / OUTPUT)
    parser.add_argument('--resolve', metavar='DIVISION_KEY')
    parser.add_argument('--resolve-concern', metavar='CONCERN_KEY')
    parser.add_argument('--project', type=Path, help='Consumer-owned context-placement JSON; never copied into the public catalogue')
    args = parser.parse_args()
    context = build_context()
    if args.resolve:
        print(json.dumps(resolve_area(context, args.resolve), indent=2, ensure_ascii=False))
    elif args.resolve_concern:
        print(json.dumps(resolve_concern(context, args.resolve_concern), indent=2, ensure_ascii=False))
    elif args.project:
        # Validate the actual consumer document, not synthetic fixtures or tests.
        import jsonschema
        placement = json.loads(args.project.read_text())
        schema = json.loads((ROOT / 'specs/financial-work-placement.schema.json').read_text())
        jsonschema.Draft202012Validator(schema).validate(placement)
        print(json.dumps(project_placement(context, placement), indent=2, ensure_ascii=False))
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(context, indent=2, ensure_ascii=False)+'\n')
        print(json.dumps({'file': str(args.output), 'version': context['version'],
                          'status': context['status'], **context['counts'], 'context_sha256': context['context_sha256']}))


if __name__ == '__main__':
    main()
