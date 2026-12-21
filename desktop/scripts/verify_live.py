"""Live model integration check against an already running HIVE instance.

Creates labelled harmless validation tasks. Does not approve memories or mark
model output as trusted. Pass --stop-check to verify live cancellation and unload.
"""
import argparse
import json
from pathlib import Path
import time
import requests

root=Path(__file__).resolve().parents[1]
url,key=(root/'data'/'dashboard-url.txt').read_text().split('#')
session=requests.Session(); session.headers['Authorization']='Bearer '+key

def call(path,data=None):
    r=session.get(url+'api/'+path,timeout=10) if data is None else session.post(url+'api/'+path,json=data,timeout=150)
    r.raise_for_status(); return r.json()

def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--stop-check',action='store_true'); args=parser.parse_args()
    started=time.monotonic(); call('control',{'mode':'ready'})
    print('Model loaded',flush=True)
    tid=call('tasks',{'goal':'HIVE validation task: A workshop has 12 boxes containing 8 bolts each. It uses 19 bolts. How many bolts remain? Give the calculation and a brief review. Keep the final answer under 100 words.'})['id']
    print('Submitted live task',tid,flush=True)
    previous=None
    for _ in range(240):
        state=call('state'); task=next(t for t in state['tasks'] if t['id']==tid)
        progress=(task['status'],len(json.loads(task['outputs'])),state['activity'])
        if progress!=previous: print('Progress:',progress,flush=True); previous=progress
        if task['status'] in ('completed','failed','cancelled'): break
        time.sleep(2)
    if task['status']!='completed': raise RuntimeError('Live task did not complete: '+task['status']+' '+task['error'])
    if '77' not in task['result']: raise AssertionError('Expected arithmetic answer 77 missing')
    plan=json.loads(task['plan']); outputs=json.loads(task['outputs'])
    assert len(plan)==len(outputs)>=2
    assert plan[-1]['role']=='review'
    memory=next(m for m in state['memories'] if m['task_id']==tid)
    assert memory['status']=='unreviewed'
    report={'task_id':tid,'elapsed_seconds':round(time.monotonic()-started,1),'steps':len(plan),'result':task['result'],'memory_status':memory['status'],'gpu':state['metrics'].get('gpu'),'stop_checked':False}
    print('LIVE TASK PASSED',json.dumps(report,ensure_ascii=False),flush=True)
    if args.stop_check:
        second=call('tasks',{'goal':'HIVE cancellation validation: draft a short outline explaining how task queues work.'})['id']
        for _ in range(30):
            s=call('state'); t=next(t for t in s['tasks'] if t['id']==second)
            if t['status']=='running': break
            time.sleep(.2)
        stop_started=time.monotonic(); stopped=call('control',{'mode':'stopped'}); elapsed=time.monotonic()-stop_started
        s=call('state'); t=next(t for t in s['tasks'] if t['id']==second)
        assert stopped['mode']=='stopped' and t['status']=='cancelled' and s['model']=='Unloaded'
        count=len(json.loads(t['outputs'])); time.sleep(2)
        s=call('state'); t=next(t for t in s['tasks'] if t['id']==second)
        assert len(json.loads(t['outputs']))==count and t['status']=='cancelled'
        report.update(stop_checked=True,stop_seconds=round(elapsed,3),cancelled_task=second)
        print('LIVE STOP PASSED',round(elapsed,3),'seconds',flush=True)
    (root/'data'/'live-validation.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')

if __name__=='__main__': main()
