"""Owner chat controls and bounded agent tools, enforced by the Guardian."""
import hashlib
import ast
import json
import re
import time
import uuid
from html.parser import HTMLParser
from urllib.parse import quote
import requests
from .common import ROOT, CONFIG, now, event
from .warehouse import pack

def setting(db,key):
    return db.execute('SELECT value FROM settings WHERE key=?',(key,)).fetchone()[0]

def touch(db):
    db.execute("UPDATE settings SET value=? WHERE key='last_interaction'",(str(time.time()),))

def owner(db,kind,payload,ctl):
    from .learning_mode import enabled
    if kind in ('chat_send','retry_task') and enabled(db):
        raise PermissionError('Exit Learning Mode to send messages or resume normal tasks. Your saved work is preserved.')
    if kind=='retry_task':
        if ctl['mode'] in ('stopped','locked'):raise ValueError('Press Resume before retrying')
        task=db.execute("SELECT * FROM tasks WHERE id=? AND status='failed' AND kind='chat'",(payload['id'],)).fetchone()
        if not task:raise ValueError('Only failed chat tasks can be retried; cancelled tasks stay cancelled')
        if db.execute("SELECT count(*) FROM tasks WHERE status IN ('running','queued')").fetchone()[0]>=CONFIG['max_pending_tasks']:raise ValueError('Task queue is full')
        db.execute("UPDATE tasks SET status='queued',error='',updated=? WHERE id=?",(now(),task['id']))
        db.execute("UPDATE messages SET content='Retrying from the last saved step…' WHERE task_id=? AND role='assistant'",(task['id'],))
        touch(db);event(db,'retry','Retry requested; saved steps preserved.',task['id'])
        return {'ok':True}
    if kind=='presence': touch(db); return {'ok':True}
    if kind=='idle_settings':
        if not isinstance(payload.get('enabled'),bool): raise ValueError('Choose on or off')
        db.execute("UPDATE settings SET value=? WHERE key='idle_enabled'",(json.dumps(payload['enabled']),))
        touch(db);event(db,'idle_research','Enabled' if payload['enabled'] else 'Disabled')
        return {'ok':True}
    if kind=='agent_delete':
        aid=str(payload['id'])
        from .agent_registry import resolve_id
        canonical=resolve_id(db,aid)
        for task in db.execute("SELECT plan FROM tasks WHERE status IN ('running','queued')"):
            if any(s.get('agent_id')==aid or (canonical and resolve_id(db,s.get('agent_id'))==canonical) for s in json.loads(task['plan'])): raise ValueError('This agent is working. Delete it after the task finishes.')
        if db.execute('DELETE FROM agents WHERE id=?',(aid,)).rowcount!=1: raise ValueError('Agent not found')
        event(db,'agent_deleted','Deleted saved agent '+aid+'; shared knowledge preserved.')
        touch(db);return {'ok':True}
    if kind=='chat_send':
        if ctl['mode'] in ('stopped','locked'): raise ValueError('Press Resume before sending a message.')
        content=str(payload.get('message','')).strip()
        if not 1<=len(content)<=4000: raise ValueError('Message must contain 1–4000 characters')
        if db.execute("SELECT count(*) FROM tasks WHERE status IN ('running','queued')").fetchone()[0]>=CONFIG['max_pending_tasks']: raise ValueError('Task queue is full')
        cid=str(payload.get('chat_id') or '')
        if cid and not db.execute('SELECT 1 FROM chats WHERE id=?',(cid,)).fetchone(): raise ValueError('Chat not found')
        if not cid:
            cid=uuid.uuid4().hex;db.execute('INSERT INTO chats VALUES(?,?,?)',(cid,content[:70],now()))
        tid=uuid.uuid4().hex
        db.execute('INSERT INTO tasks(id,goal,status,created,updated,epoch,kind,chat_id) VALUES(?,?,?,?,?,?,?,?)',(tid,content,'queued',now(),now(),ctl['epoch'],'chat',cid))
        db.execute('INSERT INTO messages VALUES(?,?,?,?,?,?)',(uuid.uuid4().hex,cid,tid,'user',content,now()))
        touch(db);event(db,'chat','Message queued',tid)
        return {'chat_id':cid,'task_id':tid}

def idle_tick(db,ctl):
    from .learning_mode import enabled
    if enabled(db): return {'scheduled':False}
    clock=time.time()
    if setting(db,'idle_enabled')!='true': return {'scheduled':False}
    if clock-float(setting(db,'last_interaction'))<CONFIG.get('idle_after_seconds',300): return {'scheduled':False}
    if clock-float(setting(db,'last_background'))<CONFIG.get('idle_interval_seconds',3600): return {'scheduled':False}
    if db.execute("SELECT 1 FROM tasks WHERE status IN ('running','queued')").fetchone(): return {'scheduled':False}
    count=db.execute("SELECT count(*) FROM tasks WHERE kind='background' AND created>=?",(now()[:10],)).fetchone()[0]
    if count>=CONFIG.get('idle_daily_limit',4): return {'scheduled':False}
    tid=uuid.uuid4().hex
    db.execute('INSERT INTO tasks(id,goal,status,created,updated,epoch,kind) VALUES(?,?,?,?,?,?,?)',(tid,'Train the local website planner using generated examples only.','queued',now(),now(),ctl['epoch'],'background'))
    db.execute("UPDATE settings SET value=? WHERE key='last_background'",(str(clock),))
    event(db,'idle_research','Queued one bounded research task',tid)
    return {'scheduled':True,'id':tid}

def answer_message(db,task,content):
    if task['chat_id']:
        changed=db.execute("UPDATE messages SET content=? WHERE task_id=? AND role='assistant'",(content,task['id'])).rowcount
        if not changed:db.execute('INSERT INTO messages VALUES(?,?,?,?,?,?)',(uuid.uuid4().hex,task['chat_id'],task['id'],'assistant',content,now()))

def website_path(tid):
    if not re.fullmatch('[a-f0-9]{32}',tid): raise ValueError('Invalid project ID')
    base=ROOT/'projects'
    folder=base/tid
    if base.is_symlink() or folder.is_symlink() or not folder.resolve().is_relative_to(base.absolute()): raise PermissionError('Unsafe project path')
    target=folder/'index.html'
    if target.is_symlink(): raise PermissionError('Unsafe website file')
    return target

def folder_parts(value):
    if not isinstance(value,str) or not 1<=len(value)<=160:raise ValueError('Folder path must be 1–160 characters')
    parts=value.replace('\\','/').split('/')
    reserved={'CON','PRN','AUX','NUL'}|{prefix+str(i) for prefix in ('COM','LPT') for i in range(1,10)}
    if len(parts)>4 or any(not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 _.-]{0,63}',p) or p.endswith((' ','.')) or p.split('.')[0].upper() in reserved for p in parts):
        raise ValueError('Use up to four simple relative folder names; no drives, traversal, or reserved names')
    return parts

def project_folder(tid,value):
    parts=folder_parts(value);base=website_path(tid).parent;target=base.joinpath(*parts)
    for parent in [base.parent,base]+[base.joinpath(*parts[:i]) for i in range(1,len(parts)+1)]:
        if parent.is_symlink() or (hasattr(parent,'is_junction') and parent.is_junction()):raise PermissionError('Folder links are not allowed')
    if not target.resolve().is_relative_to(base.resolve()):raise PermissionError('Folder must stay inside its task project')
    return target

def check_html(content):
    if not isinstance(content,str) or not 100<=len(content)<=60000: raise ValueError('Website size must be 100–60000 characters')
    class Page(HTMLParser):
        def __init__(self): super().__init__();self.tags=set();self.external=[]
        def handle_starttag(self,tag,attrs):
            self.tags.add(tag)
            for key,value in attrs:
                if key in ('src','href') and value and not value.startswith(('#','data:','mailto:','tel:')): self.external.append(value)
    page=Page();page.feed(content)
    if not {'html','head','title','body','h1'}.issubset(page.tags) or '</html>' not in content.lower(): raise ValueError('Website needs complete HTML, title, body, and heading')
    if page.external: raise ValueError('Make the website self-contained: use inline styles/scripts and local section links')
    return {'complete_document':True,'self_contained_links':True,'note':'Structural checks only; not a browser or functional test.'}

def result_receipt(tid, path):
    from pathlib import Path
    target=Path(path)
    if target.is_symlink() or target.resolve().parent!=website_path(tid).parent.resolve():raise PermissionError('Invalid task result path')
    data=target.read_bytes()
    if len(data)>240000:raise ValueError('Result exceeds inspection budget')
    content=data.decode('utf-8')
    excerpt=content if len(content)<=5000 else content[:3500]+'\n[Middle omitted from review excerpt]\n'+content[-1500:]
    return {'path':str(target),'status':'Saved; not executed','sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data),'content_excerpt':excerpt,'excerpt_truncated':len(content)>5000}

def worker(db,kind,payload,task):
    tid=task['id']
    if kind=='check_data':
        from .data_checks import check_request, render
        if task['kind']!='chat' or task['route'] or json.loads(task['strategy']):
            raise PermissionError('Data checking requires a new owner chat request')
        receipt=check_request(task['goal'])
        if receipt is None:
            raise ValueError('This request needs the general task planner')
        answer=render(receipt)
        strategy={'mode':'answer','answer':answer,'reason':'A local data check produced the result.',
                  'steps':[],'success_criteria':'Validate every row and compute the total.',
                  'knowledge_gaps':[],'data_check':receipt}
        db.execute("UPDATE tasks SET strategy=?,route='chat' WHERE id=?",(json.dumps(strategy),tid))
        event(db,'data_check','Valid rows and total checked' if receipt['valid'] else receipt['error'],tid)
        return {'answer':answer,'receipt':receipt}
    if kind=='create_folder':
        if task['kind']!='chat' or task['route']!='adaptive':raise PermissionError('Folders require a planned owner task')
        value=payload.get('path');strategy=json.loads(task['strategy'])
        if not any(s.get('tool')=='mkdir' and s.get('input')==value for s in strategy.get('steps',[])):raise PermissionError('Folder path was not selected in the plan')
        target=project_folder(tid,value);existed=target.is_dir()
        target.mkdir(parents=True,exist_ok=True)
        event(db,'folder_created',str(target)+(' (already existed)' if existed else ''),tid)
        return {'kind':'directory','path':str(target),'created':not existed,'status':'Directory exists; path checked'}
    if kind=='inspect_result':
        if not task['artifact']:raise ValueError('No saved result')
        return result_receipt(tid,task['artifact'])
    if kind=='strategy':
        from .adaptive import validate_strategy
        if task['kind']!='chat' or task['route'] or json.loads(task['strategy']): raise ValueError('A strategy already exists or this is not a chat task')
        strategy=validate_strategy(payload['strategy'],task['goal'])
        route='chat' if strategy['mode']=='answer' else 'adaptive'
        db.execute('UPDATE tasks SET strategy=?,route=? WHERE id=?',(json.dumps(strategy),route,tid))
        event(db,'strategy',strategy.get('reason','')+' | Goal check: '+strategy.get('success_criteria',''),tid)
        return {'ok':True}
    if kind=='write_result':
        if task['kind']!='chat' or task['route']!='adaptive': raise PermissionError('Writing requires an active owner task')
        strategy=json.loads(task['strategy']);extension=payload['extension']
        if not any(s['tool']=='write' and s['format']==extension for s in strategy.get('steps',[])): raise PermissionError('File type was not selected in the task plan')
        content=payload['content']
        if not isinstance(content,str) or not 1<=len(content)<=60000:raise ValueError('File content must be 1–60000 characters')
        if extension=='json':json.loads(content)
        if extension=='py':
            try:ast.parse(content)
            except SyntaxError as error:raise ValueError('Python syntax: '+str(error))
        if extension=='html':
            return worker(db,'write_website',{'html':content},task)
        folder=website_path(tid).parent;target=folder/('result.'+extension)
        if target.is_symlink():raise PermissionError('Unsafe result file')
        folder.mkdir(parents=True,exist_ok=True)
        if target.exists() and target.read_text(encoding='utf-8')!=content:raise ValueError('An existing result cannot be overwritten; create a new task')
        target.write_text(content,encoding='utf-8')
        db.execute('UPDATE tasks SET artifact=? WHERE id=?',(str(target),tid))
        event(db,'file_saved',str(target),tid)
        return {**result_receipt(tid,target),'format':extension}
    if kind=='yield_background':
        if task['kind']!='background': raise ValueError('Only idle research may yield')
        db.execute("UPDATE tasks SET status='queued' WHERE id=?",(tid,));return {'ok':True}
    if kind=='route':
        route=payload['route']
        if route not in ('chat','research','website'): raise ValueError('Unknown route')
        if task['route'] and task['route']!=route: raise ValueError('Route already selected')
        db.execute('UPDATE tasks SET route=? WHERE id=?',(route,tid));return {'ok':True}
    if kind=='knowledge_store':
        did=str(payload['document_id']);source=db.execute('SELECT text FROM documents WHERE id=?',(did,)).fetchone()
        quote_text=' '.join(str(payload['quote']).split())
        if not source or not 25<=len(quote_text)<=500 or quote_text not in ' '.join(source['text'].split()): raise ValueError('Knowledge needs an exact quotation from the warehouse source')
        title=str(payload['title']).strip()[:120];summary=str(payload['summary']).strip()[:2400]
        if len(summary)<30: raise ValueError('Reference summary is incomplete')
        urls=[dict(r) for r in db.execute('SELECT url,retrieved,document_id FROM source_locations WHERE document_id=?',(did,))]
        fingerprint=hashlib.sha256((did+quote_text).encode()).hexdigest()
        previous=db.execute('SELECT id,status FROM memories WHERE fingerprint=?',(fingerprint,)).fetchone()
        if previous: return dict(previous)
        content=title+'\n'+summary+'\n\nSource quotation: '+quote_text+'\nVerification: quotation matched the saved source; the summary is provisional.\nWarehouse document: '+did
        mid=uuid.uuid4().hex
        db.execute('INSERT INTO memories(id,task_id,content,sources,status,created,fingerprint) VALUES(?,?,?,?,?,?,?)',(mid,tid,content,json.dumps(urls),'reference',now(),fingerprint))
        event(db,'knowledge_saved',title+' → warehouse document '+did,tid)
        return {'id':mid,'status':'reference'}
    if kind=='write_website':
        if task['kind']=='background': raise PermissionError('Idle research cannot create projects')
        if task['route'] not in ('website','adaptive'): raise PermissionError('Website tool requires a website task')
        html=payload['html'];checks=check_html(html);target=website_path(tid)
        target.parent.mkdir(parents=True,exist_ok=True)
        if target.exists() and target.read_text(encoding='utf-8')!=html: raise ValueError('This project file already exists; create a new website version instead of overwriting it.')
        # Browser receipts hash the exact UTF-8 draft; do not translate LF on Windows.
        target.write_text(html,encoding='utf-8',newline='')
        db.execute('UPDATE tasks SET artifact=? WHERE id=?',(str(target),tid))
        event(db,'website_saved',str(target),tid)
        return {**result_receipt(tid,target),'checks':checks}
