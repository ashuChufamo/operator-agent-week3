import argparse
import json
from collections import Counter
from pathlib import Path

import jsonschema
import yaml

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT.parent / 'simhours-skills/simhours-scenario-author/reference/catalog.json'


def main():
    catalog = json.loads(CATALOG.read_text())
    parser = argparse.ArgumentParser()
    parser.add_argument('--schema', nargs=2, metavar=('CATEGORY', 'NAME'))
    parser.add_argument('--names')
    parser.add_argument('--flow', action='store_true')
    parser.add_argument('--stats', action='store_true')
    args = parser.parse_args()
    if args.schema:
        print(json.dumps(catalog[args.schema[0]][args.schema[1]], indent=2))
        return 0
    if args.names:
        print(json.dumps(list(catalog[args.names]), indent=2))
        return 0
    world = yaml.safe_load((ROOT / 'world/operator-market/world.yaml').read_text())
    if args.flow:
        keys = ('source', 'target', 'accepts', 'rules', 'gate', 'lead_state', 'inbound', 'holds', 'leads', 'producers')
        print(json.dumps({node['id']: {key: value for key, value in node['props'].items() if key in keys} for node in world['components'] if any(key in node['props'] for key in keys)}, indent=2))
        return 0
    assert world['people'] == []
    assert all(c['props'].get('owner') or c['props'].get('team') for c in world['components'])
    kinds = {c['id']: c['use']['ref'].split('/')[1].split('@')[0] for c in world['components']}
    prospects = set()
    errors = []
    for folder in sorted((ROOT / 'scenarios').glob('s*')):
        public = yaml.safe_load((folder / 'scenario.yaml').read_text())
        sealed = yaml.safe_load((folder / 'sealed.yaml').read_text())
        groups = [
            ('evidence_generators', [(e['id'], e['generator']['name'], e['generator'].get('params', {}), e['component_id']) for e in public['evidence']]),
            ('action_effects', [(a['id'], a['effect']['type'], a['effect'].get('params', {}), None) for a in public['actions']]),
            ('beat_effects', [(b['id'], b['effect']['type'], b['effect'].get('params', {}), None) for b in public['beats']]),
            ('fault_drivers', [(f['id'], f['mechanism'], f.get('params', {}), f['target']) for f in sealed['faults']]),
            ('grader_checks', [(c['id'], c['kind'], c.get('params', {}), None) for key in ('containment_checks', 'fix_checks') for c in sealed['answer_key'][key]]),
        ]
        for category, records in groups:
            for identifier, name, params, component in records:
                spec = catalog[category].get(name)
                if spec is None:
                    errors.append((folder.name, identifier, 'not in local catalogue', name))
                    continue
                for error in jsonschema.Draft202012Validator(spec['params']).iter_errors(params):
                    errors.append((folder.name, identifier, str(list(error.path)), error.message))
                if component and spec.get('kinds') and kinds[component] not in spec['kinds']:
                    errors.append((folder.name, identifier, 'incompatible component', component, kinds[component], spec['kinds']))
        rubric = yaml.safe_load((folder / 'rubric.yaml').read_text())
        for index, step in enumerate(rubric['oracle_trajectory']):
            if step['tool'] in catalog['tools']:
                for error in jsonschema.Draft202012Validator(catalog['tools'][step['tool']]).iter_errors(step['args']):
                    errors.append((folder.name, f'oracle step {index}', error.message))
        expected_actions = [a['action_id'] for a in sealed['oracle']['actions']]
        actual_actions = [step['args']['action_id'] for step in rubric['oracle_trajectory'] if step['tool'] == 'execute_action']
        assert expected_actions == actual_actions, (folder.name, expected_actions, actual_actions)
        page = next(beat['at']['t_virtual_ms'] for beat in public['beats'] if beat['effect']['type'] == 'solver.page')
        waits = sum(step['args']['ms'] for step in rubric['oracle_trajectory'] if step['tool'] == 'wait')
        if waits >= public['duration_virtual_ms'] - page:
            errors.append((folder.name, 'oracle waits leave no deadline headroom'))
        cited = {step['args']['evidence_id'] for step in rubric['oracle_trajectory'] if step['tool'] == 'cite'}
        milestones = [set(m['evidence_ids']) for m in sealed['answer_key']['milestones']]
        assert all(evidence & cited for evidence in milestones), (folder.name, 'uncited milestone')
        assert len(set().union(*milestones)) == sum(map(len, milestones)), (folder.name, 'shared milestone evidence')
        assert not set().union(*milestones) & set(sealed['answer_key']['decoy_evidence_ids']), (folder.name, 'decoy earns milestone credit')
        ids = [p['id'] for p in public['personas']]
        prospects.update(identifier for identifier in ids if identifier not in {'amara', 'nia'})
        assert len(ids) == len(set(ids)), folder.name
        for persona in public['personas']:
            for fact in persona.get('facts', []):
                assert set(fact.get('requires_evidence_ids', [])) <= {e['id'] for e in public['evidence']}
    assert len(prospects) == 10, prospects
    if args.stats:
        print(json.dumps({'world_id': world['id'], 'world_version': world['version'], 'components': len(world['components']), 'connectors': len(world['connectors']), 'ownership_groups': dict(Counter(c['props'].get('team') for c in world['components'])), 'world_people': 0, 'prospects': sorted(prospects), 'companies': sorted({identifier.split('-')[0] for identifier in prospects})}, indent=2))
    for error in errors:
        print(json.dumps(error))
    print(f'{len(errors)} local catalogue mismatches; this is not authoritative admission.')
    return bool(errors)


if __name__ == '__main__':
    raise SystemExit(main())
