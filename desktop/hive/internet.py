"""Internet capabilities for HIVE. Only the owner edits local policy."""
import json,os,re,time,threading,math,ipaddress,socket
from pathlib import Path
from urllib.parse import urlsplit
from .common import ROOT,CONFIG
import requests
POLICY=ROOT/'internet.json'
STUDY={
 'agent-use':['https://docs.python.org/3/library/queue.html'],
 'data-checks':['https://docs.python.org/3/library/json.html'],
 'web-basics':['https://developer.mozilla.org/en-US/docs/Web/Accessibility','https://developer.mozilla.org/en-US/docs/Web/CSS/Guides/Media_queries/Using']}
def options():
    try:
        d=json.loads(POLICY.read_text(encoding='utf-8-sig'))
        if not isinstance(d,dict):return {}
        return d
    except FileNotFoundError:return {'research':True}
    except (OSError,ValueError):return {}
def enabled(key):return options().get(key) is True
def domains():
    extra=options().get('research_domains',[])
    return set(CONFIG['fetch_domains'])|{d for d in extra if isinstance(d,str) and re.fullmatch(r'[a-z0-9.-]+',d)}
def check_url(url):
    u=urlsplit(url)
    if u.scheme!='https' or not u.hostname or u.port not in (None,443) or u.username is not None or u.password is not None or u.hostname not in domains() or '\\' in url:
        raise PermissionError('Only approved public HTTPS sources are permitted.')
    return u.hostname
def public_host(host):
    addresses=socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(row[4][0]).is_global for row in addresses):
        raise PermissionError('Non-public network destination blocked.')
    return addresses[0][4][0]
def feeds():
    values=options().get('feeds',{})
    return {k:v for k,v in values.items() if re.fullmatch('[a-z0-9_-]{1,48}',k) and isinstance(v,str)} if isinstance(values,dict) else {}
def allowed(task,kind,payload):
    typ=task['kind']
    if typ not in ('background','self_learning'):
        if not enabled('research'):raise PermissionError('Research is turned off.')
        return
    if not enabled('learning') or kind!='fetch':raise PermissionError('Training source not permitted.')
    if typ=='background':
        from .atlas import TOPICS,address
        title=payload.get('atlas')
        if title not in TOPICS or payload.get('url')!=address(title):raise PermissionError('Only scheduled public topics are allowed.')
    elif payload.get('url') not in STUDY.get(json.loads(task['learning'])['topic'],[]):
        raise PermissionError('Unknown practice source.')
def finite(x):
    if isinstance(x,bool):return None
    try:v=float(x)
    except (TypeError,ValueError,OverflowError):return None
    return v if math.isfinite(v) else None
def normalize(name,data):
    if name!='coindcx_futures':return data
    prices=data.get('prices') if isinstance(data,dict) else None
    if not isinstance(prices,dict):raise ValueError('Unexpected CoinDCX response')
    rows=[]
    for pair,item in prices.items():
        if not isinstance(item,dict) or not re.fullmatch('[A-Za-z0-9_.-]{2,60}',pair):continue
        change=finite(item.get('pc'))
        if change is None:continue
        rows.append(dict(pair=pair,changePct=change,high=finite(item.get('h')),low=finite(item.get('l')),volume=finite(item.get('v'))))
    if not rows:raise ValueError('No valid market data')
    return {'sourceTime':finite(data.get('ts')),'rows':sorted(rows,key=lambda r:-r['changePct'])}
def download(name,url):
    b,_=public_bytes(url,2000000,True)
    result=normalize(name,json.loads(b))
    json.dumps(result,allow_nan=False)
    return result
lock=threading.Lock()
cache={}
def read_feed(name,control):
    if not isinstance(name,str) or not enabled('preview') or name not in feeds():raise ValueError('Public feed unavailable')
    url=feeds()[name]
    before=control()
    if before.get('mode')!='ready':raise ValueError('Resume HIVE to read public feeds')
    if not lock.acquire(False):raise ValueError('Feed busy. Retry later.')
    try:
        t=time.monotonic()
        prev=cache.get(name)
        if prev and prev[0]==url and t-prev[1]<10:
            if prev[2] is None:raise ValueError('Source unavailable. Retry later.')
            result=prev[2]
        else:
            cache[name]=(url,t,None)
            try:result={'name':name,'receivedAt':None,'data':download(name,url)}
            except Exception as e:raise ValueError('Public source unavailable or invalid. Retry later.') from e
            result['receivedAt']=int(time.time()*1000)
            cache[name]=(url,time.monotonic(),result)
        after=control()
        if after.get('mode')!='ready' or before.get('epoch')!=after.get('epoch') or not enabled('preview') or feeds().get(name)!=url:
            raise ValueError('Read cancelled')
        return result
    finally:lock.release()
def instruction(goal):
    if not enabled('preview') or re.search(r'\b(?:offline only|no internet|no live data|no network)\b',goal,re.I):return ''
    names=list(feeds())[:20]
    if not re.search(r'coin\s*dcx|coin\s*cdx|live data|real.time|public api|live market|crypto|api feed',goal,re.I) and not any(n in goal for n in names):return ''
    return ('For requested live data in HIVE Preview use the async function window.hiveFeed(name) with one of these exact registered feed names: '+json.dumps(names)+'. It returns {name,receivedAt,data}, receivedAt in milliseconds. For CoinDCX futures use coindcx_futures. Its data is {sourceTime,rows:[{pair,changePct,high,low,volume}]}. changePct is a percent as reported by the exchange. Do not infer a time period, profitability or a current price. Display unavailable fields as N/A. Use textContent for untrusted strings. Handle errors, missing function outside HIVE, empty data and stale timestamps visibly. Do not fabricate fallback values. Refresh no faster than 15 seconds. Do not use direct fetch or external libraries.')

BRIDGE=b"""<script>
window.hiveFeed=function(name){
 return new Promise(function(resolve,reject){
  if(parent===window){reject(Error('Open this page in HIVE Preview'));return;}
  const channel=new MessageChannel();
  const timer=setTimeout(()=>{channel.port1.close();reject(Error('Feed timed out'));},20000);
  channel.port1.onmessage=e=>{clearTimeout(timer);channel.port1.close();if(e.data.error)reject(Error(e.data.error));else resolve(e.data);};
  parent.postMessage({type:'hive-public-feed',name:name},'*',[channel.port2]);
 });
};
</script>"""
def preview(content):
    if not enabled('preview') or b'hiveFeed' not in content:return content
    match=re.match(br'\s*<!doctype[^>]*>',content,re.I)
    cut=match.end() if match else 0
    return content[:cut]+BRIDGE+content[cut:]
def settings():
    return dict(research=enabled('research'),learning=enabled('learning'),preview=enabled('preview'),names=list(feeds()))
def change(key,value):
    if key not in ('research','learning','preview') or type(value)!=bool:raise ValueError('Invalid internet setting')
    with lock:
        d=options()
        if 'feeds' not in d:raise ValueError('Check internet.json')
        d[key]=value
        write_policy(d)
    return settings()

def register(name,url):
    if not isinstance(name,str) or not re.fullmatch('[a-z][a-z0-9_]{1,39}',name):raise ValueError('Use a short lowercase feed name with underscores.')
    if not isinstance(url,str) or len(url)>1024 or re.search(r'[\s\\#]',url):raise ValueError('Invalid public address')
    u=urlsplit(url)
    host=u.hostname or ''
    if u.scheme!='https' or u.port not in (None,443) or u.username is not None or u.password is not None or not re.fullmatch(r'[a-z0-9.-]+\.[a-z]{2,}',host):
        raise ValueError('Use public HTTPS without credentials.')
    if re.search('key|token|password|secret|signature|authorization',u.query,re.I):raise ValueError('Use a public feed without credentials.')
    with lock:
        d=options()
        if 'feeds' not in d:raise ValueError('Check internet.json')
        if name in d['feeds'] or len(d['feeds'])>=20:raise ValueError('Name already used or feed limit reached.')
        d['feeds'][name]=url
        write_policy(d)
    return settings()

def write_policy(d):
    import tempfile
    with tempfile.NamedTemporaryFile(dir=ROOT,delete=False,mode='w',encoding='utf8') as tmp:json.dump(d,tmp,indent=2)
    os.replace(tmp.name,POLICY)
    cache.clear()

def public_bytes(url,limit,json_only):
    import urllib3
    u=urlsplit(url)
    host=u.hostname
    if u.scheme!='https' or not host or u.username is not None or u.password is not None or u.port not in (None,443) or re.search(r'[\s\\#]',url):
        raise ValueError('Invalid public source')
    ip=public_host(host)
    pool=urllib3.HTTPSConnectionPool(ip,port=443,assert_hostname=host,server_hostname=host,cert_reqs='CERT_REQUIRED',ca_certs=requests.certs.where(),timeout=urllib3.Timeout(connect=4,read=6))
    try:
        path=(u.path or '/')+('?'+u.query if u.query else '')
        if path.startswith('//'):raise ValueError('Invalid source path')
        r=pool.urlopen('GET',path,headers={'Host':host,'User-Agent':'HIVE-Public-Reader/1.0','Accept':'application/json' if json_only else 'text/html, text/plain, application/json','Accept-Encoding':'identity'},redirect=False,retries=False,preload_content=False)
        try:
            if r.status!=200:raise ValueError('Public data returned HTTP '+str(r.status))
            mime=r.headers.get('Content-Type','').lower()
            if json_only and 'json' not in mime:raise ValueError('Expected JSON')
            if r.headers.get('Content-Encoding','identity')!='identity':raise ValueError('Unsupported encoding')
            data=bytearray()
            start=time.monotonic()
            while True:
                chunk=r.read1(16384,decode_content=False)
                if not chunk:break
                data.extend(chunk)
                if time.monotonic()-start>12:raise ValueError('Source deadline exceeded')
                if len(data)>limit:
                    if json_only:raise ValueError('Feed too large')
                    break
            return bytes(data[:limit]),mime
        finally:r.close()
    finally:pool.close()
