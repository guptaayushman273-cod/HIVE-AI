"""Bounded public-source reads; policy checks and persistence live in Guardian."""
from html.parser import HTMLParser
import json
import re
import time
from urllib.parse import quote, urlsplit
import requests

READ_BUDGET_SECONDS=20

def _read(response,limit,started,*,truncate=False):
    data=bytearray()
    # One-byte chunks return control even when a server trickles bytes without
    # filling a large read buffer. The socket timeout also bounds silent reads.
    for chunk in response.iter_content(1):
        if time.monotonic()-started>=READ_BUDGET_SECONDS:
            raise ValueError('Source reading exceeded its time budget')
        data.extend(chunk)
        if len(data)>=limit:
            if truncate: return bytes(data[:limit])
            if len(data)>limit: raise ValueError('Search response too large')
    if time.monotonic()-started>=READ_BUDGET_SECONDS:
        raise ValueError('Source reading exceeded its time budget')
    return bytes(data)

def fetch_text(url,domains):
    parsed=urlsplit(url)
    if parsed.scheme!='https' or parsed.hostname not in domains or parsed.port not in (None,443) or parsed.username or parsed.password:
        raise PermissionError('Research URL is outside the allowed HTTPS domains in config.json')
    started=time.monotonic()
    from .internet import public_bytes,options
    if 'feeds' in options():
        try:raw,content_type=public_bytes(url,160000,False)
        except Exception as exc:raise ValueError('Public text unavailable') from exc
        if not any(t in content_type for t in ('text/','application/json','application/rss+xml','application/xml')):
            raise ValueError('Only text sources are supported.')
    else:
        with requests.get(url,timeout=(5,5),stream=True,allow_redirects=False,
                          headers={'User-Agent':'HIVE-AI-local-research/0.1'}) as response:
            if response.status_code!=200:
                raise ValueError('Source returned HTTP '+str(response.status_code)+'; redirects are not followed.')
            content_type=response.headers.get('Content-Type','').lower()
            if not any(t in content_type for t in ('text/','application/json','application/rss+xml','application/xml')):
                raise ValueError('Only text sources are supported.')
            raw=_read(response,160000,started,truncate=True)
    text=raw.decode('utf-8',errors='replace')
    if 'html' in content_type or 'xml' in content_type:
        class Extract(HTMLParser):
            def __init__(self): super().__init__(); self.parts=[]; self.skip=0
            def handle_starttag(self,tag,attrs):
                if tag in ('script','style'): self.skip+=1
            def handle_endtag(self,tag):
                if tag in ('script','style'): self.skip=max(0,self.skip-1)
            def handle_data(self,data):
                if not self.skip: self.parts.append(data)
        parser=Extract(); parser.feed(text); text=' '.join(parser.parts)
    text=re.sub(r'\s+',' ',text)[:7000]
    if not text.strip(): raise ValueError('Source contained no readable text')
    return {'url':url,'text':text}

def search(query):
    query=str(query).strip()[:240]
    if not query: raise ValueError('Empty search')
    started=time.monotonic()
    from .internet import options,public_bytes
    if 'feeds' in options():
        try:
            data,_=public_bytes('https://en.wikipedia.org/w/api.php?action=query&list=search&srlimit=3&format=json&srsearch='+quote(query,safe=''),100000,True)
        except Exception as exc:raise ValueError('Search unavailable') from exc
    else:
        data=_legacy_search(query,started)
    return _results(data)

def _legacy_search(query,started):
    with requests.get('https://en.wikipedia.org/w/api.php',
                      params={'action':'query','list':'search','srsearch':query,'srlimit':3,'format':'json'},
                      headers={'User-Agent':'HIVE-local-research/0.2'},timeout=(5,5),stream=True,allow_redirects=False) as response:
        if response.status_code!=200: raise ValueError('Search returned HTTP '+str(response.status_code))
        data=_read(response,100000,started)
    return data

def _results(data):
    results=json.loads(data).get('query',{}).get('search',[])
    return {'results':[{'title':r['title'],'url':'https://en.wikipedia.org/wiki/'+quote(r['title'].replace(' ','_'))}
                       for r in results[:3] if isinstance(r,dict) and isinstance(r.get('title'),str)]}
