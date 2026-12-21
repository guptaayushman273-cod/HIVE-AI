import json,re
from html.parser import HTMLParser
class Inspect(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids=set();self.duplicates=set();self.tables={};self.key=None;self.head=False
    def handle_starttag(self,tag,attrs):
        a=dict(attrs);i=a.get('id')
        if i:
            if i in self.ids:self.duplicates.add(i)
            self.ids.add(i)
        if tag=='section':self.key=i
        if self.key and tag=='th':
            self.tables.setdefault(self.key,[]).append('')
            self.head=True
    def handle_endtag(self,tag):
        if tag=='section':self.key=None
        if tag=='th':self.head=False
    def handle_data(self,data):
        if self.head and self.key:self.tables[self.key][-1]+=data
def inspect(content):
    p=Inspect();p.feed(content)
    if p.duplicates:raise ValueError('Duplicate HTML IDs: '+', '.join(sorted(p.duplicates)[:6])+'. Give each target a unique ID and update the corresponding JS selectors.')
    return p
def prepare(body,keys):
    for key in keys:
        body=re.sub(r'(<tbody\b[^>]*?\bid\s*=\s*["\x27])'+re.escape(key)+r'(?=["\x27])',lambda m:m[1]+key+'-rows',body,flags=re.I)
    if '.dashboard' not in body:
        body=body.replace('<main>','<main class="dashboard">')
    return body

def bind(body,req):
    p=req['layout']
    if not p['market']:return None
    q=inspect(body)
    keys=p['sections']
    names={'pair':'pair','symbol':'pair','market':'pair','tradingpair':'pair','change':'changePct','24hchange':'changePct','changepct':'changePct','change24h':'changePct','high':'high','low':'low','volume':'volume','24hvolume':'volume','volume24h':'volume','24hhigh':'high','24hlow':'low','rank':'rank','':'rank'}
    fields={}
    for k in keys:
        cols=[names.get(re.sub('[^a-z0-9]','',x.lower())) for x in q.tables.get(k,[])]
        if None in cols or 'pair' not in cols or ('volume' if k=='volume' else 'changePct') not in cols:return None
        fields[k]=cols
    if req['search'] and 'pair-search' not in q.ids:return None
    if p['sort'] and 'sort-change' not in q.ids:return None
    return DRIVER.replace('CONFIG',json.dumps(dict(fields=fields,counts=keys,seconds=p['refresh'])))
DRIVER=r"""
(async()=>{
const cfg=CONFIG,by=id=>document.getElementById(id),make=t=>document.createElement(t);
const query=by('pair-search'),sort=by('sort-change'),main=document.querySelector('main');
let stamp=by('updated'),alertBox=document.querySelector('[role=alert]');
if(!stamp||stamp.tagName!=='TIME'){let t=make('time');t.id='updated';if(stamp)stamp.replaceWith(t);else main.before(t);stamp=t}
if(!alertBox){alertBox=make('div');alertBox.setAttribute('role','alert');main.before(alertBox)}
const targets={},keys=Object.keys(cfg.fields);
for(const k of keys){
 let section=by(k),table=section.querySelector('table');
 targets[k]=table.tBodies[0]||table.createTBody();
 section.style.minWidth='0';section.style.overflowX='auto';
 if(k==='market')section.style.gridColumn='1 / -1';
}
const media=matchMedia('(min-width: 960px)');
function layout(){main.style.display='grid';main.style.gap='16px';main.style.gridTemplateColumns=media.matches?'repeat('+Math.max(1,keys.filter(k=>k!=='market').length)+', minmax(0,1fr))':'minmax(0,1fr)'}
layout();media.addEventListener('change',layout);
let records=[],direction=0,busy=false;
const numeric=x=>x!=null&&x!==''&&Number.isFinite(Number(x));
function select(k){
 const field=k==='volume'?'volume':'changePct';
 if(k==='market'){
  const term=(query?.value||'').trim().toLowerCase();
  const rows=records.filter(r=>r.pair.toLowerCase().includes(term));
  return direction?rows.sort((a,b)=>direction*(a.changePct-b.changePct)):rows
 }
 return records.filter(r=>numeric(r[field])&&(k==='volume'||(k==='gainers'?r.changePct>0:r.changePct<0)))
 .sort((a,b)=>(k==='losers'?1:-1)*(a[field]-b[field])).slice(0,cfg.counts[k])
}
function draw(k){
 const frag=document.createDocumentFragment(),rows=select(k);
 rows.forEach((r,i)=>{
  const tr=make('tr');tr.dataset.pair=r.pair;
  for(const field of cfg.fields[k]){
   const td=make('td');td.textContent=field==='rank'?String(i+1):String(r[field]??'—');
   if(field==='changePct'&&numeric(r[field])){td.textContent+='%';td.style.color=r[field]>0?'#27c483':r[field]<0?'#f76779':'inherit'}
   tr.append(td)
  }
  frag.append(tr)
 });
 if(!rows.length){const tr=make('tr'),td=make('td');td.colSpan=cfg.fields[k].length;td.textContent='No matches';tr.append(td);frag.append(tr)}
 targets[k].replaceChildren(frag)
}
if(query&&targets.market){query.setAttribute('aria-label','Search pairs');query.addEventListener('input',()=>draw('market'))}
if(sort&&targets.market)sort.addEventListener('click',()=>{direction=direction===1?-1:1;draw('market')});
async function load(){
 if(busy)return;busy=true;
 try{
  const response=await window.hiveFeed('coindcx_futures');
  const rows=response.data.rows.filter(r=>typeof r?.pair==='string'&&r.pair);
  if(!rows.length)throw Error('empty');
  const when=new Date(response.receivedAt);
  records=rows;keys.forEach(draw);stamp.dateTime=when.toISOString();stamp.textContent='Updated '+when.toLocaleString();
  alertBox.hidden=true;alertBox.textContent=''
 }catch(e){alertBox.hidden=false;alertBox.textContent=records.length?'Refresh failed. Showing previous data.':'Feed unavailable. Check preview permissions.'}
 finally{busy=false}
}
by('refresh')?.addEventListener('click',load);
if(cfg.seconds)setInterval(load,cfg.seconds*1000);
await load()
})();
"""
