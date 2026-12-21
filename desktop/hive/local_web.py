"""Local sparse perceptron for website planning. Training has no data import API."""
import json,random,re,zlib,os,tempfile
from pathlib import Path
# Each row includes training vocabulary, fixed guidance and separate evaluation requests.
BANK=[
('search filter query sort catalog results find dropdown list','Derive visible rows from the current query. Clearing search restores all rows. Handle zero matches.','filter products by category|show a search box for students|find matching songs|sort results by name'),
('mobile phone tablet responsive narrow width screen layout grid','Use flexible widths, wrap controls and check overflow at phone widths.','cards overflow on my phone|fit a narrow display|responsive event board|support tablet screens'),
('form submit registration signup email validation required field input','Associate labels and inputs, validate before submit and clearly label simulated submissions.','validate the registration data|reject missing required fields|newsletter signup|show errors below each input'),
('keyboard accessibility focus accessible tab modal dialog navigation aria','Provide keyboard controls, visible focus and labels. Restore focus after dismissing a dialog.','open dialog without a mouse|accessible menu|let me tab between buttons|restore focus on close'),
('theme save storage persist remember offline preferences reload localstorage','Guard storage reads and writes. Explain temporary state when persistence fails.','remember my dark mode|persist the settings|keep preferences after reload|offline notes'),
('animation motion animate transitions slide moving effects carousel animated','Respect reduced motion and keep essential content visible without animation.','stop carousel movement|animated hero|turn off motion|slide between photos'),
('cart total quantity subtotal price coupon checkout discount tax','Compute line totals from quantities and unit prices, then recalculate the displayed total on edits.','apply discount code|increment cart items|recalculate price|show tax breakdown'),
('attendance select selection checkbox selected bulk reset toggle count','Track selection by stable IDs. Derive counts after each edit and test bulk actions under filtering.','checkbox per student|reset all choices|bulk mark present|attendance for thirty students')]
BANK.extend([
 ('chat comments posting guestbook messages discussion forum replies thread','Use labelled standalone posting controls. Bind the counter, append literal user text, clear the field and test click and Enter.','chess chat with a message count|post comments about the match|workshop guestbook|community discussion board'),
 ('splitter gratuity splitting guests diners bill tip','Use decimal amounts and a positive integer headcount. Reject invalid entries with inline feedback and recompute shares after corrections.','split the bill in rupees|tip for three guests|restaurant gratuity calculator|expense splitter')])
def tokens(s):return sorted(set(re.findall('[a-z]+',s.lower())))
def rank(w,s):
    x=tokens(s)
    if 'count' in x and not set(x).intersection({'attendance','selection','bulk','checkbox','roster','toggle','selected','select'}):
        x.remove('count')
    return sorted(((sum(row.get(t,0) for t in x),i) for i,row in enumerate(w)),reverse=True)
def evaluate(w):
    return [sum(rank(w,q)[0][1]==i and rank(w,q)[0][0]>rank(w,q)[1][0] for q in row[2].split('|')) for i,row in enumerate(BANK)]
def train(old=None):
    step=old['round']+1 if old else 1
    rng=random.Random(step+778)
    w=[dict(row) for row in old['weights']] if old else []
    w.extend({} for _ in range(len(BANK)-len(w)))
    examples=[]
    for i,(text,_,_) in enumerate(BANK):
        vocab=text.split()
        for k in range(48):
            examples.append((' '.join(rng.sample(vocab,1+k%3)),i))
    rng.shuffle(examples)
    updates=0
    for s,y in examples:
        scores=rank(w,s)
        wrong=next((v,i) for v,i in scores if i!=y)
        if sum(w[y].get(t,0) for t in tokens(s))<=wrong[0]+1:
            for t in tokens(s):
                for idx,sign in [(y,1),(wrong[1],-1)]:
                    w[idx][t]=w[idx].get(t,0)+sign
            updates+=1
    scores=evaluate(w)
    accepted=not old or all(a>=b for a,b in zip(scores,old['scores']))
    return dict(version=4,round=step,examples=(old['examples'] if old else 0)+len(examples),updates=updates,accepted=accepted,
                weights=w if accepted else old['weights'],scores=scores if accepted else old['scores'])
def load(path):
    return json.loads(zlib.decompress(path.read_bytes()))
def save(path,m):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        f.write(zlib.compress(json.dumps(m).encode(),9))
    os.replace(f.name,path)
# Each line pairs one local exercise vocabulary with a distinct validation prompt.
EXTRA=[
 ('lookup filtering sortable searchbar filters sorting','sortable orders by customer'),
 ('breakpoints smartphone resize phones overflow desktop','fit on smaller phones'),
 ('validate fields submissions register password signups','register for the course'),
 ('keys screenreader dialogs focusable shortcuts','support navigation shortcuts'),
 ('settings saved restore persistent cache refresh','keep settings after reopening'),
 ('transitions animations autoplay slides slideshow fade','pause all animations'),
 ('basket prices totals shipping discounts quantities','calculate shipping costs'),
 ('checkboxes roster marking deselect selections tally','deselect everyone')]
EXTRA.extend([('comment chatting send conversation messaging','send a move and show the count'),('tips headcount split shares','divide dinner between diners')])
NEG=['write a poem','news page','tell a joke','about us','photography portfolio','create a logo']
def decisions(w,text):
    return sorted(i for score,i in rank(w,text)[:2] if score>0)
def checks():
    for i,(_,_,qs) in enumerate(BANK):
        for q in qs.split('|'):yield q,[i]
        yield EXTRA[i][1],[i]
        j=(i+3)%8
        yield BANK[i][2].split('|')[0]+' and '+EXTRA[j][1],sorted([i,j])
    for q in NEG:yield q,[]
    for q in ('word count','view count','count articles','character count'): yield q,[]
def results(w):
    return [decisions(w,s)==target for s,target in checks()]
def promote(old,new):
    return len(old)==len(new) and sum(new)>sum(old) and all(not a or b for a,b in zip(old,new))
def propose(weights,seed):
    # Train only on labelled synthetic samples. The validation strings are never optimizer inputs.
    rng=random.Random(seed)
    w=[dict(r) for r in weights]+[{} for _ in range(len(BANK)-len(weights))]
    samples=[]
    for i,(base,_,_) in enumerate(BANK):
        vocab=(base+' '+EXTRA[i][0]).split()
        for k in range(48):
            samples.append((rng.sample(vocab,1+k%3),i))
    rng.shuffle(samples)
    updates=0
    for x,y in samples:
        scores=rank(w,' '.join(x))
        wrong=next(v for v,j in scores if j!=y)
        if sum(w[y].get(t,0) for t in x)<=wrong+1:
            for t in x:w[y][t]=w[y].get(t,0)+1
            updates+=1
    return w,updates
def evolve(m,job):
    if job in m.get('jobs',[]) or job==m.get('job'):return m
    before=results(m['weights'])
    step=m['round']+1
    state=dict(m,version=4,round=step,job=job,jobs=(m.get('jobs',[])+[job])[-64:],accepted=False,updates=0)
    if all(before) or m.get('stale',0)>=3:
        state.update(status='frozen' if m.get('stale',0)>=3 else 'plateau',checked=sum(before),total=len(before))
        return state
    options=[]
    for k in range(3):
        w,u=propose(m['weights'],step*100+k)
        after=results(w)
        if promote(before,after):options.append((sum(after),u,w))
    state.update(examples=m['examples']+3*48*len(BANK),checked=sum(before),total=len(before),stale=m.get('stale',0)+1,status='rejected')
    if options:
        score,u,w=max(options,key=lambda x:(x[0],-x[1]))
        state.update(weights=w,updates=u,accepted=True,checked=score,stale=0,status='promoted',scores=evaluate(w),
                     previous={'weights':m['weights'],'scores':m['scores']})
    return state
def cycle(path,job):
    old=load(path)
    m=evolve(old,job)
    if m is not old:save(path,m)
    return f"Local web planner: {m.get('status','repeat')}, {sum(results(m['weights']))}/{len(results(m['weights']))} development checks. Round {m['round']}. No web data."
def revert(path):
    m=load(path)
    if not m.get('previous'):raise ValueError('No earlier promoted weights are available')
    m.update(m.pop('previous'))
    m.update(stale=3,status='rolled back; training frozen',accepted=False,checked=sum(results(m['weights'])))
    save(path,m)

def hint(goal):
    try:
        from .common import DATA
        m=load(DATA/'web_local_v2.z')
        return [BANK[i][1] for v,i in rank(m['weights'],goal)[:2] if v>0]
    except (OSError,zlib.error,ValueError,IndexError,KeyError,TypeError):return []
