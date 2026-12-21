"""Bounded compressed reference cache for HIVE idle reading."""
import hashlib, multiprocessing as mp, re, sqlite3, zlib
from functools import lru_cache
from urllib.parse import quote
import psutil

TOPICS = """Artificial intelligence|World history|Mathematics|Computer science|Physics|Economics|Geography|Astronomy|Literature|Earth science|Music|Engineering|Philosophy|Ecology|Psychology|Art|Statistics|Linguistics|Education|Architecture|Sociology|Renewable energy|Agriculture|Programming language|Web development|Operating system|Database|Machine learning|Probability theory|Algorithm|Climate|Space exploration|Robotics|Digital electronics|Oceanography|Geometry|Computer graphics|Data structure|Transportation|Materials science|Human geography|Cognitive science|Information theory|Archaeology|Logic|Game theory|Solar System|Computer network""".split('|')
def topic(n):
    return TOPICS[n%len(TOPICS)]
def address(title):
    return 'https://en.wikipedia.org/wiki/'+quote(title.replace(' ','_'),safe='')
def pin(slot,pid=None):
    try:
        import os,json
        cpus=json.loads(os.environ.get('HIVE_AVAILABLE_CPUS','[]')) or psutil.Process().cpu_affinity()
        if len(cpus)>=3:
            chosen=cpus[slot*2 if len(cpus)>=6 else slot]
            psutil.Process(pid).cpu_affinity([chosen])
            return chosen
    except (AttributeError,psutil.Error,OSError,ValueError): pass
    return None

STOP=set('what why how when who where which explain please tell about give does from with that this using have would could should into your make some more need know the for and are you can show example examples help teach work'.split())
def words(s):
    return list(dict.fromkeys(w for w in re.findall(r'\w{2,40}',s.casefold()) if w not in STOP))
@lru_cache(maxsize=32)
def unpack(blob):
    raw=zlib.decompressobj()
    data=raw.decompress(blob,28001)
    if not raw.eof or len(data)>28000: raise ValueError('Invalid block')
    return data.decode()

class Store:
    def __init__(self,path,limit=32*1024**2):
        self.db=d=sqlite3.connect(path,timeout=.5)
        d.execute('pragma page_size=1024')
        d.execute('pragma cache_size=-1024')
        d.execute('pragma max_page_count='+str(limit//d.execute('pragma page_size').fetchone()[0]))
        d.executescript("""
        create table if not exists docs(id integer primary key,digest text unique,body blob,size integer);
        create table if not exists refs(url text primary key,topic text,stamp text,doc integer);
        create index if not exists links on refs(doc);
        create virtual table if not exists terms using fts5(title,keywords,content='',detail=column);
        """)
    def put(self,item):
        title,url,stamp,body=item
        body=' '.join(body[:7000].split())
        if len(body)<100 or not url.startswith('https://'): raise ValueError('Invalid source')
        raw=body.encode()
        key=hashlib.sha256(raw).hexdigest()
        with self.db as d:
            cur=d.execute('insert or ignore into docs(digest,body,size) values(?,?,?)',(key,zlib.compress(raw,6),len(raw)))
            idx=d.execute('select id from docs where digest=?',(key,)).fetchone()[0]
            if cur.rowcount:
                d.execute('insert into terms(rowid,title,keywords) values(?,?,?)',(idx,title,' '.join(words(body)[:96])))
            d.execute('insert or replace into refs values(?,?,?,?)',(url,title,stamp,idx))
        return {'new':bool(cur.rowcount),'id':key}
    def find(self,question):
        keys=words(question[:600])[:8]
        if not keys:return []
        expr=' OR '.join('"'+w+'"' for w in keys)
        hits=[]
        for idx, in self.db.execute('select rowid from terms where terms match ? order by bm25(terms,8,1) limit 8',(expr,)):
            row=self.db.execute('select topic,url,stamp,body from refs join docs on docs.id=refs.doc where doc=? order by stamp desc limit 1',(idx,)).fetchone()
            if not row: continue
            title,url,stamp,blob=row
            text=unpack(blob)
            common=set(keys)&set(words(title+' '+text))
            if len(common)<min(2,len(keys)) and not set(words(title)).issubset(keys):continue
            start=max(0,min((text.lower().find(k) for k in common if k in text.lower()),default=0)-80)
            hits.append(dict(topic=title,url=url,retrieved=stamp,excerpt=text[start:start+550]))
            if len(hits)==2: break
        return hits
    def stats(self,_=None):
        return self.db.execute('select count(*),sum(size),sum(length(body)) from docs').fetchone()

def worker(pipe,path):
    cpu=pin(2)
    cache=Store(path)
    while True:
        try: op,arg=pipe.recv()
        except EOFError:break
        try:
            result={'put':cache.put,'find':cache.find,'stats':cache.stats,'cpu':lambda _:cpu}[op](arg)
            pipe.send((True,result))
        except Exception as e:pipe.send((False,str(e)[:96]))

class Client:
    # Guardian serializes these requests under its existing lock.
    def __init__(self,path):
        self.path=path
        self.proc=None
    def close(self):
        if self.proc:
            self.pipe.close()
            self.proc.join(.25)
            if self.proc.is_alive():self.proc.terminate();self.proc.join(1)
            self.proc=None
    def call(self,op,arg=None):
        if not self.proc or not self.proc.is_alive():
            self.close()
            ctx=mp.get_context('spawn')
            self.pipe,other=ctx.Pipe()
            self.proc=ctx.Process(target=worker,args=(other,self.path),daemon=True)
            self.proc.start()
            other.close()
        try:
            self.pipe.send((op,arg))
            if not self.pipe.poll(2):raise TimeoutError('Storage worker timed out')
            ok,data=self.pipe.recv()
        except (EOFError,OSError):
            self.close()
            raise ValueError('Storage worker unavailable')
        if not ok:raise ValueError(data)
        return data


