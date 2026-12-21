import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from contextlib import contextmanager
from urllib.parse import urlsplit, parse_qs
import psutil
import requests
from .common import CONFIG, ROOT, DATA, initialize, rows, connect
from .engine import Engine, Interrupted
from .session import dashboard_key

NO_WINDOW = getattr(subprocess,'CREATE_NO_WINDOW',0)

class Runtime:
    def __init__(self):
        self.admin_key=secrets.token_urlsafe(32); self.worker_key=secrets.token_urlsafe(32)
        self.model_key=secrets.token_urlsafe(32); self.ui_key=dashboard_key(DATA,CONFIG['dashboard_port'])
        self.previews={}; self.preview_lock=threading.RLock()
        self.guardian=None; self.model=None; self.model_lock=threading.RLock()
        self.control_lock=threading.RLock(); self.transition=0; self.loading=False; self.stopping=False
        self.engine=Engine(self.model_key,self.worker_key)
        self.metrics={}; self.closed=threading.Event(); self.model_state='Not loaded'
        self.active_model_calls=0; self.last_model_use=time.monotonic()
        self.model_sleeping=False
        self.engine.model_session=self.model_session
    def owner(self,kind,payload):
        r=requests.post(f"http://127.0.0.1:{CONFIG['guardian_port']}/{kind}",json=payload,headers={'Authorization':'Bearer '+self.admin_key},timeout=40)
        if r.status_code>=400: raise ValueError(r.json().get('error',r.text))
        return r.json()
    def start_guardian(self):
        env=os.environ.copy(); env.update(HIVE_ADMIN_KEY=self.admin_key,HIVE_WORKER_KEY=self.worker_key)
        log=(DATA/'guardian.log').open('a',encoding='utf-8')
        self.guardian=subprocess.Popen([sys.executable,'-m','hive.guardian'],cwd=ROOT,env=env,stdout=log,stderr=log,creationflags=NO_WINDOW)
        log.close()
        for _ in range(100):
            if self.guardian.poll() is not None: raise RuntimeError('Guardian could not start; see data/guardian.log')
            try:
                if self.engine.control()['ok']: return
            except requests.RequestException: pass
            time.sleep(.1)
        raise RuntimeError('Guardian startup timed out')
    def change_mode(self,mode):
        if mode not in ('ready','paused','stopped','locked'): raise ValueError('Invalid mode')
        with self.control_lock:
            if mode=='ready' and (self.loading or self.stopping):
                raise ValueError('A model transition is in progress; try Resume again in a moment.')
            self.transition+=1; ticket=self.transition
            if mode=='ready': self.loading=True
            else:
                result=self.owner('control',{'mode':mode})
                if mode in ('stopped','locked'): self.stopping=True
        if mode=='ready':
            try:
                self.start_model(ticket)
                with self.control_lock:
                    if ticket!=self.transition: raise ValueError('Resume cancelled by a newer control command')
                    return self.owner('control',{'mode':'ready'})
            finally:
                with self.control_lock: self.loading=False
        if mode in ('stopped','locked'):
            try: self.stop_model()
            finally:
                with self.control_lock: self.stopping=False
        return result
    def start_model(self,ticket=None):
        with self.model_lock:
            if self.model and self.model.poll() is None: return
            executables=list((ROOT/'runtime'/'llama').rglob('llama-server.exe'))
            model_path=ROOT/'models'/CONFIG['model_file']
            if not executables or not model_path.exists():
                self.model_state='Model installation incomplete'
                raise RuntimeError('Run scripts/install_model.py first')
            self.model_state='Loading model onto GPU'
            log=(DATA/'model.log').open('a',encoding='utf-8')
            threads=1
            args=[str(executables[0]),'-m',str(model_path),'--host','127.0.0.1','--port',str(CONFIG['model_port']),'-c',str(CONFIG['context_size']),'-ngl',str(CONFIG['gpu_layers']),'-t',str(threads),'-np','1','-fa','on','-ctk','q8_0','-ctv','q8_0','--api-key',self.model_key,'--jinja']
            self.model=subprocess.Popen(args,cwd=executables[0].parent,stdout=log,stderr=log,creationflags=NO_WINDOW)
            from .atlas import pin
            pin(0,self.model.pid)
            log.close()
            for _ in range(180):
                if ticket is not None and ticket!=self.transition:
                    self.stop_model(); raise ValueError('Model loading cancelled by owner control')
                if self.model.poll() is not None:
                    self.model_state='Model failed to load; see data/model.log'
                    raise RuntimeError(self.model_state)
                try:
                    r=requests.get(f"http://127.0.0.1:{CONFIG['model_port']}/health",headers={'Authorization':'Bearer '+self.model_key},timeout=1)
                    if r.status_code==200:
                        self.model_state='Loaded'; self.model_sleeping=False
                        self.last_model_use=time.monotonic(); return
                except requests.RequestException: pass
                time.sleep(.5)
            self.stop_model(); raise RuntimeError('Model startup timed out')
    def stop_model(self):
        with self.model_lock:
            if self.model and self.model.poll() is None:
                self.model.terminate()
                try: self.model.wait(8)
                except subprocess.TimeoutExpired: self.model.kill(); self.model.wait()
            self.model_state='Unloaded'
            self.model_sleeping=False
    @contextmanager
    def model_session(self,epoch):
        """Wake on demand without granting permissions or reviving old leases."""
        while True:
            self.engine.guard(epoch)
            with self.model_lock:
                if self.closed.is_set(): raise Interrupted('Shutting down')
                with self.control_lock:
                    ctl=self.engine.control(); ticket=self.transition
                    if ctl['epoch']!=epoch or ctl['mode'] in ('stopped','locked'):
                        raise Interrupted('Task lease invalidated')
                    if ctl['mode']!='ready': continue
                try:
                    self.start_model(ticket)
                except ValueError:
                    if ticket!=self.transition: continue
                    raise
                # Owner controls can change while the model is starting.
                with self.control_lock:
                    ctl=self.engine.control()
                    if ticket!=self.transition or ctl['mode']!='ready' or ctl['epoch']!=epoch:
                        continue
                    self.active_model_calls+=1
                    break
        try:
            yield
        finally:
            with self.model_lock:
                self.active_model_calls-=1
                self.last_model_use=time.monotonic()
    def release_idle_model(self):
        """Release only an idle model; active requests finish before Pause unloads."""
        # The monitor must stay responsive while startup owns the model lock.
        if not self.model_lock.acquire(blocking=False): return
        try:
            if self.active_model_calls or self.loading or self.stopping or self.closed.is_set(): return
            if not self.model or self.model.poll() is not None: return
            ctl=self.engine.control()
            if ctl['mode']=='paused':
                self.stop_model(); self.model_state='Unloaded while paused'
                return
            timeout=max(0,CONFIG.get('model_idle_unload_seconds',300))
            if (ctl['mode']!='ready' or not timeout or self.engine.busy or
                    ctl.get('learning_enabled') or time.monotonic()-self.last_model_use<timeout): return
            if rows("SELECT id FROM tasks WHERE status IN ('queued','running') LIMIT 1"): return
            self.stop_model(); self.model_sleeping=True
            self.model_state='Sleeping - loads when needed'
        finally:
            self.model_lock.release()
    def monitor(self):
        while not self.closed.is_set():
            ram=psutil.virtual_memory()
            metrics={'cpu_percent':psutil.cpu_percent(),'ram_used_gb':round(ram.used/1024**3,1),'ram_total_gb':round(ram.total/1024**3,1),'ram_available_mb':round(ram.available/1024**2),'gpu':None}
            try:
                r=subprocess.run(['nvidia-smi','--query-gpu=name,memory.used,memory.total,utilization.gpu,temperature.gpu','--format=csv,noheader,nounits'],capture_output=True,text=True,timeout=5,creationflags=NO_WINDOW)
                if r.returncode==0:
                    name,used,total,util,temp=[s.strip() for s in r.stdout.strip().splitlines()[0].split(',')]
                    metrics['gpu']={'name':name,'memory_used_mb':int(used),'memory_total_mb':int(total),'utilization':int(util),'temperature':int(temp)}
            except Exception: pass
            self.metrics=metrics
            if self.model and self.model.poll() is not None and self.model_state=='Loaded':
                self.model_state='Model exited; press Resume'
                try: self.owner('control',{'mode':'paused'})
                except Exception: pass
            if self.guardian and self.guardian.poll() is not None:
                self.engine.shutdown.set(); self.stop_model(); self.engine.note='Guardian exited; execution disabled. Restart HIVE.'
            try: self.release_idle_model()
            except Exception:
                # A failed status request must not terminate safety monitoring.
                pass
            self.closed.wait(3)
    def close(self):
        self.closed.set(); self.engine.shutdown.set()
        with self.control_lock: self.transition+=1
        try: self.owner('control',{'mode':'paused'})
        except Exception: pass
        self.stop_model()
        if self.guardian and self.guardian.poll() is None:
            self.guardian.terminate(); self.guardian.wait(timeout=10)

RUNTIME=None

def saved_result(tid):
    """Resolve only a task's recorded result inside its own projects directory."""
    from .features import website_path
    folder=website_path(tid).parent
    records=rows("SELECT artifact FROM tasks WHERE id=? AND artifact<>''",(tid,))
    if not records:raise ValueError('No saved file exists for this task')
    target=Path(records[0]['artifact'])
    if target.is_symlink() or target.resolve().parent!=folder.resolve() or not target.is_file():
        raise ValueError('Saved result file is missing or invalid')
    return target

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def reply(self,status,data,ctype='application/json',headers=None):
        content=json.dumps(data).encode() if ctype=='application/json' else data
        self.send_response(status)
        self.send_header('Content-Type',ctype); self.send_header('Content-Length',str(len(content)))
        self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff')
        extra={'Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-src 'self'; frame-ancestors 'none'; base-uri 'none'"}
        extra.update(headers or {})
        for key,value in extra.items(): self.send_header(key,value)
        self.end_headers()
        try: self.wfile.write(content)
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError): pass
    def valid_host(self):
        return self.headers.get('Host') in (f"127.0.0.1:{CONFIG['dashboard_port']}",f"localhost:{CONFIG['dashboard_port']}")
    def auth(self):
        if not self.valid_host(): return False
        origin=self.headers.get('Origin')
        if origin and origin not in (f"http://127.0.0.1:{CONFIG['dashboard_port']}",f"http://localhost:{CONFIG['dashboard_port']}"): return False
        key=self.headers.get('Authorization','').removeprefix('Bearer ')
        return hmac.compare_digest(key,RUNTIME.ui_key)
    def do_GET(self):
        if not self.valid_host(): self.reply(403,{'error':'Invalid host'}); return
        path=urlsplit(self.path).path
        if path=='/health': self.reply(200,{'service':'HIVE','version':'0.1.0'}); return
        static={'/':('index.html','text/html; charset=utf-8'),'/app.js':('app.js','text/javascript; charset=utf-8'),'/style.css':('style.css','text/css; charset=utf-8')}
        if path in static:
            file,ctype=static[path]; self.reply(200,(ROOT/'web'/file).read_bytes(),ctype); return
        if path.startswith('/preview/'):
            from .features import website_path
            tid=path.rsplit('/',1)[-1];ticket=parse_qs(urlsplit(self.path).query).get('ticket',[''])[0]
            with RUNTIME.preview_lock:
                grant=RUNTIME.previews.get(ticket)
            if not grant or grant[0]!=tid or grant[1]<time.time(): self.reply(403,{'error':'Preview expired. Open it again from chat.'}); return
            try: content=website_path(tid).read_bytes()
            except (ValueError,PermissionError,FileNotFoundError): self.reply(404,{'error':'Website not found'}); return
            from .internet import preview
            self.reply(200,preview(content),'text/html; charset=utf-8',{'Content-Security-Policy':"sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; frame-ancestors 'self'; base-uri 'none'; form-action 'none'",'Referrer-Policy':'no-referrer'})
            return
        if not self.auth(): self.reply(403,{'error':'Open HIVE using Start HIVE.cmd to authenticate.'}); return
        try:
            if path=='/api/internet':
                from .internet import settings
                self.reply(200,settings());return
            if path=='/api/state':
                from .learning_mode import snapshot
                with connect() as db: learning_state=snapshot(db)
                self.reply(200,{'control':RUNTIME.engine.control(),'model':RUNTIME.model_state,'activity':RUNTIME.engine.note,'current_task':RUNTIME.engine.current,'metrics':RUNTIME.metrics,'tasks':rows('SELECT * FROM tasks ORDER BY created DESC LIMIT 60'),'agents':rows('SELECT * FROM agents ORDER BY created DESC'),'memories':rows('SELECT * FROM memories ORDER BY created DESC LIMIT 100'),'events':rows('SELECT * FROM events ORDER BY id DESC LIMIT 60'),'skills':rows("SELECT * FROM skills ORDER BY name,version DESC"),'chats':rows('SELECT * FROM chats ORDER BY created DESC LIMIT 100'),'settings':{r['key']:r['value'] for r in rows("SELECT * FROM settings WHERE key='idle_enabled'")},'warehouse':rows('SELECT count(*) AS documents,coalesce(sum(length(CAST(text AS BLOB))),0) AS bytes FROM documents')[0],'learning_mode':learning_state})
            elif path.startswith('/api/chat/'):
                cid=path.rsplit('/',1)[-1]
                self.reply(200,{'messages':list(reversed(rows('SELECT * FROM messages WHERE chat_id=? ORDER BY created DESC LIMIT 200',(cid,))))})
            elif path.startswith('/api/project/') or path.startswith('/api/download/'):
                tid=path.rsplit('/',1)[-1];target=saved_result(tid)
                if path.startswith('/api/download/'):
                    self.reply(200,target.read_bytes(),'application/octet-stream',{'Content-Disposition':'attachment; filename="HIVE-'+tid[:8]+target.suffix+'"'})
                else:
                    ticket=secrets.token_urlsafe(32)
                    with RUNTIME.preview_lock:
                        RUNTIME.previews={k:v for k,v in RUNTIME.previews.items() if v[1]>time.time()}
                        RUNTIME.previews[ticket]=(tid,time.time()+3600)
                    self.reply(200,{'preview':('/preview/'+tid+'?ticket='+ticket) if target.suffix=='.html' else None,'path':str(target)})
            else: self.reply(404,{'error':'Not found'})
        except Exception as e: self.reply(503,{'error':str(e)})
    def do_POST(self):
        if not self.auth(): self.reply(403,{'error':'Unauthorized'}); return
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 0<length<=16000: raise ValueError('Invalid request size')
            payload=json.loads(self.rfile.read(length))
            path=urlsplit(self.path).path
            if path=='/api/public-feed':
                from .internet import read_feed
                result=read_feed(payload.get('name'),RUNTIME.engine.control)
            elif path=='/api/register-feed':
                from .internet import register
                result=register(payload.get('name'),payload.get('url'))
            elif path=='/api/internet':
                from .internet import change
                result=change(payload.get('key'),payload.get('value'))
            elif path=='/api/tasks': result=RUNTIME.owner('submit',payload)
            elif path=='/api/chat': result=RUNTIME.owner('chat_send',payload)
            elif path=='/api/retry': result=RUNTIME.owner('retry_task',payload)
            elif path=='/api/presence': result=RUNTIME.owner('presence',{})
            elif path=='/api/idle': result=RUNTIME.owner('idle_settings',payload)
            elif path=='/api/learning-mode':
                if payload.get('enabled') and RUNTIME.model_state!='Loaded':raise ValueError('Press Resume to load the local model before starting Learning Mode.')
                result=RUNTIME.owner('learning_mode',payload)
            elif path=='/api/agents/delete': result=RUNTIME.owner('agent_delete',payload)
            elif path=='/api/open-folder':
                target=saved_result(str(payload['id']))
                if os.name!='nt':raise ValueError('Show saved file is available in the Windows app')
                subprocess.Popen(['explorer.exe','/select,',str(target)])
                result={'ok':True,'path':str(target)}
            elif path=='/api/control':
                result=RUNTIME.change_mode(payload['mode'])
            elif path=='/api/shutdown':
                result=RUNTIME.change_mode('stopped')
                threading.Thread(target=self.server.shutdown,daemon=True).start()
            elif path=='/api/memory': result=RUNTIME.owner('memory_review',payload)
            elif path=='/api/rate': result=RUNTIME.owner('rate',payload)
            elif path=='/api/skills': result=RUNTIME.owner('skill',payload)
            elif path=='/api/export':
                # Export only owner-rated successful results with an approved memory.
                accepted=rows("SELECT t.id,t.goal,t.result FROM tasks t WHERE t.rating=1 AND t.status='completed' AND EXISTS(SELECT 1 FROM memories m WHERE m.task_id=t.id AND m.status='approved')")
                folder=ROOT/'training'; folder.mkdir(exist_ok=True)
                with (folder/'reviewed-examples.jsonl').open('w',encoding='utf-8') as f:
                    for t in accepted:
                        f.write(json.dumps({'id':t['id'],'messages':[{'role':'user','content':t['goal']},{'role':'assistant','content':t['result']}]},ensure_ascii=False)+'\n')
                result={'count':len(accepted),'path':str(folder/'reviewed-examples.jsonl')}
            else: self.reply(404,{'error':'Not found'}); return
            self.reply(200,result)
        except (ValueError,KeyError,TypeError) as e: self.reply(400,{'error':str(e)})
        except Exception as e:
            traceback.print_exc(); self.reply(500,{'error':str(e)})

def main():
    global RUNTIME
    initialize(); RUNTIME=Runtime()
    server=ThreadingHTTPServer(('127.0.0.1',CONFIG['dashboard_port']),Handler)
    try:
        RUNTIME.start_guardian()
        threading.Thread(target=RUNTIME.engine.run,daemon=True).start()
        threading.Thread(target=RUNTIME.monitor,daemon=True).start()
        url=f"http://127.0.0.1:{CONFIG['dashboard_port']}/#"+RUNTIME.ui_key
        (DATA/'dashboard-url.txt').write_text(url)
        print('HIVE dashboard: http://127.0.0.1:'+str(CONFIG['dashboard_port']),flush=True)
        if '--no-browser' not in sys.argv: webbrowser.open(url)
        server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close(); RUNTIME.close()

if __name__=='__main__': main()
