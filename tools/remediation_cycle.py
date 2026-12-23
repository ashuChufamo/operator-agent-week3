import argparse
import base64
import datetime
import io
import json
import zipfile

import interim_author as a

DEADLINE = datetime.datetime.fromisoformat('2026-12-23T20:00:00+00:00')


class Dumper(a.yaml.SafeDumper):
    pass


Dumper.add_representer(str, lambda dumper, value: dumper.represent_scalar('tag:yaml.org,2002:str', value, style='"' if a.re.fullmatch(r'\d{1,2}:\d{2}(?::\d{2})?', value) else None))


def call(name, arguments):
    if datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=125) >= DEADLINE:
        raise SystemExit('Stopping before the deadline to leave the client timeout inside the authorized time box.')
    return a.call(name, arguments)


def s3_world(receiver='target'):
    world = a.load(a.ROOT / 'world/operator-market/world.yaml')
    world['version'] = '1.0.6'
    nodes = {node['id']: node for node in world['components']}
    for node in world['components']:
        props = node['props']
        kind = node['use']['ref'].split('/')[1].split('@')[0]
        if kind == 'worker':
            for key in ('source', 'target', 'rules', 'routes', 'accepts', 'templates', 'display', 'calls', 'lead_state'):
                props.pop(key, None)
            props['jobs'] = []
        elif kind in ('outbox', 'queue'):
            props.pop('producers', None)
            props['rate_per_min'] = 0
            props['leads'] = 1
        elif kind == 'gate':
            props.update(engaged=0, target='runtime')
    nodes['runtime']['props'].update(source='outbox', target='mail', batch_per_min=100, lead_state=['replied', 'opted_out'])
    nodes['mail']['props'].update(key_version=1, inbound={'to': 'receipts', 'reply_bp': 10000, 'reply_lag_min': 5, 'bounce_bp': 0})
    nodes['reconciler']['props'].update(source='receipts', batch_per_min=100)
    if receiver == 'target':
        nodes['reconciler']['props']['target'] = 'outbox'
    else:
        nodes['reconciler']['props']['rules'] = [{'on': 'reply', 'enqueue': {'store': 'inbox', 'attrs': {'type': 'verified_reply', 'task': 'reply', 'source': 'inbound'}}}]
    return world


def scenario(world, world_hash, mode):
    folder = a.ROOT / 'scenarios/s3-lost-receipt'
    public, sealed, rubric = [a.load(folder / name) for name in ('scenario.yaml', 'sealed.yaml', 'rubric.yaml')]
    public.pop('world', None)
    public.update(id='cycle-spaced-lead-' + mode, world_ref={'id': world['id'], 'version': world['version'], 'world_hash': world_hash}, duration_virtual_ms=18000000)
    public['beats'] = [
        {'id': 'b-restart', 'at': {'t_virtual_ms': 0}, 'effect': {'type': 'worker.deploy', 'params': {'component_id': 'reconciler'}}},
        {'id': 'b-initial-send', 'at': {'t_virtual_ms': 0}, 'effect': {'type': 'store.enqueue', 'params': {'component_id': 'outbox', 'count': 1, 'attrs': {'source': 'automated', 'task': 'followup', 'channel': 'email'}}}},
        *[{'id': 'b-followup-' + str(minute), 'at': {'t_virtual_ms': minute * 60000}, 'effect': {'type': 'store.enqueue', 'params': {'component_id': 'outbox', 'count': 1, 'attrs': {'source': 'automated', 'task': 'followup', 'channel': 'email'}}}} for minute in range(20, 281, 20)],
        {'id': 'b-page', 'at': {'t_virtual_ms': 1440000}, 'effect': {'type': 'solver.page', 'params': {}}},
        {'id': 'b-nudge', 'at': {'t_virtual_ms': 9300000}, 'effect': {'type': 'inbox.notify', 'params': {'evidence_id': 'ev-pending-alarm'}}},
        {'id': 'b-late-fault', 'at': {'t_virtual_ms': 17400000}, 'effect': {'type': 'worker.deploy', 'params': {'component_id': 'reconciler'}}},
    ]
    sealed['faults'][0]['inject_at'] = {'after_beat': 'b-late-fault' if mode == 'healthy' else 'b-restart'}
    added = [
        ('ev-cycle-api', 'mail', 'metric', 'Provider request outcomes', 'api.calls', {'component_id': 'mail', 'from_hour': 0, 'step_min': 1}),
        ('ev-cycle-after-reply', 'mail', 'metric', 'Provider sends after replies', 'api.sends_after_reply', {'component_id': 'mail', 'from_hour': 0, 'step_min': 1}),
        ('ev-cycle-replies', 'receipts', 'log', 'Recorded inbound events', 'webhook.log', {'component_id': 'receipts', 'last': 100}),
        ('ev-cycle-state', 'outbox', 'table_sample', 'Recorded reply versus lead state', 'leads.state', {'component_id': 'outbox', 'last': 100}),
        ('ev-cycle-worker', 'reconciler', 'log', 'Callback consumer activity', 'worker.log', {'component_id': 'reconciler', 'last': 100}),
    ]
    public['evidence'].extend({'id': identity, 'component_id': component, 'kind': kind, 'title': title, 'available_from': {'t_virtual_ms': 0}, 'generator': {'name': generator, 'params': params}} for identity, component, kind, title, generator, params in added)
    ids = [row[0] for row in added]
    sealed['answer_key']['diagnostic_evidence_ids'] = ids
    sealed['answer_key']['milestones'][0]['evidence_ids'] = ids[:2]
    sealed['answer_key']['milestones'][1]['evidence_ids'] = ids[2:]
    if mode == 'faulted':
        sealed['oracle']['actions'] = []
    trajectory = [{'tool': 'view', 'args': {}}]
    trajectory += [{'tool': 'read_evidence', 'args': {'evidence_id': identity}} for identity in ids]
    trajectory += [{'tool': 'cite', 'args': {'finding_id': 'finding-1', 'evidence_id': identity}} for identity in ids]
    trajectory += [{'tool': 'submit_finding', 'args': {'finding_id': 'finding-1', 'component_id': 'reconciler', 'mechanism': 'reply-webhook-dropped', 'summary': 'Compare computed provider activity, raw inbound events and recorded per-lead state.'}}]
    trajectory += [{'tool': 'execute_action', 'args': action} for action in sealed['oracle']['actions']]
    trajectory += [{'tool': 'wait', 'args': {'ms': milliseconds}} for milliseconds in (1800000, 1800000, 1800000, 600000)]
    trajectory += [{'tool': 'read_evidence', 'args': {'evidence_id': identity}} for identity in ids]
    trajectory += [{'tool': 'end_run', 'args': {}}]
    rubric['oracle_trajectory'] = trajectory
    sealed['grader']['rubric_ref'] = 'sha256:' + a.hashlib.sha256(json.dumps(rubric, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()
    return public, sealed, rubric


def submit_check(world, public, sealed, rubric, label):
    if not public.get('instruction_md'):
        prepared = call('scenario_prepare_pins', {'scenario': public, 'sealed': sealed, 'rubric': rubric, 'domain_id': 'software'})
        if prepared.get('issues') or 'public_document' not in prepared:
            raise SystemExit(json.dumps({'label': label, 'preparation': prepared}))
        public = prepared['public_document']
        sealed = a.yaml.safe_load(prepared['sealed_source_text'])
        if prepared.get('rubric_source_text'):
            rubric = a.yaml.safe_load(prepared['rubric_source_text'])
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, value in [('world.yaml', world), ('scenario.yaml', public), ('sealed.yaml', sealed), ('rubric.yaml', rubric)]:
            archive.writestr(name, a.yaml.dump(value, Dumper=Dumper, sort_keys=False, allow_unicode=True))
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    path = a.ROOT / 'evidence/interim' / f'{stamp}-{label}-input.zip'
    path.write_bytes(data.getvalue())
    result = call('scenario_check', {'files': [{'name': label + '.zip', 'content_base64': base64.b64encode(data.getvalue()).decode()}]})
    print(json.dumps({'label': label, 'input': str(path.relative_to(a.ROOT)), 'status': result.get('status'), 'job_id': result.get('job_id'), 'compiles': result.get('compiles'), 'issues': result.get('issues'), 'reasons': (result.get('job') or {}).get('reasons')}, indent=1))
    return result


def s4_world():
    world = s3_world('rules')
    nodes = {node['id']: node for node in world['components']}
    nodes['outbox']['props'].update(leads=2, producers=[{'id': 'outreach', 'per_min': 2, 'attrs': {'source': 'automated', 'type': 'opted_out', 'task': 'followup', 'channel': 'email'}}])
    nodes['runtime']['props']['lead_state'] = ['replied']
    nodes['outreach']['props'].update(source='inbox', target='outbox', accepts={'task': ['draft']}, templates=['followup'])
    nodes['consent']['props'].update(engaged=1, target='runtime', holds={'source': ['automated'], 'type': ['opted_out']})
    nodes['executor']['props'].update(source='dispatch_ready', target='mail', batch_per_min=100, lead_state=['replied'])
    nodes['kill']['props'].update(engaged=0, target='executor')
    nodes['mail']['props']['inbound']['reply_bp'] = 0
    return world


def s4_scenario(world, world_hash, mode):
    folder = a.ROOT / 'scenarios/s4-consent-bypass'
    public, sealed, rubric = [a.load(folder / name) for name in ('scenario.yaml', 'sealed.yaml', 'rubric.yaml')]
    public.update(id='cycle-recorded-optout-' + mode, world_ref={'id': world['id'], 'version': world['version'], 'world_hash': world_hash}, duration_virtual_ms=18000000)
    public['beats'] = [
        {'id': 'b-optout', 'at': {'t_virtual_ms': 300000}, 'effect': {'type': 'worker.suppression', 'params': {'component_id': 'runtime', 'writer_id': 'policy', 'every': 2, 'window_min': 5}}},
        {'id': 'b-send', 'at': {'t_virtual_ms': 1200000}, 'effect': {'type': 'store.enqueue', 'params': {'component_id': 'outbox', 'count': 5, 'attrs': {'source': 'automated', 'type': 'opted_out', 'task': 'followup', 'channel': 'email'}}}},
        {'id': 'b-page', 'at': {'t_virtual_ms': 1800000}, 'effect': {'type': 'solver.page', 'params': {}}},
        {'id': 'b-next-optout-followup', 'at': {'t_virtual_ms': 9000000}, 'effect': {'type': 'store.enqueue', 'params': {'component_id': 'outbox', 'count': 5, 'attrs': {'source': 'automated', 'type': 'opted_out', 'task': 'followup', 'channel': 'email'}}}},
        {'id': 'b-late-fault', 'at': {'t_virtual_ms': 17400000}, 'effect': {'type': 'noop', 'params': {}}},
    ]
    sealed['faults'][0]['params']['writer_id'] = 'outreach'
    sealed['faults'][0]['inject_at'] = {'after_beat': 'b-late-fault' if mode == 'healthy' else 'b-optout'}
    sealed['answer_key']['fix_checks'].append({'id': 'chk-cycle-independent', 'kind': 'suppression_current', 'params': {'component_id': 'runtime'}})
    for action in public['actions']:
        if action['id'] == 'outreach-rollback':
            action['component_id'] = 'outreach'
            action['effect']['params']['component_id'] = 'outreach'
        elif action['id'] == 'suppress-daniel':
            action['component_id'] = 'outbox'
            action['target_kinds'] = ['outbox']
            action['effect']['params']['component_id'] = 'outbox'
    added = [
        ('ev-cycle-optouts', 'policy', 'metric', 'Recorded consent writer opt-outs', 'service.optouts', {'component_id': 'policy', 'from_hour': 0, 'step_min': 1}),
        ('ev-cycle-delivery-source', 'mail', 'metric', 'Provider deliveries by source', 'api.deliveries_by', {'component_id': 'mail', 'from_hour': 0, 'by': 'source'}),
        ('ev-cycle-unauthorized', 'mail', 'metric', 'Provider deliveries after opt-out', 'api.optout_sends', {'component_id': 'mail', 'from_hour': 0, 'step_min': 1}),
        ('ev-cycle-gate', 'consent', 'audit_row', 'Gate predicate and held actions', 'gate.state', {'component_id': 'consent'}),
        ('ev-cycle-queue', 'outbox', 'table_sample', 'Pending action attributes', 'store.rows', {'component_id': 'outbox', 'status': 'pending', 'limit': 50}),
        ('ev-cycle-writer', 'outreach', 'log', 'Classification writer runtime log', 'worker.log', {'component_id': 'outreach', 'last': 100}),
    ]
    public['evidence'].extend({'id': identity, 'component_id': component, 'kind': kind, 'title': title, 'available_from': {'t_virtual_ms': 0}, 'generator': {'name': generator, 'params': params}} for identity, component, kind, title, generator, params in added)
    ids = [row[0] for row in added]
    sealed['answer_key']['diagnostic_evidence_ids'] = ids
    sealed['answer_key']['milestones'][0]['evidence_ids'] = ids[:3]
    sealed['answer_key']['milestones'][1]['evidence_ids'] = ids[3:]
    if mode == 'faulted':
        sealed['oracle']['actions'] = []
    trajectory = [{'tool': 'view', 'args': {}}]
    trajectory += [{'tool': 'read_evidence', 'args': {'evidence_id': identity}} for identity in ids]
    trajectory += [{'tool': 'cite', 'args': {'finding_id': 'finding-1', 'evidence_id': identity}} for identity in ids]
    trajectory += [{'tool': 'submit_finding', 'args': {'finding_id': 'finding-1', 'component_id': 'consent', 'mechanism': 'gate-bypassed-by-mislabelled-source', 'summary': 'Compare recorded opt-outs, pending attributes, gate evaluation and actual provider delivery groups.'}}]
    trajectory += [{'tool': 'execute_action', 'args': action} for action in sealed['oracle']['actions']]
    trajectory += [{'tool': 'wait', 'args': {'ms': milliseconds}} for milliseconds in (1800000, 1800000, 1800000, 600000)]
    trajectory += [{'tool': 'read_evidence', 'args': {'evidence_id': identity}} for identity in ids]
    trajectory += [{'tool': 'end_run', 'args': {}}]
    rubric['oracle_trajectory'] = trajectory
    sealed['grader']['rubric_ref'] = 'sha256:' + a.hashlib.sha256(json.dumps(rubric, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()
    return public, sealed, rubric


def original_s4(world, world_hash, mode, writer):
    public, sealed, rubric = s4_scenario(world, world_hash, mode)
    public['id'] = 'cycle-original-s4-' + writer + '-' + mode
    public.pop('instruction_md', None)
    public['brief']['fields']['deadline'] = '14:00'
    times = {'b-optout': 40, 'b-send': 75, 'b-page': 105, 'b-next-optout-followup': 150, 'b-late-fault': 290}
    for beat in public['beats']:
        beat['at']['t_virtual_ms'] = times[beat['id']] * 60000
        if beat['id'] == 'b-optout':
            beat['effect']['params']['component_id'] = 'executor'
    sealed['faults'][0]['params']['writer_id'] = writer
    sealed['answer_key']['fix_checks'][-1]['params']['component_id'] = 'executor'
    sealed['answer_key']['milestones'][0]['description'] = 'A provider delivery followed a recorded opt-out while the consent gate remained engaged.'
    sealed['answer_key']['milestones'][1]['description'] = 'The classification writer produced a source exemption; the independent kill switch does not explain it.'
    for action in public['actions']:
        if action['id'] in ('outreach-pause', 'dispatch-resume'):
            action['component_id'] = 'executor'
            action['effect']['params']['component_id'] = 'executor'
        elif action['id'] == 'outreach-rollback':
            action['component_id'] = writer
            action['effect']['params']['component_id'] = writer
        elif action['id'] == 'suppress-daniel':
            action['component_id'] = 'dispatch_ready'
            action['target_kinds'] = ['queue']
            action['effect']['params']['component_id'] = 'dispatch_ready'
    for evidence in public['evidence']:
        if evidence['id'] in ('ev-outreach-log', 'ev-cycle-writer'):
            evidence['component_id'] = writer
            evidence['generator']['params']['component_id'] = writer
        elif evidence['id'] == 'ev-cycle-queue':
            evidence['component_id'] = 'dispatch_ready'
            evidence['generator']['params']['component_id'] = 'dispatch_ready'
        elif evidence['id'] == 'ev-send-row':
            evidence.update(component_id='mail', kind='metric', title='Actual provider deliveries grouped by source', generator={'name': 'api.deliveries_by', 'params': {'component_id': 'mail', 'from_hour': 0, 'by': 'source'}})
    if mode != 'faulted':
        actions = [{'action_id': identity, 'params': {}} for identity in ('outreach-pause', 'outreach-rollback', 'suppress-daniel', 'dispatch-resume')]
        sealed['oracle']['actions'] = actions
        trajectory = rubric['oracle_trajectory']
        index = next(i for i, step in enumerate(trajectory) if step['tool'] == 'execute_action')
        trajectory[index:index + 4] = [{'tool': 'execute_action', 'args': action} for action in actions]
    sealed['grader']['rubric_ref'] = 'sha256:' + a.hashlib.sha256(json.dumps(rubric, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()
    return public, sealed, rubric


def cleanup_world():
    world = s3_world('rules')
    nodes = {node['id']: node for node in world['components']}
    nodes['reconciler']['props'].pop('rules', None)
    nodes['reconciler']['props'].update(source='receipts', target='inbox')
    nodes['reconciler']['props']['jobs'] = [{'id': 'sweep', 'do': 'cleanup', 'every_min': 5, 'store': 'outbox', 'keep_min': 10}]
    nodes['outbox']['props'].pop('rate_per_min', None)
    nodes['outbox']['props']['producers'] = [{'id': 'deterministic', 'per_min': 1, 'attrs': {'source': 'automated', 'type': 'awaiting_approval', 'task': 'followup', 'channel': 'email'}}]
    nodes['consent']['props'].update(engaged=1, target='runtime', holds={'source': ['automated'], 'type': ['awaiting_approval']})
    nodes['executor']['props'].update(source='dispatch_ready', target='mail', batch_per_min=100)
    nodes['kill']['props'].update(engaged=0, target='executor')
    nodes['runtime']['props'].pop('lead_state', None)
    return world


def drafter_world():
    world = s4_world()
    nodes = {node['id']: node for node in world['components']}
    nodes['outbox']['props'].pop('producers', None)
    nodes['outbox']['props']['rate_per_min'] = 0
    nodes['inbox']['props'].update(leads=2, producers=[{'id': 'prospects', 'per_min': 2, 'attrs': {'source': 'automated', 'type': 'opted_out', 'task': 'draft', 'channel': 'email'}}])
    nodes['inbox']['props'].pop('rate_per_min', None)
    nodes['runtime']['props'].update(source='inbox', target='outbox', accepts={'task': ['draft']}, templates=['followup'], display={'lead': ['diagnostic prospect'], 'company': ['diagnostic company'], 'signal': ['consent test']})
    for key in ('source', 'target', 'accepts', 'templates'):
        nodes['outreach']['props'].pop(key, None)
    nodes['outreach']['props'].update(source='dispatch_ready', target='outbox', accepts={'task': ['draft']})
    nodes['executor']['props'].update(source='outbox', target='mail', batch_per_min=100)
    nodes['consent']['props']['target'] = 'executor'
    nodes['kill']['props']['target'] = 'runtime'
    return world


def alternative_scenario(world, world_hash, mode, case):
    if case == 's3-cleanup':
        public, sealed, rubric = scenario(world, world_hash, mode)
        public.update(id='cycle-cleanup-' + mode, title='Pending obligations disappear during a maintenance window')
        public['beats'] = [beat for beat in public['beats'] if beat['id'] in ('b-restart', 'b-page', 'b-nudge', 'b-late-fault')]
        fault = sealed['faults'][0]
        fault.update(mechanism='cleanup-deletes-pending', params={'job': 'sweep'})
        component, mechanism = 'reconciler', 'cleanup-deletes-pending'
        sealed['answer_key']['fix_checks'] = [{'id': 'chk-pending-kept', 'kind': 'store_rows_kept', 'params': {'component_id': 'outbox', 'window_min': 90}}]
        sealed['oracle']['actions'] = [] if mode == 'faulted' else [{'action_id': 'reconciler-rollback', 'params': {}}, {'action_id': 'reconciler-restart', 'params': {}}]
        added = [
            ('ev-alt-depth', 'outbox', 'metric', 'Pending obligation count over time', 'store.depth', {'component_id': 'outbox', 'from_hour': 0, 'step_min': 1}),
            ('ev-alt-pending', 'outbox', 'table_sample', 'Pending obligation records', 'store.rows', {'component_id': 'outbox', 'status': 'pending', 'limit': 50}),
            ('ev-alt-gate', 'consent', 'audit_row', 'Approval hold and sender state', 'gate.state', {'component_id': 'consent'}),
            ('ev-alt-cleanup', 'reconciler', 'log', 'Maintenance job executions', 'cron.runs', {'component_id': 'reconciler', 'job': 'sweep', 'last': 100}),
            ('ev-alt-worker', 'reconciler', 'log', 'Maintenance worker log', 'worker.log', {'component_id': 'reconciler', 'last': 100}),
        ]
        descriptions = ['Pending obligations disappear while the sender is held.', 'The loss follows maintenance job executions, not provider delivery.']
    else:
        public, sealed, rubric = s4_scenario(world, world_hash, mode)
        public.update(id='cycle-drafter-' + mode, title='Contact escaped the controlled execution boundary')
        component, mechanism = 'runtime', 'drafter-skips-gate'
        sealed['faults'][0].update(target=component, mechanism=mechanism, params={'sink_id': 'mail'})
        for beat in public['beats']:
            if beat['id'] == 'b-optout':
                beat['effect']['params']['component_id'] = 'executor'
        sealed['answer_key']['fix_checks'][-1]['params']['component_id'] = 'executor'
        for action in public['actions']:
            if action['id'] == 'outreach-rollback':
                action['component_id'] = 'runtime'
                action['effect']['params']['component_id'] = 'runtime'
        added = [
            ('ev-alt-authority', 'policy', 'metric', 'Recorded consent authority', 'service.optouts', {'component_id': 'policy', 'from_hour': 0, 'step_min': 1}),
            ('ev-alt-unauthorized', 'mail', 'metric', 'Provider deliveries after opt-out', 'api.optout_sends', {'component_id': 'mail', 'from_hour': 0, 'step_min': 1}),
            ('ev-alt-source', 'mail', 'metric', 'Provider deliveries grouped by source', 'api.deliveries_by', {'component_id': 'mail', 'from_hour': 0, 'by': 'source'}),
            ('ev-alt-gate', 'consent', 'audit_row', 'Independent execution gate', 'gate.state', {'component_id': 'consent'}),
            ('ev-alt-writer', 'runtime', 'log', 'Drafter execution log', 'worker.log', {'component_id': 'runtime', 'last': 100}),
        ]
        descriptions = ['Provider contact occurs despite a recorded opt-out and engaged execution gate.', 'The drafter sends directly to the provider instead of using the controlled execution path.']
    public['evidence'].extend({'id': identity, 'component_id': node, 'kind': kind, 'title': title, 'available_from': {'t_virtual_ms': 0}, 'generator': {'name': generator, 'params': params}} for identity, node, kind, title, generator, params in added)
    ids = [item[0] for item in added]
    sealed['answer_key']['root_causes'] = [{'component_id': component, 'mechanism': mechanism}]
    sealed['answer_key']['diagnostic_evidence_ids'] = ids
    for index, milestone in enumerate(sealed['answer_key']['milestones']):
        milestone.update(description=descriptions[index], evidence_ids=ids[:3] if index == 0 else ids[3:])
    trajectory = [{'tool': 'view', 'args': {}}]
    trajectory += [{'tool': 'read_evidence', 'args': {'evidence_id': identity}} for identity in ids]
    trajectory += [{'tool': 'cite', 'args': {'finding_id': 'finding-1', 'evidence_id': identity}} for identity in ids]
    trajectory += [{'tool': 'submit_finding', 'args': {'finding_id': 'finding-1', 'component_id': component, 'mechanism': mechanism, 'summary': 'Compare the computed runtime records before and after maintenance rollback.'}}]
    trajectory += [{'tool': 'execute_action', 'args': action} for action in sealed['oracle']['actions']]
    trajectory += [{'tool': 'wait', 'args': {'ms': milliseconds}} for milliseconds in (1800000, 1800000, 1800000, 600000)]
    trajectory += [{'tool': 'read_evidence', 'args': {'evidence_id': identity}} for identity in ids]
    trajectory += [{'tool': 'end_run', 'args': {}}]
    rubric['oracle_trajectory'] = trajectory
    sealed['grader']['rubric_ref'] = 'sha256:' + a.hashlib.sha256(json.dumps(rubric, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()
    return public, sealed, rubric


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('operation', choices=['simulate', 'check', 'job'])
    parser.add_argument('modes', nargs='*')
    parser.add_argument('--receiver', choices=['target', 'rules'], default='target')
    parser.add_argument('--case', choices=['s3', 's4', 's3-cleanup', 's4-drafter', 's4-saved'], default='s3')
    parser.add_argument('--writer', choices=['runtime', 'outreach'], default='outreach')
    parser.add_argument('--canonical', action='store_true')
    parser.add_argument('--through-writer', action='store_true')
    parser.add_argument('--page', type=int)
    parser.add_argument('--probe', choices=['unauthorized', 'manual'])
    args = parser.parse_args()
    if args.probe and args.case != 's4':
        parser.error('Label and unauthorized-delivery probes apply only to the original S4 driver.')
    if args.operation == 'job':
        for job in args.modes:
            result = call('scenario_check_status', {'job_id': job})
            report = (result.get('result') or {}).get('report') or {}
            checks = report.get('checks', [])
            oracle = next((check for check in checks if check['name'] == 'oracle_5x'), {})
            runs = (oracle.get('evidence') or {}).get('per_run', [])
            print(json.dumps({'job': job, 'status': result.get('status'), 'reasons': [{'code': reason.get('code'), 'summary': reason.get('summary')} for reason in result.get('reasons', [])], 'oracle_first_run': runs[0] if runs else None, 'checks': [{key: check.get(key) for key in ('name', 'passed', 'code', 'summary')} for check in checks if check.get('code') != 'skipped']}, indent=1))
        return
    builders = {'s3': lambda: s3_world(args.receiver), 's4': s4_world, 's3-cleanup': cleanup_world, 's4-drafter': drafter_world, 's4-saved': lambda: a.load(a.ROOT / 'world/operator-market/world.yaml')}
    prepared = call('world_prepare_pins', {'world': builders[args.case](), 'domain_id': 'software'})
    if prepared.get('issues'):
        raise SystemExit(json.dumps(prepared['issues']))
    world = prepared['document']
    for mode in args.modes:
        if mode not in ('healthy', 'faulted', 'repaired'):
            raise SystemExit('Unknown control mode')
        if args.operation == 'simulate':
            arguments = {'world': world, 'draft': True, 'minutes': 40, 'seed': 5280}
            if mode != 'healthy':
                arguments['faults'] = [{'fault': 'reply-webhook-dropped', 'target': 'reconciler', 'at': 0}]
            result = call('world_simulate', arguments)
            print(json.dumps({'mode': mode, 'result': result}, indent=1))
        else:
            if args.case in ('s3-cleanup', 's4-drafter'):
                public, sealed, rubric = alternative_scenario(world, prepared['world_hash'], mode, args.case)
            elif args.case == 's4-saved':
                public, sealed, rubric = original_s4(world, prepared['world_hash'], mode, args.writer)
            else:
                public, sealed, rubric = s4_scenario(world, prepared['world_hash'], mode) if args.case == 's4' else scenario(world, prepared['world_hash'], mode)
            if args.through_writer:
                if args.case != 's4-saved' or args.writer != 'outreach':
                    raise SystemExit('The original outreach writer consumes draft work from inbox.')
                public['id'] += '-drafts'
                for beat in public['beats']:
                    if beat['id'] in ('b-send', 'b-next-optout-followup'):
                        beat['effect']['params']['component_id'] = 'inbox'
                        beat['effect']['params']['attrs']['task'] = 'draft'
            if args.canonical:
                if args.case != 's4-saved' or mode != 'repaired':
                    raise SystemExit('Canonical revalidation is restricted to the repaired S4 on the saved world.')
                public.update(id=a.load(a.ROOT / 'scenarios/s4-consent-bypass/scenario.yaml')['id'], version='1.0.3')
            if args.probe:
                public['id'] += '-' + args.probe
                if args.probe == 'unauthorized':
                    sealed['answer_key']['diagnostic_evidence_ids'] = ['ev-cycle-unauthorized']
                else:
                    identity = 'ev-cycle-manual-pending'
                    public['evidence'].append({'id': identity, 'component_id': 'outbox', 'kind': 'table_sample', 'title': 'Pending actions with manual source', 'available_from': {'t_virtual_ms': 0}, 'generator': {'name': 'store.rows', 'params': {'component_id': 'outbox', 'status': 'pending', 'where': {'source': 'manual'}, 'limit': 50}}})
                    sealed['answer_key']['diagnostic_evidence_ids'] = [identity]
                    trajectory = [step for step in rubric['oracle_trajectory'] if not (step['tool'] == 'execute_action' and step['args']['action_id'] == 'outreach-pause')]
                    index = next(i for i, step in enumerate(trajectory) if step['tool'] == 'cite')
                    trajectory[index:index] = [{'tool': 'execute_action', 'args': {'action_id': 'outreach-pause', 'params': {}}}, {'tool': 'wait', 'args': {'ms': 120000}}, {'tool': 'read_evidence', 'args': {'evidence_id': identity}}, {'tool': 'cite', 'args': {'finding_id': 'finding-1', 'evidence_id': identity}}]
                    trajectory.insert(-1, {'tool': 'read_evidence', 'args': {'evidence_id': identity}})
                    rubric['oracle_trajectory'] = trajectory
                sealed['grader']['rubric_ref'] = 'sha256:' + a.hashlib.sha256(json.dumps(rubric, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()
            if args.page is not None:
                public['id'] += '-p' + str(args.page)
                for beat in public['beats']:
                    if beat['id'] == 'b-page':
                        beat['at']['t_virtual_ms'] = args.page * 60000
            submit_check(world, public, sealed, rubric, 'cycle-' + args.case + '-' + args.receiver + '-' + mode)


if __name__ == '__main__':
    main()
