"""Restart only HIVE application processes launched from this exact project."""
from pathlib import Path
import subprocess
import psutil
import sys

root=Path(__file__).resolve().parents[1]
targets=[]
for process in psutil.process_iter(['pid','cmdline','cwd']):
    info=process.info; args=info.get('cmdline') or []
    if args and Path(args[0]).resolve()==(root/'runtime'/'llama'/'llama-server.exe').resolve():
        targets.append(process)
    elif '-m' in args and args[args.index('-m')+1:args.index('-m')+2] in (['hive.app'],['hive.guardian']):
        if Path(info.get('cwd') or '').resolve()==root:
            targets.append(process)
for process in targets:
    try: process.terminate()
    except psutil.NoSuchProcess: pass
psutil.wait_procs(targets,timeout=5)
with (root/'data'/'app.log').open('a') as out, (root/'data'/'app-error.log').open('a') as err:
    process=subprocess.Popen([sys.executable,'-m','hive.app','--no-browser'],cwd=root,stdout=out,stderr=err,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
print('HIVE application restarted:',process.pid)
