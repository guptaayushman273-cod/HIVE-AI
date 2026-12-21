"""Checks the running local dashboard without loading a model."""
import json
from pathlib import Path
import requests

root=Path(__file__).resolve().parents[1]
url,key=(root/'data'/'dashboard-url.txt').read_text().split('#')
session=requests.Session(); session.headers['Authorization']='Bearer '+key
results=[]
def check(name,response,expected):
    assert response.status_code==expected,(name,response.status_code,response.text)
    results.append({'check':name,'status':'passed'})
    return response.json()

check('Unauthenticated state is denied',requests.get(url+'api/state'),403)
check('Cross-origin mutation is denied',session.post(url+'api/control',json={'mode':'ready'},headers={'Origin':'https://untrusted.example'}),403)
check('Invalid host is denied',session.get(url+'api/state',headers={'Host':'untrusted.example'}),403)
check('Empty task is rejected',session.post(url+'api/tasks',json={'goal':''}),400)
check('Oversized task is rejected',session.post(url+'api/tasks',json={'goal':'x'*4001}),400)
check('Invalid control mode is rejected',session.post(url+'api/control',json={'mode':'invalid'}),400)
check('Pause is accepted',session.post(url+'api/control',json={'mode':'paused'}),200)
task=check('Task queues while paused',session.post(url+'api/tasks',json={'goal':'HIVE API validation: this queued task should be cancelled without inference.'}),200)
state=session.get(url+'api/state').json()
assert next(t for t in state['tasks'] if t['id']==task['id'])['status']=='queued'
check('Stop is accepted',session.post(url+'api/control',json={'mode':'stopped'}),200)
state=session.get(url+'api/state').json()
assert next(t for t in state['tasks'] if t['id']==task['id'])['status']=='cancelled'
check('New task is blocked after STOP',session.post(url+'api/tasks',json={'goal':'Must not queue'}),400)
check('Lockdown is accepted',session.post(url+'api/control',json={'mode':'locked'}),200)
check('New task is blocked in lockdown',session.post(url+'api/tasks',json={'goal':'Must not queue'}),400)
check('Owner can leave the application paused',session.post(url+'api/control',json={'mode':'paused'}),200)
(root/'data'/'api-validation.json').write_text(json.dumps(results,indent=2))
print(json.dumps(results,indent=2))
