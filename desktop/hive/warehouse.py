"""One shared, content-addressed document store. Agents hold only references."""
import hashlib
import json
from .common import connect, now

def pack(db, sources):
    refs=[]
    for source in sources:
        if not isinstance(source,dict) or not source.get('url'): raise ValueError('Invalid source')
        ref={k:source[k] for k in ('url','retrieved','document_id') if k in source}
        if 'text' in source:
            content=str(source['text'])[:7000]
            did=hashlib.sha256(content.encode()).hexdigest()
            db.execute('INSERT OR IGNORE INTO documents VALUES(?,?,?)',(did,content,now()))
            ref['document_id']=did
        if 'document_id' in ref:
            if not db.execute('SELECT 1 FROM documents WHERE id=?',(ref['document_id'],)).fetchone(): raise ValueError('Unknown warehouse document')
            db.execute('INSERT OR REPLACE INTO source_locations VALUES(?,?,?)',(ref['url'],ref['document_id'],ref.get('retrieved',now())))
        refs.append(ref)
    return refs

def hydrate(sources, db=None):
    if isinstance(sources,str): sources=json.loads(sources)
    if db is None:
        with connect() as connection: return hydrate(sources,connection)
    result=[]
    for source in sources:
        entry=dict(source)
        if 'document_id' in entry:
            row=db.execute('SELECT text FROM documents WHERE id=?',(entry['document_id'],)).fetchone()
            if row: entry['text']=row['text']
        result.append(entry)
    return result
