"""Separate permission process. Model output never executes as Python or shell code."""
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
import threading
import uuid
import time
from . import features
from . import learning_mode
from .warehouse import pack, hydrate
from urllib.parse import urlsplit
from html.parser import HTMLParser
import requests
from .common import CONFIG, connect, initialize, now, event, rows
from .common import ROOT
from .calculator import calculate

from .atlas import Client, pin
ARCHIVE=Client(ROOT/'data'/'atlas.sqlite3')
LOCK = threading.RLock()
ADMIN = os.environ['HIVE_ADMIN_KEY']
WORKER = os.environ['HIVE_WORKER_KEY']
NETWORK_SLOT = threading.BoundedSemaphore(1)

def _research_lease(db,kind,payload):
    ctl=dict(db.execute('SELECT * FROM control WHERE id=1').fetchone())
    if ctl['mode']!='ready' or payload.get('epoch')!=ctl['epoch']:
        raise PermissionError('Guardian blocked research: paused, stopped, locked, or expired task lease.')
    task=db.execute("SELECT * FROM tasks WHERE id=? AND status='running' AND epoch=?",
                    (payload.get('task_id'),ctl['epoch'])).fetchone()
    if task is None: raise PermissionError('No active task lease')
    if learning_mode.enabled(db) and task['kind']!='self_learning':
        raise PermissionError('Normal work is held while Learning Mode is active')
    if task['kind']=='background' and (features.setting(db,'idle_enabled')!='true' or
        time.time()-float(features.setting(db,'last_interaction'))<CONFIG.get('idle_after_seconds',300)):
        raise PermissionError('Idle reading is disabled or interrupted')
    from .internet import allowed
    allowed(task,kind,payload)
    learning_mode.worker(db,kind,payload,task)
    sources=json.loads(task['sources']) if task['kind']=='self_learning' else []
    cached=None
    if kind=='fetch':
        cached=next((s for s in hydrate(sources,db) if s['url']==str(payload['url'])),None)
        if task['kind']=='self_learning' and not cached and len(sources)>=2:
            raise ValueError('A learning cycle reads at most two source documents')
    return task,sources,cached

def research_operation(kind,payload):
    """Check a lease, read without the policy lock, then recheck before saving."""
    from .research_io import fetch_text, search
    with LOCK,connect() as db: learning_mode.expire(db)
    with LOCK,connect() as db:
        _,_,cached=_research_lease(db,kind,payload)
        if cached is not None: return cached
    if not NETWORK_SLOT.acquire(blocking=False):
        raise ValueError('Another research request is active; retry after it finishes.')
    try:
        # No policy lock or database transaction is held during network I/O.
        # Owner Stop/Pause and health requests remain available if a source stalls.
        from .internet import domains
        result=fetch_text(str(payload['url']),domains()) if kind=='fetch' else search(payload.get('query',''))
        with LOCK,connect() as db: learning_mode.expire(db)
        with LOCK,connect() as db:
            task,sources,cached=_research_lease(db,kind,payload)
            if cached is not None: return cached
            tid=task['id']
            if kind=='search':
                event(db,'search','Wikipedia search: '+str(payload.get('query',''))[:240],tid)
                return result
            entry={**result,'retrieved':now()}
            if task['kind']=='background' and payload.get('atlas'):
                if (features.setting(db,'idle_enabled')!='true' or
                    time.time()-float(features.setting(db,'last_interaction'))<CONFIG.get('idle_after_seconds',300)):
                    raise PermissionError('Idle reading interrupted')
                title=str(payload['atlas'])[:100]
                receipt=ARCHIVE.call('put',(title,entry['url'],entry['retrieved'],entry['text']))
                event(db,'source','Atlas '+title+' '+entry['url'],tid)
                return receipt
            ref=pack(db,[entry])[0]
            if task['kind']=='self_learning':
                db.execute('UPDATE tasks SET sources=? WHERE id=?',(json.dumps(sources+[ref]),tid))
            event(db,'source','Fetched '+entry['url'],tid)
            return {**ref,'text':entry['text']}
    finally:
        NETWORK_SLOT.release()

def control():
    with LOCK, connect() as db:
        learning_mode.expire(db)
        state=dict(db.execute('SELECT mode,epoch FROM control WHERE id=1').fetchone())
        settings={r['key']:r['value'] for r in db.execute('SELECT * FROM settings')}
        state['learning_enabled']=learning_mode.enabled(db)
        state['foreground_pending']=not state['learning_enabled'] and bool(db.execute("SELECT id FROM tasks WHERE status='queued' AND kind NOT IN ('background','self_learning') LIMIT 1").fetchone())
        state['idle_allowed']=not state['learning_enabled'] and settings.get('idle_enabled')=='true' and time.time()-float(settings.get('last_interaction','0'))>=CONFIG.get('idle_after_seconds',300)
        return state

def operate(kind, payload, admin=False):
    if not admin and kind in ('fetch','search'):
        return research_operation(kind,dict(payload))
    # Commit expiry even when the following stale worker call is rejected.
    with LOCK, connect() as expiry_db:
        learning_mode.expire(expiry_db)
    with LOCK, connect() as db:
        ctl = dict(db.execute('SELECT * FROM control WHERE id=1').fetchone())
        if admin:
            extra=learning_mode.owner(db,kind,payload,ctl)
            if extra is not None: return extra
            extra=features.owner(db,kind,payload,ctl)
            if extra is not None: return extra
            if kind == 'control':
                mode = payload['mode']
                if mode not in ('ready','paused','stopped','locked'):
                    raise ValueError('Unknown control mode')
                # Every STOP/LOCK invalidates outstanding worker leases, even after resume.
                epoch = ctl['epoch'] + (mode in ('stopped','locked'))
                db.execute('UPDATE control SET mode=?,epoch=? WHERE id=1', (mode,epoch))
                if mode in ('stopped','locked'):
                    db.execute("UPDATE tasks SET status='cancelled',updated=? WHERE status IN ('queued','running')", (now(),))
                    learning_mode.stop(db)
                event(db, 'control', mode)
                return {'mode':mode,'epoch':epoch}
            if kind == 'submit':
                if ctl['mode'] in ('stopped','locked'):
                    raise PermissionError('Resume HIVE before adding a task.')
                goal = str(payload.get('goal','')).strip()
                if not 1 <= len(goal) <= CONFIG['max_goal_chars']:
                    raise ValueError('Task must contain 1–4000 characters.')
                # Both composers use the adaptive brain and durable chat history.
                # Historical legacy tasks remain readable but are no longer created.
                sent=features.owner(db,'chat_send',{'message':goal},ctl)
                return {'id':sent['task_id'],**sent}
            if kind == 'memory_review':
                status = payload['status']
                if status not in ('approved','rejected'):
                    raise ValueError('Invalid review')
                if db.execute('UPDATE memories SET status=? WHERE id=?',(status,payload['id'])).rowcount != 1:
                    raise ValueError('Memory not found')
                event(db,'memory_review',status)
                return {'ok':True}
            if kind == 'rate':
                rating = int(payload['rating'])
                if rating not in (-1,1):
                    raise ValueError('Rating must be -1 or 1')
                task = db.execute("SELECT * FROM tasks WHERE id=? AND status='completed'",(payload['id'],)).fetchone()
                if not task:
                    raise ValueError('Completed task not found')
                difference = rating - (task['rating'] or 0)
                db.execute('UPDATE tasks SET rating=? WHERE id=?',(rating,task['id']))
                from .agent_registry import apply_rating
                apply_rating(db,json.loads(task['plan']),difference)
                event(db,'rating',str(rating),task['id'])
                return {'ok':True}
            if kind == 'skill':
                name, instructions = str(payload['name']).strip(), str(payload['instructions']).strip()
                if not name or not instructions or len(instructions)>4000 or len(name)>80:
                    raise ValueError('Invalid skill')
                version = db.execute('SELECT COALESCE(MAX(version),0)+1 FROM skills WHERE name=?',(name,)).fetchone()[0]
                db.execute("UPDATE skills SET status='archived' WHERE name=?",(name,))
                db.execute('INSERT INTO skills VALUES(?,?,?,?,?,?)',(uuid.uuid4().hex,name,instructions,version,'approved',now()))
                return {'ok':True}
            raise PermissionError('Unknown owner operation')

        if ctl['mode'] != 'ready' or payload.get('epoch') != ctl['epoch']:
            raise PermissionError('Guardian blocked action: paused, stopped, locked, or expired task lease.')
        if kind=='idle_tick': return features.idle_tick(db,ctl)
        tid = payload.get('task_id')
        if kind == 'claim':
            idle_allowed=features.setting(db,'idle_enabled')=='true' and time.time()-float(features.setting(db,'last_interaction'))>=CONFIG.get('idle_after_seconds',300)
            if learning_mode.enabled(db):
                task=db.execute("SELECT * FROM tasks WHERE status IN ('running','queued') AND kind='self_learning' ORDER BY created LIMIT 1").fetchone()
            else:
                task = db.execute("SELECT * FROM tasks WHERE status IN ('running','queued') AND kind<>'self_learning' AND (kind<>'background' OR ?) ORDER BY CASE kind WHEN 'background' THEN 1 ELSE 0 END,CASE status WHEN 'running' THEN 0 ELSE 1 END,created LIMIT 1",(idle_allowed,)).fetchone()
            if not task:
                return {'task':None}
            db.execute("UPDATE tasks SET status='running',updated=?,epoch=? WHERE id=?",(now(),ctl['epoch'],task['id']))
            task = dict(task)
            task.update(status='running',epoch=ctl['epoch'])
            event(db,'started','Task execution started or resumed',task['id'])
            return {'task':task}
        task = db.execute("SELECT * FROM tasks WHERE id=? AND status='running' AND epoch=?",(tid,ctl['epoch'])).fetchone()
        if not task:
            raise PermissionError('No active task lease')
        if learning_mode.enabled(db) and task['kind']!='self_learning':
            raise PermissionError('Normal work is held while Learning Mode is active')
        extra=learning_mode.worker(db,kind,payload,task)
        if extra is not None: return extra
        extra=features.worker(db,kind,payload,task)
        if extra is not None: return extra
        if kind=='offline_round' and task['kind']=='background':
            if features.setting(db,'idle_enabled')!='true' or time.time()-float(features.setting(db,'last_interaction'))<CONFIG.get('idle_after_seconds',300):
                raise PermissionError('Idle learning is paused')
            from .local_web import cycle
            return {'result':cycle(ROOT/'data'/'web_local_v2.z',tid)}
        if kind=='atlas_find' and task['kind']=='chat':
            if not (ROOT/'data'/'atlas.sqlite3').exists():return {'hits':[]}
            return {'hits':ARCHIVE.call('find',task['goal'])}
        if kind == 'calculate':
            expression=str(payload['expression'])
            answer=calculate(expression)
            event(db,'calculator',expression+' = '+str(answer),tid)
            return {'expression':expression,'answer':answer}
        if kind == 'memory_used':
            ids=payload.get('ids',[])
            if not isinstance(ids,list) or len(ids)>3 or any(not isinstance(i,str) for i in ids):
                raise ValueError('Invalid memory references')
            for mid in ids:
                if not db.execute("SELECT 1 FROM memories WHERE id=? AND status IN ('approved','retained','reference')",(mid,)).fetchone():
                    raise ValueError('Memory is not available for reuse')
            db.execute('UPDATE tasks SET reused_memory=? WHERE id=?',(json.dumps(ids),tid))
            if ids: event(db,'memory_reused','Used memory entries: '+', '.join(ids),tid)
            return {'ok':True}
        if kind == 'plan':
            if json.loads(task['plan']):
                raise PermissionError('Task already has a plan')
            proposed = payload['steps']
            if not isinstance(proposed,list) or not 1 <= len(proposed) <= CONFIG['max_agents_per_task']:
                raise ValueError('Agent limit exceeded')
            from .agent_registry import select_team
            steps=select_team(db,task,proposed)
            db.execute('UPDATE tasks SET plan=?,updated=? WHERE id=?',(json.dumps(steps),now(),tid))
            event(db,'agents','Selected task team: '+', '.join(s['name']+' ('+s['selection']+')' for s in steps),tid)
            return {'steps':steps}
        if kind == 'checkpoint':
            outputs=payload['outputs']
            old=json.loads(task['outputs']); plan=json.loads(task['plan'])
            if not isinstance(outputs,list) or len(outputs)!=len(old)+1 or len(outputs)>len(plan) or outputs[:-1]!=old:
                raise ValueError('Checkpoint must append exactly one step')
            if len(json.dumps(outputs))>50000:
                raise ValueError('Checkpoint budget exceeded')
            sources=payload.get('sources',json.loads(task['sources']))
            if not isinstance(sources,list) or len(json.dumps(sources))>60000: raise ValueError('Source budget exceeded')
            sources=pack(db,sources)
            db.execute('UPDATE tasks SET outputs=?,sources=?,updated=? WHERE id=?',(json.dumps(outputs),json.dumps(sources),now(),tid))
            from .agent_registry import record_use
            record_use(db,plan[len(old)]['agent_id'])
            event(db,'checkpoint',plan[len(old)]['name']+' completed',tid)
            return {'ok':True}
        if kind == 'finish':
            if (len(json.loads(task['outputs']))!=len(json.loads(task['plan'])) or not json.loads(task['plan'])) and not (task['kind']=='chat' and task['route']=='chat'):
                raise ValueError('Incomplete task')
            if task['kind']=='chat':
                from .adaptive import artifact_requested
                strategy=json.loads(task['strategy'])
                for step in strategy.get('steps',[]):
                    if step.get('tool')=='mkdir' and not features.project_folder(tid,step['input']).is_dir():
                        raise ValueError('The requested folder does not exist; a description cannot complete folder creation.')
                needs_file=artifact_requested(task['goal']) or any(s.get('tool')=='write' for s in strategy.get('steps',[]))
                if needs_file:
                    if not task['artifact']:
                        raise ValueError('The requested file was not saved. A description cannot complete a creation task.')
                    # Check the actual file rather than trusting a model-written receipt.
                    try: features.result_receipt(tid,task['artifact'])
                    except (FileNotFoundError,OSError) as error:
                        raise ValueError('The saved result is no longer available; creation is incomplete.') from error
            result=str(payload['result'])[:18000]
            if not result.strip():
                raise ValueError('Empty result')
            sources=payload.get('sources',[])
            if not isinstance(sources,list):
                raise ValueError('Invalid sources')
            learning=payload.get('learning')
            memory_status='unreviewed'
            if learning is not None:
                from .learning import assess, render
                if not isinstance(learning,dict): raise ValueError('Invalid learning record')
                saved=json.loads(task['outputs'])
                if len(saved)!=3 or json.loads(task['plan'])[0]['role']!='learning':
                    raise ValueError('Learning requires three completed assessment stages')
                for key,output in zip(('lesson','answers','review'),saved):
                    if learning.get(key)!=json.loads(output['output']):
                        raise ValueError('Learning record differs from saved assessment')
                learning['assessment']=assess(learning['lesson'],learning['answers'],learning['review'],hydrate(task['sources'],db))
                result=render(learning)
                if len(result)>18000: raise ValueError('Learning record is too large')
                if learning['assessment']['checks_passed']: memory_status='retained'
                db.execute('UPDATE tasks SET learning=? WHERE id=?',(json.dumps(learning),tid))
            if task['kind']=='legacy':
                folder=(ROOT/'artifacts'/tid).resolve()
                if not folder.is_relative_to((ROOT/'artifacts').absolute()) or (ROOT/'artifacts').is_symlink():
                    raise PermissionError('Unsafe artifact directory')
                folder.mkdir(parents=True,exist_ok=True)
                artifact=folder/'answer.md'
                if artifact.is_symlink(): raise PermissionError('Unsafe artifact target')
                artifact.write_text(result,encoding='utf-8')
            db.execute("UPDATE tasks SET status='completed',result=?,updated=? WHERE id=?",(result,now(),tid))
            if task['kind']=='legacy':
                db.execute('INSERT INTO memories(id,task_id,content,sources,status,created) VALUES(?,?,?,?,?,?)',(uuid.uuid4().hex,tid,result,json.dumps(sources),memory_status,now()))
            features.answer_message(db,task,result)
            event(db,'completed','Result saved; memory status: '+memory_status,tid)
            return {'ok':True}
        if kind == 'fail':
            features.answer_message(db,task,'I could not complete this request: '+str(payload['error'])[:1000])
            db.execute("UPDATE tasks SET status='failed',error=?,updated=? WHERE id=?",(str(payload['error'])[:2000],now(),tid))
            event(db,'failed',str(payload['error'])[:2000],tid)
            return {'ok':True}
        if kind == 'audit':
            event(db,'worker',str(payload['message']),tid)
            return {'ok':True}
        raise PermissionError('Tool is not allowed')

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_GET(self):
        if self.path!='/health':
            self.send_error(404); return
        self.reply(200, {'ok':True, **control()})
    def reply(self,status,data):
        try:
            b=json.dumps(data).encode(); self.send_response(status)
            self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(b)))
            self.end_headers(); self.wfile.write(b)
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):
            pass  # A disconnected client cannot receive a second error response.
    def do_POST(self):
        key=self.headers.get('Authorization','').removeprefix('Bearer ')
        admin=hmac.compare_digest(key,ADMIN)
        if not admin and not hmac.compare_digest(key,WORKER):
            self.reply(403,{'error':'Unauthorized'}); return
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 0<length<=100000: raise ValueError('Invalid request size')
            payload=json.loads(self.rfile.read(length))
            self.reply(200,operate(self.path.strip('/'),payload,admin))
        except PermissionError as e: self.reply(403,{'error':str(e)})
        except (ValueError,KeyError,TypeError) as e: self.reply(400,{'error':str(e)})
        except Exception as e: self.reply(500,{'error':type(e).__name__+': '+str(e)})

def main():
    import psutil
    os.environ['HIVE_AVAILABLE_CPUS']=json.dumps(psutil.Process().cpu_affinity())
    pin(1)
    initialize()
    with connect() as db:
        features.touch(db)
        # Restart never silently resumes autonomous work.
        db.execute("UPDATE control SET mode='paused',epoch=epoch+1 WHERE id=1")
        db.execute("UPDATE tasks SET status='queued' WHERE status='running'")
    ThreadingHTTPServer(('127.0.0.1',CONFIG['guardian_port']),Handler).serve_forever()

if __name__=='__main__': main()
