"""Install pinned upstream artifacts and verify their published SHA256 digests."""
import hashlib
import json
import os
from pathlib import Path
import zipfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests
from huggingface_hub import HfApi, hf_hub_download

ROOT = Path(__file__).resolve().parents[1]
SESSION = requests.Session()

def get(url):
    r = SESSION.get(url, timeout=60)
    r.raise_for_status()
    return r

def download(asset):
    path = ROOT / 'runtime' / asset['name']
    digest = asset.get('digest', '').removeprefix('sha256:')
    if not digest:
        raise RuntimeError('Missing upstream checksum: ' + asset['name'])
    if not path.exists() or hashlib.file_digest(path.open('rb'), 'sha256').hexdigest() != digest:
        print('Downloading ' + asset['name'], flush=True)
        with SESSION.get(asset['browser_download_url'], stream=True, timeout=120) as r:
            r.raise_for_status()
            with path.open('wb') as f:
                for chunk in r.iter_content(1024 * 1024):
                    f.write(chunk)
    if hashlib.file_digest(path.open('rb'), 'sha256').hexdigest() != digest:
        raise RuntimeError('Checksum mismatch: ' + asset['name'])
    target = ROOT / 'runtime' / 'llama'
    target.mkdir(exist_ok=True)
    with zipfile.ZipFile(path) as z:
        for entry in z.infolist():
            if not (target / entry.filename).resolve().is_relative_to(target.resolve()):
                raise RuntimeError('Unsafe archive path')
        z.extractall(target)
    return {'file': asset['name'], 'sha256': digest, 'url': asset['browser_download_url']}

def main():
    for folder in ('runtime', 'models', 'licenses'):
        (ROOT / folder).mkdir(exist_ok=True)
    manifest_path=ROOT/'runtime'/'manifest.json'
    if manifest_path.exists():
        pinned=json.loads(manifest_path.read_text())['runtime_release']
        release=get('https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/'+pinned).json()
    else:
        release = get('https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/b11960').json()
    pointer = next((a for a in release['assets'] if a['name'] == 'nightly-tag.txt'), None)
    if pointer:
        tag = get(pointer['browser_download_url']).text.strip()
        release = get('https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/' + tag).json()
    assets = release['assets']
    print('Release:', release['tag_name'], '\nAssets:', [a['name'] for a in assets], flush=True)
    candidates = [a for a in assets if 'win-cuda-12.4-x64.zip' in a['name'] and 'cudart' not in a['name']]
    if not candidates:
        raise RuntimeError('No Windows CUDA package found')
    chosen = sorted(candidates, key=lambda a: ('12.4' not in a['name'], a['name']))[0]
    records = [download(chosen)]
    cuda_version = '12.4' if '12.4' in chosen['name'] else '13.0'
    runtimes = [a for a in assets if 'cudart' in a['name'] and 'win' in a['name'] and cuda_version in a['name']]
    for asset in runtimes:
        records.append(download(asset))
    license_url = f"https://raw.githubusercontent.com/ggml-org/llama.cpp/{release['tag_name']}/LICENSE"
    (ROOT / 'licenses' / 'llama.cpp-LICENSE').write_text(get(license_url).text, encoding='utf-8')
    repo = 'Qwen/Qwen3-4B-GGUF'
    revision = 'bc640142c66e1fdd12af0bd68f40445458f3869b'
    name = 'Qwen3-4B-Q4_K_M.gguf'
    info = HfApi().model_info(repo, revision=revision, files_metadata=True)
    entry = next(s for s in info.siblings if s.rfilename == name)
    print('Downloading model:', name, flush=True)
    path=ROOT/'models'/name
    if not path.exists():
        partial=path.with_suffix('.gguf.part')
        url=f'https://huggingface.co/{repo}/resolve/{revision}/{name}'
        statefile=partial.with_suffix('.ranges.json')
        total=entry.lfs.size; chunk_size=8*1024*1024
        if statefile.exists():
            state=json.loads(statefile.read_text())
        else:
            offset=partial.stat().st_size if partial.exists() else 0
            state={'prefix':offset,'done':[],'total':total,'chunk_size':chunk_size}
            statefile.write_text(json.dumps(state))
            with partial.open('ab') as f: f.truncate(total)
        if state['total']!=total: raise RuntimeError('Unexpected model size change')
        pending=[(s,min(s+chunk_size,total)-1) for s in range(state['prefix'],total,chunk_size) if s not in state['done']]
        def fetch_range(bounds):
            start,end=bounds
            for attempt in range(6):
                try:
                    with requests.get(url+f'?download=true&hive_range={start}',headers={'Range':f'bytes={start}-{end}'},timeout=(20,40)) as response:
                        response.raise_for_status()
                        if response.status_code!=206 or not response.headers.get('Content-Range','').startswith(f'bytes {start}-{end}/'):
                            raise RuntimeError('Server did not honor the requested byte range')
                        content=response.content
                    if len(content)!=end-start+1: raise RuntimeError('Incomplete download range')
                    with partial.open('r+b') as f: f.seek(start); f.write(content)
                    return start,len(content)
                except Exception:
                    if attempt==5: raise
                    time.sleep(min(2**attempt,10))
        written=state['prefix']+sum(min(chunk_size,total-s) for s in state['done']); reported=written
        started=time.monotonic(); initial=written
        print(f'Resuming at {written/1024**2:.0f} of {total/1024**2:.0f} MB in short verified ranges',flush=True)
        with ThreadPoolExecutor(max_workers=3) as pool:
            for future in as_completed([pool.submit(fetch_range,b) for b in pending]):
                start,length=future.result(); written+=length; state['done'].append(start)
                tmp=statefile.with_suffix('.tmp'); tmp.write_text(json.dumps(state)); tmp.replace(statefile)
                if written-reported>=64*1024*1024 or written==total:
                    print(f'Model: {written/1024**2:.0f}/{total/1024**2:.0f} MB; {(written-initial)/1024**2/max(1,time.monotonic()-started):.1f} MB/s',flush=True); reported=written
        partial.replace(path)
    digest = hashlib.file_digest(path.open('rb'), 'sha256').hexdigest()
    expected = entry.lfs.sha256
    if digest != expected:
        raise RuntimeError('Model checksum mismatch')
    for file in ('LICENSE', 'README.md'):
        (ROOT/'models'/file).write_text(get(f'https://huggingface.co/{repo}/resolve/{revision}/{file}').text,encoding='utf-8')
    manifest = {'runtime_release': release['tag_name'], 'runtime_assets': records, 'model_repo': repo, 'model_revision': revision, 'model_file': name, 'model_sha256': digest}
    (ROOT / 'runtime' / 'manifest.json').write_text(json.dumps(manifest, indent=2))
    print('VERIFIED: runtime and model installed.', flush=True)

if __name__ == '__main__':
    main()
