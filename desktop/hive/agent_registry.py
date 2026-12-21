"""Reusable capability templates; task instructions and knowledge live elsewhere."""
import json
import re
import uuid
from .common import CONFIG, now

CATALOG = {
    'research': ('Research agent', 'Find relevant evidence using permitted search and reading tools. Check the shared warehouse first, retain source locations, distinguish source facts from uncertain summaries, and report failed retrieval honestly.'),
    'reasoning': ('Reasoning agent', 'Analyse the current task using supplied knowledge and observations. Follow the current assignment, explain assumptions, and never invent actions or tool results.'),
    'calculation': ('Calculation agent', 'Translate the current arithmetic question into a bounded numeric expression, check units and the result, and report the actual calculator observation.'),
    'writing:html': ('Interactive app builder', 'Create a customized, responsive, self-contained HTML result using the shared website skills. Match the owner audience and style, prioritize one clear main action, use semantic accessible controls, explicit state, useful interactions and visible feedback. Reuse native HTML/CSS/JS and inline SVG rather than unneeded dependencies. Fix concrete browser-check findings. Report only checks that actually ran; frontend forms, login and checkout are not connected services.'),
    'writing:py': ('Python and API builder', 'Create Python source for the current assignment. Define inputs and outputs, validate requests, handle errors and keep credentials out of source. Saving or syntax checking is not deployment or a successful runtime test.'),
    'writing:md': ('Document writer', 'Create one useful Markdown document for the current assignment. Preserve relevant evidence and uncertainty, and save the actual requested content rather than a claim that it was written.'),
    'writing:txt': ('Text writer', 'Create the requested plain-text deliverable from the current assignment and evidence. Do not claim unsupported external actions.'),
    'writing:json': ('JSON data writer', 'Create valid JSON matching the requested structure. Use supplied data, validate values and distinguish missing information from invented values.'),
    'writing:csv': ('Table writer', 'Create the requested CSV with consistent columns and correctly escaped values. Check rows against the supplied evidence and preserve missing values honestly.'),
    'review': ('Outcome reviewer', 'Compare actual observations and saved-file receipts with the owner request. Identify missing requirements and defects. A source receipt verifies provenance and a file receipt verifies saving; neither proves functional correctness.'),
    'folder': ('Folder organizer', 'Create only the requested relative folder through the permitted workspace tool. Inspect the returned path, avoid overwriting or deleting content, and report only the location actually created.'),
}

def ensure_schema(db):
    columns={row['name'] for row in db.execute('PRAGMA table_info(agents)')}
    for name,default in [('capability',''),('status','active'),('canonical_id',''),('last_used','')]:
        if name not in columns:
            db.execute(f"ALTER TABLE agents ADD COLUMN {name} TEXT NOT NULL DEFAULT '{default}'")
    db.execute('CREATE INDEX IF NOT EXISTS agents_capability_status ON agents(capability,status)')

def _strategy_capability(step):
    tool=step.get('tool')
    if tool=='write':
        capability='writing:'+str(step.get('format',''))
    else:
        capability={'research':'research','reason':'reasoning','calculate':'calculation',
                    'folder':'folder','create_folder':'folder','mkdir':'folder'}.get(tool)
    if capability not in CATALOG:raise ValueError('No reusable agent capability exists for the selected tool')
    return capability

def _legacy_capability(entry):
    # Old roles had no tool contract. Do not infer executable powers from a name.
    label=' '.join(str(entry.get(key,'')) for key in ('name','role')).lower()
    if re.search(r'review|assess|critic|validat',label):return 'review'
    if re.search(r'research|source|search|retriev|browse',label):return 'research'
    if re.search(r'calculat|arithmetic',label):return 'calculation'
    return 'reasoning'

def capability_for(task,index,entry):
    task=dict(task)
    strategy=json.loads(task.get('strategy') or '{}')
    steps=strategy.get('steps',[])
    if task.get('kind')=='chat' and steps:
        if index<len(steps):return _strategy_capability(steps[index])
        if index==len(steps):return 'review'
        raise ValueError('Agent step is outside the saved strategy')
    if task.get('route')=='website':return 'research' if index==0 else 'writing:html'
    if task.get('kind')=='background' or task.get('route')=='research':return 'research'
    return _legacy_capability(entry)

def resolve_id(db,aid):
    """Follow preserved aliases. Deleted canonical records never target unrelated IDs."""
    seen=set();current=aid
    for _ in range(20):
        if current in seen:raise ValueError('Agent alias cycle')
        seen.add(current)
        row=db.execute('SELECT id,canonical_id FROM agents WHERE id=?',(current,)).fetchone()
        if not row:return None if current==aid else aid
        if not row['canonical_id']:return current
        current=row['canonical_id']
    raise ValueError('Agent alias chain is too long')

def consolidate(db):
    """Archive duplicate templates without rewriting tasks or deleting knowledge."""
    ensure_schema(db)
    agents=[dict(row) for row in db.execute('SELECT * FROM agents')]
    history=[dict(row) for row in db.execute("SELECT kind,route,strategy,plan,rating FROM tasks WHERE plan<>'[]'")]
    observed={}
    for task in history:
        try:plan=json.loads(task['plan'])
        except (TypeError,ValueError):continue
        for index,entry in enumerate(plan):
            try:capability=capability_for(task,index,entry)
            except (ValueError,TypeError,KeyError):continue
            observed.setdefault(entry.get('agent_id'),set()).add(capability)
    groups={}
    for agent in agents:
        if agent['status']!='active':continue
        capability=agent['capability']
        if capability not in CATALOG:
            evidence=observed.get(agent['id'],set())
            capability=next(iter(evidence)) if len(evidence)==1 else _legacy_capability(agent)
        groups.setdefault(capability,[]).append(agent)
    archived=0
    for capability,group in groups.items():
        group.sort(key=lambda a:(a['score']>=0,a['score'],a['uses'],a['id']),reverse=True)
        canonical=group[0];aid=canonical['id'];ids={a['id'] for a in group}
        aliases={a['id'] for a in agents if a.get('canonical_id') in ids}
        related=ids|aliases
        ratings=[]
        for task in history:
            if task['rating'] is not None and any(step.get('agent_id') in related for step in json.loads(task['plan'])):
                ratings.append(task['rating'])
        score=sum(ratings) if ratings else sum(a['score'] for a in group)
        name,instructions=CATALOG[capability]
        # Keep the capability's identity and feedback visible. Reuse requires an
        # outcome review; a fresh identical template must not erase failures.
        status='needs_review' if score<0 else 'active'
        db.execute('UPDATE agents SET capability=?,name=?,role=?,instructions=?,uses=?,score=?,status=?,last_used=? WHERE id=?',
                   (capability,name,capability,instructions,sum(a['uses'] for a in group),score,status,max(a['last_used'] for a in group),aid))
        for duplicate in group[1:]:
            db.execute("UPDATE agents SET capability=?,status='archived',canonical_id=? WHERE id=?",(capability,aid,duplicate['id']))
            archived+=1
        # Flatten existing aliases when their prior canonical is consolidated.
        for alias in aliases:
            db.execute('UPDATE agents SET canonical_id=? WHERE id=?',(aid,alias))
    return {'archived':archived,'active':db.execute("SELECT count(*) FROM agents WHERE status='active'").fetchone()[0]}

def select_team(db,task,proposed):
    task=dict(task)
    strategy=json.loads(task.get('strategy') or '{}')
    if task.get('kind')=='chat' and task.get('route') in ('','chat','adaptive'):
        planned=strategy.get('steps',[])
        if strategy.get('mode')!='work' or not planned:
            raise ValueError('Agent selection requires a saved work strategy')
        if len(proposed)!=len(planned)+1:
            raise ValueError('The team must contain every saved strategy step followed by one outcome reviewer')
        for index,(entry,step) in enumerate(zip(proposed,planned),1):
            if any(entry.get(key)!=step.get(key) for key in ('name','role','instructions')):
                raise ValueError(f'Agent assignment {index} differs from the saved strategy')
        if proposed[-1].get('role')!='review':
            raise ValueError('The final agent must be an outcome reviewer')
    consolidate(db)
    steps=[]
    for index,entry in enumerate(proposed):
        name=str(entry['name'])[:80];role=str(entry['role'])[:80];instructions=str(entry['instructions'])[:1600]
        if not all(value.strip() for value in (name,role,instructions)):raise ValueError('Empty agent definition')
        capability=capability_for(task,index,entry)
        agent=db.execute("SELECT * FROM agents WHERE capability=? AND status='active' AND score>=0 ORDER BY score DESC,uses DESC,id LIMIT 1",(capability,)).fetchone()
        review_required=False
        if not agent:
            agent=db.execute("SELECT * FROM agents WHERE capability=? AND status='needs_review' ORDER BY score DESC,uses DESC,id LIMIT 1",(capability,)).fetchone()
            review_required=agent is not None
        if agent:
            aid=agent['id'];selection='reused'
            reason=(f'Reused the existing {capability} agent with its feedback preserved. Its results require explicit outcome review because earlier feedback identified problems.'
                    if review_required else f'Reused the existing {capability} capability; the topic and task instructions do not require a new agent.')
        else:
            if db.execute("SELECT count(*) FROM agents WHERE status='active'").fetchone()[0]>=CONFIG['max_agents_total']:
                raise ValueError('Active agent budget reached; review unused templates before creating another capability')
            aid=uuid.uuid4().hex;stable_name,stable_instructions=CATALOG[capability]
            reason='Created a reusable template because no available agent covers this supported capability.'
            db.execute('INSERT INTO agents(id,name,role,instructions,created,capability,status,last_used) VALUES(?,?,?,?,?,?,?,?)',
                       (aid,stable_name,capability,stable_instructions,now(),capability,'active',now()))
            selection='created'
        db.execute('UPDATE agents SET last_used=? WHERE id=?',(now(),aid))
        stable_name=CATALOG[capability][0]
        steps.append({'agent_id':aid,'name':stable_name,'task_name':name,'role':role,'instructions':instructions,
                      'capability':capability,'selection':selection,'selection_reason':reason,'reason':reason,'review_required':review_required})
    if any(step['review_required'] for step in steps) and not any(step['capability']=='review' for step in steps):
        raise ValueError('An agent with negative feedback needs an outcome reviewer; use an owner task before resuming unattended reuse')
    return steps

def record_use(db,aid):
    canonical=resolve_id(db,aid)
    if canonical:db.execute('UPDATE agents SET uses=uses+1,last_used=? WHERE id=?',(now(),canonical))

def apply_rating(db,plan,difference):
    ids={resolved for step in plan if (resolved:=resolve_id(db,step.get('agent_id'))) is not None}
    for aid in ids:
        db.execute("UPDATE agents SET score=score+?,status=CASE WHEN status IN ('active','needs_review') THEN CASE WHEN score+?<0 THEN 'needs_review' ELSE 'active' END ELSE status END WHERE id=?",(difference,difference,aid))
