"""Check an idle local service retains its dashboard authentication after restart."""
import json
from pathlib import Path
import subprocess
import sys
import time
import requests

root=Path(__file__).resolve().parents[1]
url,key=(root/'data'/'dashboard-url.txt').read_text().split('#')
headers={'Authorization':'Bearer '+key}
before=requests.get(url+'api/state',headers=headers,timeout=5)
before.raise_for_status(); state=before.json()
if any(task['status'] in ('running','queued') for task in state['tasks']):
    raise RuntimeError('Restart check deferred because tasks are active.')
subprocess.run([sys.executable,str(root/'scripts'/'restart_dev.py')],cwd=root,check=True)
for _ in range(100):
    try:
        response=requests.get(url+'api/state',headers=headers,timeout=2)
        if response.status_code==200: break
    except requests.RequestException: pass
    time.sleep(.1)
else: raise RuntimeError('Previous dashboard session did not reconnect after restart')
assert (root/'data'/'dashboard-key.txt').read_text()==key
assert requests.get(url+'api/state',timeout=5).status_code==403
after=response.json()
assert len(after['tasks'])==len(state['tasks'])
if state['control']['mode']=='ready':
    response=requests.post(url+'api/control',headers=headers,json={'mode':'ready'},timeout=120)
    response.raise_for_status()
print(json.dumps({'previous_session_still_valid':True,'unauthenticated_access_denied':True,'saved_tasks_retained':len(after['tasks'])}))
