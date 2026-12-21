"""Exercise a real public source through the running agent system."""
import json
from pathlib import Path
import time
import requests
root=Path(__file__).resolve().parents[1]
url,key=(root/'data'/'dashboard-url.txt').read_text().split('#')
s=requests.Session(); s.headers['Authorization']='Bearer '+key
def call(path,payload=None):
    r=s.get(url+'api/'+path,timeout=10) if payload is None else s.post(url+'api/'+path,json=payload,timeout=150)
    r.raise_for_status(); return r.json()
source='https://docs.python.org/3/library/queue.html'
call('control',{'mode':'ready'})
tid=call('tasks',{'goal':f'HIVE source validation: Use {source} to explain Queue versus LifoQueue, and one caveat about qsize(). Cite the source and keep the final answer under 150 words.'})['id']
start=time.monotonic(); previous=None
for _ in range(180):
    state=call('state'); task=next(t for t in state['tasks'] if t['id']==tid)
    progress=(task['status'],len(json.loads(task['outputs'])),state['activity'])
    if progress!=previous: print(progress,flush=True); previous=progress
    if task['status'] in ('completed','failed','cancelled'): break
    time.sleep(2)
assert task['status']=='completed',task['error']
sources=json.loads(task['sources'])
assert any(item['url']==source and item['text'] for item in sources)
memory=next(m for m in state['memories'] if m['task_id']==tid)
assert any(item['url']==source for item in json.loads(memory['sources']))
assert memory['status']=='unreviewed'
report={'task_id':tid,'elapsed_seconds':round(time.monotonic()-start,1),'result':task['result'],'source':source,'source_characters':len(next(item['text'] for item in sources if item['url']==source)),'memory_status':memory['status']}
(root/'data'/'research-validation.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print('RESEARCH PIPELINE PASSED',json.dumps(report),flush=True)
