"""Durable owner-selected learning sessions and independently checked promotion."""
import json
import secrets
import time
import uuid
from .common import now, event

TOPIC_IDS = ('agent-use', 'data-checks', 'web-basics')


def ensure_schema(db):
    db.executescript('''
    INSERT OR IGNORE INTO settings VALUES('learning_enabled','false');
    INSERT OR IGNORE INTO settings VALUES('learning_session_id','');
    CREATE TABLE IF NOT EXISTS learning_sessions(
      id TEXT PRIMARY KEY,status TEXT NOT NULL,topic TEXT NOT NULL,started TEXT NOT NULL,
      ended TEXT NOT NULL DEFAULT '',deadline REAL NOT NULL,max_cycles INTEGER NOT NULL,
      completed_cycles INTEGER NOT NULL DEFAULT 0,previous_mode TEXT NOT NULL,
      current_task_id TEXT NOT NULL DEFAULT '',progress TEXT NOT NULL DEFAULT '{}');
    CREATE TABLE IF NOT EXISTS learning_runs(
      id TEXT PRIMARY KEY,session_id TEXT NOT NULL,task_id TEXT NOT NULL UNIQUE,
      topic TEXT NOT NULL,variant INTEGER NOT NULL,status TEXT NOT NULL,started TEXT NOT NULL,
      ended TEXT NOT NULL DEFAULT '',report TEXT NOT NULL DEFAULT '{}',skill_id TEXT NOT NULL DEFAULT '');
    CREATE INDEX IF NOT EXISTS learning_runs_session ON learning_runs(session_id,started);
    ''')


def _setting(db, key, fallback=''):
    row = db.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
    return row['value'] if row else fallback


def enabled(db):
    return _setting(db, 'learning_enabled', 'false') == 'true'


def _session(db):
    row = db.execute('SELECT * FROM learning_sessions WHERE id=?', (_setting(db, 'learning_session_id'),)).fetchone()
    return dict(row) if row else None


def snapshot(db):
    session = _session(db)
    if session:
        session['progress'] = json.loads(session['progress'])
    runs = [dict(row) for row in db.execute('SELECT * FROM learning_runs ORDER BY started DESC,rowid DESC LIMIT 12')]
    for run in runs:
        run['report'] = json.loads(run['report'])
    return {'enabled': enabled(db), 'session': session, 'latest_runs': runs}


def _choose_topic(db, session):
    if session['topic'] != 'auto':
        return session['topic']
    # Cover different weaknesses in a session; favour a recorded weak topic on
    # the next session. News collection is not an assessment goal.
    tried = {row['topic'] for row in db.execute('SELECT topic FROM learning_runs WHERE session_id=?', (session['id'],))}
    candidates = [topic for topic in TOPIC_IDS if topic not in tried] or list(TOPIC_IDS)
    scores = {}
    for row in db.execute("SELECT topic,report FROM learning_runs WHERE status='completed' ORDER BY started DESC,rowid DESC LIMIT 1000"):
        if row['topic'] not in scores:
            report = json.loads(row['report'])
            scores[row['topic']] = report.get('candidate_passed', 0) / max(1, report.get('total', 4))
    failures = ' '.join(row['error']+' '+row['goal'] for row in db.execute("SELECT error,goal FROM tasks WHERE kind<>'self_learning' AND status='failed' ORDER BY updated DESC LIMIT 5")).lower()
    if any(term in failures for term in ('html', 'website', 'browser', 'label', 'overflow')) and 'web-basics' in candidates:
        scores.setdefault('web-basics', -1)
    if any(term in failures for term in ('json', 'calculate', 'total', 'data')) and 'data-checks' in candidates:
        scores.setdefault('data-checks', -1)
    return min(candidates, key=lambda topic: (scores.get(topic, 0), TOPIC_IDS.index(topic)))


def _schedule(db, session, epoch):
    tid, rid = uuid.uuid4().hex, uuid.uuid4().hex
    topic = _choose_topic(db, session)
    variant = secrets.randbelow(1000000) + (2_000_000 if topic == 'web-basics' else 0)
    state = {'session_id': session['id'], 'run_id': rid, 'topic': topic, 'variant': variant,
             'cycle': session['completed_cycles']+1, 'baseline_progress': [], 'practice': [], 'candidate_progress': []}
    db.execute('INSERT INTO tasks(id,goal,status,created,updated,epoch,kind,route,learning) VALUES(?,?,?,?,?,?,?,?,?)',
               (tid, 'Learning practice: '+topic, 'queued', now(), now(), epoch, 'self_learning', 'learning_mode', json.dumps(state)))
    db.execute('INSERT INTO learning_runs(id,session_id,task_id,topic,variant,status,started) VALUES(?,?,?,?,?,?,?)',
               (rid, session['id'], tid, topic, variant, 'queued', now()))
    progress = {'phase': 'queued', 'note': 'Preparing measured practice: '+topic, 'details': {}}
    db.execute('UPDATE learning_sessions SET current_task_id=?,progress=? WHERE id=?', (tid, json.dumps(progress), session['id']))
    event(db, 'learning_mode', 'Queued practice cycle '+str(state['cycle'])+': '+topic, tid)


def _exit(db, reason, *, invalidate=True, restore=True):
    session = _session(db)
    ctl = dict(db.execute('SELECT * FROM control WHERE id=1').fetchone())
    db.execute("UPDATE settings SET value='false' WHERE key='learning_enabled'")
    if invalidate:
        ctl['epoch'] += 1
    mode = ctl['mode']
    if restore and session and mode == 'ready':
        mode = session['previous_mode']
    db.execute('UPDATE control SET mode=?,epoch=? WHERE id=1', (mode, ctl['epoch']))
    if session:
        active = [row['task_id'] for row in db.execute("SELECT task_id FROM learning_runs WHERE session_id=? AND status IN ('queued','running')", (session['id'],))]
        for tid in active:
            db.execute("UPDATE tasks SET status='cancelled',updated=? WHERE id=? AND status IN ('queued','running')", (now(), tid))
        run_status = 'time_limit' if reason == 'time_limit' else 'cancelled'
        db.execute("UPDATE learning_runs SET status=?,ended=? WHERE session_id=? AND status IN ('queued','running')", (run_status, now(), session['id']))
        progress = {'phase': reason, 'note': {'completed': 'Learning session completed. Normal work is available.',
                     'time_limit': 'Learning time limit reached. Saved results were preserved.',
                     'stopped': 'Learning stopped. Saved results were preserved.'}.get(reason, 'Learning ended. Saved results were preserved.'), 'details': {}}
        db.execute('UPDATE learning_sessions SET status=?,ended=?,progress=? WHERE id=?', (reason, now(), json.dumps(progress), session['id']))
        event(db, 'learning_mode', progress['note'])
    # A returning normal session gets a fresh idle grace period.
    db.execute("UPDATE settings SET value=? WHERE key='last_interaction'", (str(time.time()),))


def stop(db):
    if enabled(db):
        _exit(db, 'stopped', invalidate=False, restore=False)


def expire(db):
    if not enabled(db):
        return False
    session = _session(db)
    if not session or session['status'] != 'running':
        _exit(db, 'interrupted')
        return True
    if time.time() >= session['deadline']:
        _exit(db, 'time_limit')
        return True
    if session['completed_cycles'] >= session['max_cycles']:
        _exit(db, 'completed')
        return True
    return False


def owner(db, kind, payload, ctl):
    if kind != 'learning_mode':
        return None
    if not isinstance(payload.get('enabled'), bool):
        raise ValueError('Choose Learning Mode on or off')
    if not payload['enabled']:
        if enabled(db):
            _exit(db, 'stopped')
        return snapshot(db)
    if enabled(db):
        return snapshot(db)
    if ctl['mode'] in ('stopped', 'locked'):
        raise PermissionError('Press Resume before starting Learning Mode')
    topic = payload.get('topic', 'auto')
    minutes, cycles = payload.get('minutes', 20), payload.get('max_cycles', 3)
    if topic not in ('auto', *TOPIC_IDS):
        raise ValueError('Choose one of the available practice topics')
    if type(minutes) is not int or not 5 <= minutes <= 60 or type(cycles) is not int or not 1 <= cycles <= 6:
        raise ValueError('Choose 5–60 minutes and 1–6 practice cycles')
    epoch = ctl['epoch']+1
    db.execute("UPDATE control SET mode='ready',epoch=? WHERE id=1", (epoch,))
    db.execute("UPDATE tasks SET status='queued',updated=? WHERE status='running' AND kind<>'self_learning'", (now(),))
    sid = uuid.uuid4().hex
    db.execute('INSERT INTO learning_sessions(id,status,topic,started,deadline,max_cycles,previous_mode) VALUES(?,?,?,?,?,?,?)',
               (sid, 'running', topic, now(), time.time()+minutes*60, cycles, ctl['mode']))
    db.execute("UPDATE settings SET value='true' WHERE key='learning_enabled'")
    db.execute("UPDATE settings SET value=? WHERE key='learning_session_id'", (sid,))
    _schedule(db, _session(db), epoch)
    return snapshot(db)


def _append_only(state, key, value, limit):
    old = state.get(key, [])
    if not isinstance(value, list) or len(value) > limit or value[:len(old)] != old:
        raise ValueError(key+' must preserve saved records and stay within the exercise budget')
    if any(not isinstance(item, dict) for item in value):
        raise ValueError('Practice records must be objects')
    state[key] = value


def _case_records(topic, variant, key, records):
    from .learning_exercises import evaluation_cases, practice_cases, grade
    cases = practice_cases(topic) if key == 'practice' else evaluation_cases(topic, variant)
    if len(records) > len(cases):
        raise ValueError('Too many exercise records')
    checked = []
    for case, record in zip(cases, records):
        if not isinstance(record, dict) or record.get('case_id') != case['id'] or not isinstance(record.get('response'), (str, dict)):
            raise ValueError('Exercise progress must follow the fixed case order')
        if len(json.dumps(record['response'])) > 7000:
            raise ValueError('Exercise response exceeds its budget')
        normalized = {'case_id': record['case_id'], 'response': record['response']}
        if key == 'practice':
            normalized['assessment'] = grade(case, record['response'])
        checked.append(normalized)
    return checked


def _advance(db, task, report, skill_id='', status='completed'):
    state = json.loads(task['learning'])
    db.execute('UPDATE learning_runs SET status=?,ended=?,report=?,skill_id=? WHERE id=?',
               (status, now(), json.dumps(report), skill_id, state['run_id']))
    message = report.get('reason', 'Practice finished without verified improvement.')
    db.execute('UPDATE tasks SET status=?,result=?,error=?,updated=? WHERE id=?',
               (status, message, message[:2000] if status=='failed' else '', now(), task['id']))
    db.execute('UPDATE learning_sessions SET completed_cycles=completed_cycles+1 WHERE id=?', (state['session_id'],))
    session = _session(db)
    if time.time() >= session['deadline']:
        _exit(db, 'time_limit')
    elif session['completed_cycles'] >= session['max_cycles']:
        _exit(db, 'completed')
    else:
        ctl = db.execute('SELECT epoch FROM control WHERE id=1').fetchone()
        _schedule(db, session, ctl['epoch'])
    return {'ok': True, 'report': report, 'skill_id': skill_id, 'learning_mode': snapshot(db)}


def best_practice_draft(drafts):
    """Keep the first draft unless the revision improves without regressions."""
    if not drafts or any(len(draft.get('responses', [])) != 2 for draft in drafts):
        raise ValueError('Complete the two practice checks for each proposed lesson')
    chosen = drafts[0]
    for draft in drafts[1:]:
        old = [item['assessment']['passed'] for item in chosen['responses']]
        new = [item['assessment']['passed'] for item in draft['responses']]
        if sum(new) > sum(old) and all(not passed or new[index] for index, passed in enumerate(old)):
            chosen = draft
    return chosen


def worker(db, kind, payload, task):
    if task['kind'] != 'self_learning':
        if kind.startswith('learning_'):
            raise PermissionError('Learning operations require a learning session')
        return None
    if not enabled(db):
        raise PermissionError('Learning Mode is no longer active')
    if kind not in ('fetch', 'audit', 'learning_progress', 'learning_finish', 'fail'):
        raise PermissionError('Learning Mode allows study and measured exercises only')
    state = json.loads(task['learning'])
    session = _session(db)
    if not session or state.get('session_id') != session['id'] or task['id'] != session['current_task_id']:
        raise PermissionError('Learning task is outside the current session')
    if kind == 'learning_progress':
        details = payload.get('details', {})
        if not isinstance(details, dict) or len(json.dumps(details)) > 35000:
            raise ValueError('Learning progress exceeds its budget')
        for context_key in ('base_instructions','candidate_base_instructions'):
            if context_key in details:
                value=details[context_key]
                if not isinstance(value,str) or len(value)>6000:
                    raise ValueError('Base instructions exceed the comparison budget')
                if state.get(context_key) not in (None,value) or (state.get('baseline_progress') and context_key not in state):
                    raise ValueError('Base instructions are frozen for this comparison')
                if context_key=='base_instructions' and context_key not in state:
                    from .curriculum import practice_context
                    value = practice_context(db, state['topic'])
                state[context_key]=value
        for key, limit in (('baseline_progress', 4), ('practice', 4), ('candidate_progress', 4)):
            if key in details:
                if key in ('baseline_progress', 'practice') and state.get('candidate_instructions') and details[key] != state.get(key, []):
                    raise ValueError('Baseline and practice are frozen after candidate selection')
                if key == 'candidate_progress' and not state.get('candidate_instructions'):
                    raise ValueError('Freeze the candidate before its assessment')
                if key == 'baseline_progress' and any(context_key not in state for context_key in ('base_instructions','candidate_base_instructions')):
                    raise ValueError('Freeze both comparison contexts before the baseline')
                if not isinstance(details[key],list):
                    raise ValueError('Exercise records must be a list')
                checked = _case_records(state['topic'],state['variant'],key,details[key])
                _append_only(state, key, checked, limit)
        if 'baseline' in details:
            value = details['baseline']
            if not isinstance(value, list) or len(value) != 4 or state.get('baseline') not in (None, value):
                raise ValueError('Baseline needs four frozen assessment records')
            if state.get('baseline_progress') != value:
                raise ValueError('Baseline differs from saved progress')
            value = _case_records(state['topic'],state['variant'],'baseline',value)
            state['baseline'] = value
        if 'draft' in details or 'draft_responses' in details:
            if state.get('candidate_instructions') or not state.get('baseline') or len(state.get('practice', [])) != 2:
                raise ValueError('Try lessons after practice and before the final candidate is frozen')
            from .learning_exercises import validate_candidate, practice_instruction_text
            from .curriculum import practice_context
            drafts = state.setdefault('lesson_drafts', [])
            if 'draft' in details:
                draft = details['draft']
                if not isinstance(draft, dict) or type(draft.get('index')) is not int or draft['index'] != len(drafts) or len(drafts) >= 2:
                    raise ValueError('At most two lesson proposals can be tried in order')
                if drafts and len(drafts[-1]['responses']) != 2:
                    raise ValueError('Finish the current lesson trial first')
                instructions = validate_candidate(draft.get('instructions'))
                drafts.append({'instructions':instructions,'context':practice_context(db,state['topic'],candidate_text=practice_instruction_text(instructions)),
                               'responses':[]})
            if 'draft_responses' in details:
                value = details['draft_responses']
                if not isinstance(value, dict) or type(value.get('index')) is not int or value['index'] != len(drafts)-1:
                    raise ValueError('Responses must belong to the current lesson trial')
                records = value.get('responses')
                if not isinstance(records, list):
                    raise ValueError('Lesson trial responses must be a list')
                normalized = _case_records(state['topic'],state['variant'],'practice',records)
                _append_only(drafts[-1], 'responses', normalized, 2)
        if 'candidate_instructions' in details:
            value = details['candidate_instructions']
            if not state.get('baseline') or not isinstance(value, str) or not 40 <= len(value) <= 1200:
                raise ValueError('A candidate needs a completed baseline and 40–1200 characters')
            if len(state.get('practice',[]))!=2:
                raise ValueError('Complete both practice exercises before freezing a candidate')
            from .learning_exercises import validate_candidate, practice_instruction_text
            from .curriculum import practice_context
            value=validate_candidate(value)
            if state.get('lesson_drafts') and best_practice_draft(state['lesson_drafts'])['instructions'] != value:
                raise ValueError('The candidate must match the best checked practice proposal')
            if state.get('candidate_instructions') not in (None, value):
                raise ValueError('The candidate is frozen before assessment')
            state['candidate_instructions'] = value
            # Freeze the exact selected bundle with the real lesson length. A
            # short placeholder can give later skills a larger excerpt budget.
            if 'candidate_context' not in state:
                state['candidate_context'] = practice_context(db, state['topic'], candidate_text=practice_instruction_text(value))
        phase = str(payload.get('phase', 'working'))[:60]
        note = str(payload.get('note', 'Learning practice is running'))[:400]
        progress = {'phase': phase, 'note': note, 'details': details}
        db.execute('UPDATE tasks SET learning=?,updated=? WHERE id=?', (json.dumps(state), now(), task['id']))
        db.execute("UPDATE learning_runs SET status='running' WHERE id=?", (state['run_id'],))
        db.execute('UPDATE learning_sessions SET progress=? WHERE id=?', (json.dumps(progress), session['id']))
        return {'ok': True, 'state': state}
    if kind == 'fail':
        error = str(payload.get('error', 'Learning practice failed'))[:1000]
        event(db, 'learning_failed', error, task['id'])
        return _advance(db, task, {'promotable': False, 'reason': error}, status='failed')
    if kind == 'learning_finish':
        from .learning_exercises import verify_report, TOPICS, practice_instruction_text
        from .curriculum import practice_context
        report = payload.get('report')
        if not isinstance(report, dict) or len(json.dumps(report)) > 70000:
            raise ValueError('Invalid learning report')
        for key in ('topic', 'variant', 'candidate_instructions', 'baseline'):
            if key not in state or report.get(key) != state[key]:
                raise ValueError('Learning report differs from frozen '+key)
        if report.get('candidate') != state.get('candidate_progress'):
            raise ValueError('Candidate results differ from saved assessment progress')
        if report.get('practice', []) != state.get('practice', []):
            raise ValueError('Practice report differs from saved practice')
        metrics = verify_report(report)
        # Ignore worker/model claims. Only the deterministic verifier controls
        # promotion, and source provenance comes from actual Guardian fetches.
        stored = {key: report[key] for key in ('topic', 'variant', 'candidate_instructions', 'baseline', 'candidate')}
        stored.update(practice=state.get('practice', []), sources=json.loads(task['sources']), **metrics)
        stored['practice_trials'] = [{'instructions':draft['instructions'],
                                     'passed':sum(item['assessment']['passed'] for item in draft['responses']),
                                     'total':len(draft['responses'])}
                                    for draft in state.get('lesson_drafts', [])]
        skill_id = ''
        if metrics['promotable']:
            name = TOPICS[state['topic']]['skill_name']
            previous = db.execute('SELECT id FROM skills WHERE name=? ORDER BY version DESC LIMIT 1', (name,)).fetchone()
            # An owner-edited skill with this name is not replaced automatically.
            if previous and not previous['id'].startswith('hive-practice-'):
                stored['promotion_blocked'] = 'An owner skill with this name is preserved.'
            elif (practice_context(db, state['topic']) != state['base_instructions'] or
                  practice_context(db, state['topic'], candidate_text=practice_instruction_text(state['candidate_instructions'])) != state.get('candidate_context')):
                stored['promotion_blocked'] = 'The selected normal-mode workflows changed during assessment. This result needs a new comparison.'
            else:
                version = db.execute('SELECT coalesce(max(version),0)+1 FROM skills WHERE name=?', (name,)).fetchone()[0]
                db.execute("UPDATE skills SET status='archived' WHERE name=?", (name,))
                skill_id = 'hive-practice-local2-'+uuid.uuid4().hex
                instructions = practice_instruction_text(state['candidate_instructions'])
                db.execute('INSERT INTO skills VALUES(?,?,?,?,?,?)', (skill_id, name, instructions, version, 'approved', now()))
                event(db, 'learning_promoted', name+' v'+str(version)+' retained for normal tasks.', task['id'])
        stored['promoted'] = bool(skill_id)
        return _advance(db, task, stored, skill_id)
    return None
