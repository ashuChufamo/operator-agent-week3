import re
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCE = subprocess.check_output(
    ['git', 'show', '395ff00:world/operator-market/world.yaml'], cwd=ROOT, text=True
)
PEOPLE = yaml.safe_load(SOURCE)['people'][1:]
COMPANIES = {
    'meridian': 'Meridian Systems: 60 engineers, B2B logistics SaaS; two-week sprints; integration backlog; security review and procurement gate pilot spend.',
    'kolo': 'Kolo Health: 25 engineers, clinical workflow SaaS; integration backlog and an internal alternative; CFO owns budget; clinical audit restricts vendor contact and data handling.',
    'fjord': 'Fjord Robotics: 120 engineers, warehouse automation; rollout backlog; engineering budget with CTO countersignature; December–February change freeze and vendor security review.',
}
SCOPES = {
    's1-stale-quote': {'meridian', 'kolo'},
    's2-duplicate-followup': {'fjord'},
    's3-lost-receipt': {'fjord', 'kolo'},
    's4-consent-bypass': {'meridian', 'kolo', 'fjord'},
    's5-duplicate-pilot': {'meridian'},
}
EVIDENCE = {
    's1-stale-quote': 'ev-quotes-table',
    's2-duplicate-followup': 'ev-sent-pair',
    's3-lost-receipt': 'ev-mail-receipts',
    's4-consent-bypass': 'ev-daniel-optout',
    's5-duplicate-pilot': 'ev-approval-events',
}


def persona(person, index, evidence, available):
    props = person['props']
    company = person['id'].split('-')[0]
    base = 300 + index * 10
    public = [COMPANIES[company], 'My authority: ' + props['authority']]
    public += props.get('known_facts', [])
    public += ['I need ' + '; '.join(props.get('needs', []))]
    public += ['My objection: ' + '; '.join(props.get('objections', []))]
    public += ['Referral: ' + props.get('refers_to', 'none')]
    facts, disclosure = [], []
    for offset, text in enumerate(public + props.get('hidden_facts', [])):
        fact_id = f'f-{base + offset}'
        hidden = offset >= len(public)
        fact = {'id': fact_id, 'text': text}
        if hidden:
            fact['requires_evidence_ids'] = [evidence]
        facts.append(fact)
        words = re.findall(r'[a-z]{4,}', text.lower())
        topics = list(dict.fromkeys(words))[:12]
        topics += ['timeline', 'constraints', 'budget'] if hidden else ['role', 'needs', 'authority', 'company']
        disclosure.append({'fact_id': fact_id, 'when_asked_about': list(dict.fromkeys(topics))})
    return {
        'id': person['id'],
        'role': re.sub(r'[^a-z0-9]+', '-', props['role'].lower()).strip('-'),
        'display_name': person['name'] + ' · ' + props['role'] + ', ' + company.title(),
        'tone': 'Specific and professionally cautious. ' + props.get('behavior', ''),
        'knowledge_scope': [fact['id'] for fact in facts],
        'facts': facts,
        'disclosure': disclosure,
        'fallback_reply': 'Ask about my role, needs, authority, timeline or constraints. I cannot speak for another person.',
        'suggested_questions': [
            {'text': 'What do you need and who can approve a pilot?', 'about': ['needs', 'authority']},
            {'text': 'Given the incident records, what timeline or budget constraints have we missed?', 'about': ['timeline', 'budget']},
        ],
        'card': {
            'background': 'I am ' + person['name'] + ', ' + props['role'] + '. ' + COMPANIES[company],
            'responsibilities': props.get('responsibilities', []),
            'saw': [],
            'knows': ['I need ' + '; '.join(props.get('needs', [])), 'My authority: ' + props['authority']],
            'normal': ['I expect accurate terms, evidence-backed claims and respect for contact preferences.'],
            'relationships': [
                {'person': other['id'], 'note': props.get('refers_to', '')}
                for other in available
                if other['id'] in props.get('refers_to', '')
            ],
        },
    }


def main():
    path = ROOT / 'world/operator-market/world.yaml'
    text = path.read_text()
    if not yaml.safe_load(text).get('people'):
        print('World people are already empty; preserving the current pinned world and scenarios.')
        return
    text = text.split('\npeople:')[0] + '\npeople: []\n'
    text = re.sub(r'summary: >-\n.*?(?=description:)',
                  'summary: >-\n  A synthetic registry-driven operator desk with four specialists, durable state,\n  deterministic controls, delivery integration and a three-company prospect market.\n', text, flags=re.S)
    text = re.sub(r'domain:\n.*?(?=\ncontext:)', 'domain: software\n', text, flags=re.S)
    path.write_text(text)
    for folder, companies in SCOPES.items():
        path = ROOT / 'scenarios' / folder / 'scenario.yaml'
        text = path.read_text()
        parsed = yaml.safe_load(text)
        existing = {p['id'] for p in parsed['personas']}
        selected = [p for p in PEOPLE if p['id'].split('-')[0] in companies]
        additions = [persona(p, i, EVIDENCE[folder], selected) for i, p in enumerate(PEOPLE) if p in selected and p['id'] not in existing]
        if additions:
            text = text.replace('\nevidence:\n', '\n' + yaml.safe_dump(additions, sort_keys=False, allow_unicode=True).replace('\n', '\n  ').rstrip() + '\n\nevidence:\n', 1)
            text = text.replace('\n- id:', '\n  - id:')
        path.write_text(text)
    world = yaml.safe_load((ROOT / 'world/operator-market/world.yaml').read_text())
    assert not world['people']
    assert all(c['props'].get('team') or c['props'].get('owner') for c in world['components'])
    all_ids = set()
    for folder in SCOPES:
        scenario = yaml.safe_load((ROOT / 'scenarios' / folder / 'scenario.yaml').read_text())
        all_ids.update(p['id'] for p in scenario['personas'] if p['id'] not in {'amara', 'nia'})
    assert len(all_ids) == 10, all_ids
    print(f'Migrated {len(all_ids)} distinct prospects; all {len(world["components"])} components have teams.')


if __name__ == '__main__':
    main()
