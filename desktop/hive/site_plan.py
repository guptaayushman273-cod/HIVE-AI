"""Website layout contracts and offline measurement. No generated website source."""
import re,json,random,math
from html.parser import HTMLParser

TITLES={'gainers':'Gainers','losers':'Losers','volume':'Volume','market':'All pairs',
        'pricing':'Pricing','faq':'FAQ','testimonials':'Testimonials','contact':'Contact',
        'projects':'Projects','skills':'Skills','about':'About','services':'Services',
        'schedule':'Schedule','speakers':'Speakers','gallery':'Gallery','features':'Features',
        'menu':'Menu','reservations':'Reservations','reviews':'Reviews','cart':'Cart','products':'Products'}
def layout(goal):
    text=re.sub(r'\b(?:no|without|do not|don.t)\s+[^;.\n]+','',str(goal).lower())
    market=bool(re.search(r'coin\s*(?:dcx|cdx)|coindcx_futures',text) and 'future' in text)
    sections={}
    if market:
        shared=re.search(r'\btop[ -]*(\d{1,3})\b',text)
        for key,pat in [('gainers',r'\b(?:gainers?|winners?|rises?)\b'),('losers',r'\b(?:losers?|decliners?|fallers?)\b'),('volume',r'\bvolumes?\b')]:
            for hit in re.finditer(pat,text):
                prefix=re.split(r'[;\n.]',text[:hit.start()])[-1][-55:]
                if key=='volume' and not re.search(r'top|highest|most traded|rank',prefix):continue
                n=re.findall(r'\btop[ -]*(\d{1,3})\b',prefix)
                sections[key]=int(n[-1] if n else shared[1] if shared else 10)
                break
        if re.search(r'\ball (?:available |active |futures |trading |market |the )*(?:pairs|coins|markets|contracts)|full (?:table|market)',text):sections['market']=0
    if not market and re.search(r'sections?|parts?|panels?|blocks?|include|with|featuring',text):
        for key in list(TITLES)[4:]:
            if re.search(r'\b'+key+r'\b',text):sections[key]=0
        if len(sections)<2:sections={}
    if not sections:return None
    refresh=re.search(r'refresh[^.\n]{0,35}?\b(\d{1,4})\s*(?:s\b|sec)',text)
    return dict(sections=sections,market=market,sort='market' in sections and 'sort' in text,
                refresh=int(refresh[1]) if market and refresh else 0,
                timestamp=bool(market and re.search(r'last updated|last update|timestamp',text)),
                errors=bool(market and re.search(r'failures?|error|unavailable',text)))
def valid(p):
    if not isinstance(p,dict) or set(p)!={'sections','market','sort','refresh','timestamp','errors'}:raise ValueError('Invalid section plan')
    if any(type(p[k]) is not bool for k in ('market','sort','timestamp','errors')) or type(p['refresh']) is not int or not 0<=p['refresh']<=9999:raise ValueError('Invalid plan flags')
    if not isinstance(p['sections'],dict) or not p['sections']:raise ValueError('Empty plan')
    for k,n in p['sections'].items():
        if k not in TITLES or type(n) is not int or not 0<=n<=999 or (k in list(TITLES)[:4])!=p['market']:raise ValueError('Invalid section')
    return p
def guidance(p):
    if not p:return ''
    keys=p['sections']
    parts=['Mandatory page architecture. Separate visible, non-nested section elements; each has an h2 and useful content. Use these exact id attributes and heading words: '+', '.join(k+' = '+TITLES[k]+(' top '+str(n) if n else '') for k,n in keys.items())+'. Preserve on every revision.']
    if p['market']:
        parts+=['Place requested ranked sections side by side in one equal-width desktop grid row, stacked vertically on mobile. Full market table follows below if requested. Never merge panels. Use one shared rendering routine.',
                'Use only window.hiveFeed("coindcx_futures"), response.data.rows. For each panel filter finite numeric metrics, sort a COPY and slice independently to requested size. Positive changePct descending for gainers, negative ascending for losers, volume descending for volume. Keep original pair IDs and show raw numeric values without abbreviations. Use data-pair equal to the pair ID on every visible ranked item and each full table row. Display pair and value as text. Never invent prices or label change as personal profit.']
        if 'market' in keys:parts+=['Show all rows in #market. Use input id=pair-search if search requested. Search filters only this table and clearing restores it. Use button id=sort-change for numeric changePct sorting in both directions when sorting requested.']
        if p['timestamp']:parts+=['Use time id=updated with datetime from receivedAt.']
        if p['refresh']:parts+=['Use setInterval for feed refresh every '+str(p['refresh'])+' seconds.']
        if p['errors'] and not p['refresh']:parts+=['Provide a refresh button id=refresh.']
        if p['errors']:parts+=['Show a visible role=alert on feed failure; no sample data.']
    return ' '.join(parts)

class Tags(HTMLParser):
    def __init__(self):
        super().__init__();self.ids=[]
    def handle_starttag(self,tag,attrs):
        if tag=='section':self.ids.append(dict(attrs).get('id'))
def missing(content,p):
    q=Tags();q.feed(content)
    return [k for k in p['sections'] if q.ids.count(k)!=1]
def expected(rows,k,n):
    if k=='market':return [r['pair'] for r in rows]
    field='volume' if k=='volume' else 'changePct'
    good=[r for r in rows if type(r.get(field)) in (float,int) and math.isfinite(r[field]) and
          (k=='volume' or (r[field]>0 if k=='gainers' else r[field]<0))]
    return [r['pair'] for r in sorted(good,key=lambda r:r[field],reverse=k!='losers')[:n]]
def sample(p,seed):
    n=max(12,min(50,max(p['sections'].values())+2))
    rows=[dict(pair='B-X%04d_USDT'%(seed*200+i),changePct=round((i-n)*0.61,2),volume=1000+((i*17)%211)*7+i/100,high=140,low=90) for i in range(n*2+1)]
    rows[n]['volume']=None
    random.Random(seed).shuffle(rows)
    return rows
def fixture(p,seed):
    # Inject only in the offline browser worker. Never included in user HTML.
    return """(()=>{let calls=0;const rows="""+json.dumps(sample(p,seed))+""";
    const intervals=[],timer=window.setInterval.bind(window);
    window.setInterval=(fn,ms,...args)=>{intervals.push([fn,ms,args]);return timer(fn,ms,...args)};
    let fail=false;
    window.hiveFeed=async name=>{if(name!=='coindcx_futures'||fail)throw Error('Feed unavailable');calls++;
      return {name,receivedAt:1700000000000,data:{rows:structuredClone(rows)}}};
    window.__hiveTest={calls:()=>calls,fail:()=>{fail=true},tick:ms=>{const item=intervals.find(x=>+x[1]===ms);if(item&&typeof item[0]==='function')item[0](...item[2])}};
    })()"""
SNAP="""ids=>ids.map(id=>{
 const nodes=document.querySelectorAll('section#'+id),s=nodes[0];
 const visible=e=>e&&e.getBoundingClientRect().width>0&&e.getBoundingClientRect().height>0&&getComputedStyle(e).visibility!=='hidden'&&+getComputedStyle(e).opacity>0;
 if(nodes.length!==1||!visible(s)||s.parentElement.closest('section[id]')?.matches(ids.map(i=>'#'+i).join(',')))return null;
 const r=s.getBoundingClientRect(),h=s.querySelector('h2');
 return {heading:visible(h)?h.innerText.slice(0,100):'',length:s.innerText.trim().length,
 x:r.x,y:r.y,w:r.width,h:r.height,rows:[...s.querySelectorAll('[data-pair]')].filter(visible).slice(0,150).map(e=>[e.dataset.pair,e.innerText.slice(0,200)])}
})"""
def metrics(p,rows,snap,label):
    out=[]
    def add(k,ok,why):out.append((k,bool(ok),'OK' if ok else why))
    cards=[]
    for (key,n),s in zip(p['sections'].items(),snap,strict=True):
        present=s and TITLES[key].lower() in s['heading'].lower() and s['length']>len(s['heading'])+3
        add('section_'+key,present,'Separate visible section #'+key+' needs a matching h2 and content')
        if not p['market']:continue
        if key!='market' and s:cards.append(s)
        target=expected(rows,key,n)
        actual=s['rows'] if s else []
        pairs=[x[0] for x in actual]
        ids=(sorted(target)==sorted(pairs) if key=='market' else pairs==target and 0<n<=50)
        lookup={r['pair']:r for r in rows}
        def correct(pair,text):
            if pair not in text or pair not in lookup:return False
            value=lookup[pair]['volume' if key=='volume' else 'changePct']
            vals=re.findall(r'[-+]?\d+(?:\.\d+)?',text.replace(pair,'').replace(',','').replace('−','-'))
            return any(abs(float(v)-value)<0.005 for v in vals)
        add('data_'+key,ids and all(correct(*x) for x in actual),'Check '+key+' count, order, data-pair and visible metric; use full precision up to two decimals. Top N supported through 50.')
    if not p['market']:
        def separate(a,b):
            return a['x']+a['w']<=b['x']+1 or a['y']+a['h']<=b['y']+1
        add('layout',all(snap) and all(separate(a,b) or separate(b,a) for i,a in enumerate(snap) for b in snap[i+1:]),'Avoid overlapping sections.')
    count=len(set(p['sections'])-{'market'})
    if p['market'] and count>=2:
        cards.sort(key=lambda s:s['x'] if label=='desktop' else s['y'])
        good=len(cards)==count and all((abs(a['y']-b['y'])<30 and a['x']+a['w']<=b['x']+1) if label=='desktop' else a['y']+a['h']<=b['y']+1 for a,b in zip(cards,cards[1:]))
        if 'market' in p['sections']:
            table=snap[list(p['sections']).index('market')]
            good=good and bool(table) and all(a['y']+a['h']<=table['y']+1 for a in cards)
        add('layout',good,'Use one non-overlapping desktop row and a vertical mobile stack for rankings. Place the full table below.')
    return out

def names(p,search):
    out={'section_'+k for k in p['sections']}
    if not p['market']:return out|{'layout'}
    out.update('data_'+k for k in p['sections'])
    out.add('feed')
    if len(set(p['sections'])-{'market'})>=2:out.add('layout')
    if search and 'market' in p['sections']:out.add('market_search')
    for k in ['sort','timestamp','refresh','errors']:
        if p[k]:out.add(k)
    return out

def probe(page,req,label,seed):
    p=req['layout']
    findings=[]
    def add(name,ok,detail):
        findings.append({'name':name,'viewport':label,'status':'passed' if ok else 'issues','detail':'Observed' if ok else detail})
    def attempt(key,fn,why):
        try:ok=fn()
        except Exception:ok=False
        add(key,ok,why)
    rows=sample(p,seed)
    def snap():return page.evaluate(SNAP,list(p['sections']))
    try:
        for name,ok,detail in metrics(p,rows,snap(),label):add(name,ok,detail)
    except Exception:add('structure',False,'Could not inspect the section layout.')
    if not p['market']:return findings
    def ids():
        ordered=list(p['sections'])
        return [item[0] for item in snap()[ordered.index('market')]['rows']]
    def search():
        box=page.locator('#pair-search')
        pair=rows[-1]['pair']
        box.fill(pair.lower(),timeout=600);page.wait_for_timeout(360)
        found=ids()
        box.fill('',timeout=600);page.wait_for_timeout(360)
        return found==[pair] and sorted(ids())==sorted(r['pair'] for r in rows)
    def sort():
        order=[r['pair'] for r in sorted(rows,key=lambda r:r['changePct'])]
        actual=[]
        for _ in range(2):
            page.locator('#sort-change').click(timeout=800)
            page.wait_for_timeout(100)
            actual.append(ids())
        return actual in [[order,order[::-1]],[order[::-1],order]]
    def calls():return page.evaluate('window.__hiveTest.calls()')
    def tick():
        before=calls()
        page.evaluate('ms=>window.__hiveTest.tick(ms)',p['refresh']*1000)
        page.wait_for_timeout(200)
        return calls()>before
    def failure():
        page.evaluate('window.__hiveTest.fail()')
        if p['refresh']:page.evaluate('ms=>window.__hiveTest.tick(ms)',p['refresh']*1000)
        else:page.locator('#refresh').click(timeout=700)
        page.wait_for_timeout(320)
        el=page.locator('[role=alert]:visible').first
        return el.is_visible() and bool(el.inner_text(timeout=600).strip())
    attempt('feed',lambda:calls()>0,'Read the named CoinDCX feed on load.')
    if req.get('search') and 'market' in p['sections']:attempt('market_search',search,'Filter #market using #pair-search and restore all rows on clearing.')
    if p['sort']:attempt('sort',sort,'The #sort-change button must sort all rows numerically in both directions.')
    if p['timestamp']:attempt('timestamp',lambda:page.evaluate("""()=>{let e=document.querySelector('time#updated');return !!e?.offsetWidth&&!!e.innerText.trim()&&Date.parse(e.dateTime)===1700000000000}"""),'Show receivedAt in time#updated with ISO datetime.')
    if p['refresh']:attempt('refresh',tick,'Use setInterval to fetch at the requested interval.')
    if p['errors']:attempt('errors',failure,'Show a visible role=alert on failed refresh.')
    return findings

def grade(report,req):
    p=req.get('layout')
    if not p or report.get('status')=='unavailable':return report
    needed=names(p,req.get('search'))
    records=report.get('feature_checks',[])
    ok={(r['viewport'],r['name']) for r in records if r.get('status')=='passed'}
    required={(view,name) for view in ('desktop','mobile') for name in needed}
    missed=sorted(required-ok)
    issues=list(report.get('issues',[]))
    if missed:issues.append('Mandatory checks missing or failed: '+', '.join('/'.join(v) for v in missed[:6]))
    views=report.get('viewports',[])
    both={v.get('name') for v in views}=={'mobile','desktop'}
    if not both:issues.append('Both browser viewport receipts are required.')
    def fraction(prefix):
        group={t for t in required if t[1].startswith(prefix)}
        return len(ok&group)/len(group) if group else len(ok&required)/len(required)
    flow={t for t in required if not t[1].startswith(('data_','section_'))}
    clean=not any(str(x).startswith(('JavaScript error','Preview restriction','A request was blocked')) for x in issues)
    score=round(25*fraction('section_')+20*fraction('layout')+15*int(both and all(v.get('headings') and not v.get('unlabeled_controls') and v.get('visible_text',0)>=30 for v in views))+15*(len(flow&ok)/len(flow) if flow else fraction('section_'))+10*fraction('data_')+10*int(both and all(v.get('viewport_meta') and not v.get('horizontal_overflow') for v in views))+5*int(clean))
    if score<85:issues.append('Measured score below 85/100.')
    if any(r.get('status')!='passed' for r in records) and not issues:issues.append('A feature check failed.')
    return dict(report,issues=issues,score=score,status='issues' if issues or report.get('status')!='passed' else 'passed')
