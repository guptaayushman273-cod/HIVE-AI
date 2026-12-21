"""Shared cross-site requirements. Only fixed tests run in the offline worker."""
import re,time

RULES={
 'cart':('Add-to-cart control [data-add-cart] and visible numeric [data-cart-count]. Each click adds one unit.'),
 'accordion':('Provide a visible [data-disclose] trigger and one corresponding [data-answer], initially hidden. Click opens useful text, click again closes.'),
 'search_results':('Use a labeled input [data-query] and visible [data-result] records. Filter as typed, unmatched query hides records, clearing restores them.'),
 'todo':('Provide a labeled input [data-new-task], button [data-add-task] and [data-task] rows. Adding shows entered text and clears input. Reject blank text.'),
 'tabs':('Use role=tab buttons linked by aria-controls to role=tabpanel elements. Select first initially. Switching must replace visible content, set aria-selected and hide inactive panels.'),
 'remove_cart':('Provide [data-remove-cart] for the added item. Removing one unit decrements the numeric cart count.')}
def contract(text,kind,market):
    if market:return None
    m=re.search(r'\b([2-4]|two|three|four)[ -]+(?:columns?|panels?|parts?|sections?)(?:\b)',text)
    n=int({'two':2,'three':3,'four':4}.get(m[1],m[1])) if m else 0
    row=bool(m and ('column' in m[0] or re.search(r'side.by.side|horizontally|single row',text)))
    actions=[]
    if re.search(r'\b(?:add.{0,20}(?:cart|basket)|shopping cart|cart functionality|with (?:a )?cart)\b',text):
        actions.append('cart')
        if re.search(r'\bremove\b',text):actions.append('remove_cart')
    if re.search(r'\b(?:accordion|collapsible faq|expandable faq)s?\b',text):actions.append('accordion')
    if kind=='general' and re.search(r'\bsearch(?:able)?\b',text) and not re.search(r'web search|search engine|search online',text):actions.append('search_results')
    if kind!='checklist' and re.search(r'\b(?:to[ -]?do (?:app|list)|add (?:new )?tasks?)\b',text):actions.append('todo')
    if re.search(r'\b(?:tabbed|tabs)\b',text):actions.append('tabs')
    return dict(count=n,row=row,actions=actions) if actions or n else None

def validate(c):
    if (not isinstance(c,dict) or set(c)!={'count','row','actions'} or type(c['count']) is not int
        or c['count'] not in (0,2,3,4) or type(c['row']) is not bool or not isinstance(c['actions'],list)
        or len(c['actions'])>len(RULES) or any(type(k)!=str or k not in RULES for k in c['actions'])
        or len(set(c['actions']))!=len(c['actions'])):raise ValueError('Invalid site checks')
    return c

def guide(req):
    c=req.get('experience') or {}
    lines=['Plan the page around the main user task. Group related controls with their results. Use consistent spacing, legible typography and a clear primary action. Respect explicit layout. Adapt to narrow screens without overlap. For each interaction specify input, state change, visible result and empty/error recovery. Implement handlers and render from state. Avoid decorative controls.']
    if c.get('count'):
        lines.append('Mark exactly '+str(c['count'])+' distinct visible content regions with data-region. Each needs a heading and meaningful content. Do not nest them.'+(' Place in one horizontal row on desktop, stack on mobile.' if c['row'] else ''))
    lines.extend(RULES[k] for k in c.get('actions',[]))
    return ' '.join(lines)

def geometry(boxes,n,row,mobile):
    if len(boxes)!=n or any(not b or b['w']<32 or b['h']<24 for b in boxes):return False
    for i,a in enumerate(boxes):
        for b in boxes[i+1:]:
            apart=abs(a['x']-b['x']) >= (a['w'] if a['x']<b['x'] else b['w'])-1
            stacked=abs(a['y']-b['y']) >= (a['h'] if a['y']<b['y'] else b['h'])-1
            if not (apart or stacked):return False
            if row and not (stacked if mobile else apart and abs(a['y']-b['y'])<28):return False
    return True

BOXES="""()=>Array.from(document.querySelectorAll('[data-region]')).slice(0,6).map(e=>{
let r=e.getBoundingClientRect(),h=e.querySelector('h1,h2,h3,h4,[role=heading]');
return !h||!h.innerText.trim()||!h.offsetWidth||e.innerText.trim().length<=h.innerText.trim().length||e.closest('[hidden]')||getComputedStyle(e).visibility==='hidden'||e.querySelector('[data-region]')?null:{x:r.x,y:r.y,w:r.width,h:r.height}})"""
def probe(page,c,view,deadline):
    results=[]
    def loc(s):return page.locator(s).first
    def click(s):loc(s).click(timeout=600);page.wait_for_timeout(130)
    def fill(s,t):loc(s).fill(t,timeout=600);page.wait_for_timeout(400)
    def count():return int(loc('[data-cart-count]:visible').inner_text(timeout=400).strip())
    def items():return page.locator('[data-result]:visible').all_inner_texts()
    def check(k):
        if k=='regions':return geometry(page.evaluate(BOXES),c['count'],c['row'],view=='mobile')
        if k in ('cart','remove_cart'):
            before=count()
            if k=='remove_cart':
                if before<1:return False
                click('[data-remove-cart]:visible')
                return count()==before-1
            click('[data-add-cart]:visible')
            return count()==before+1
        if k=='accordion':
            answer=loc('[data-answer]')
            if answer.is_visible():return False
            click('[data-disclose]')
            ok=answer.is_visible() and bool(answer.inner_text(timeout=350).strip())
            click('[data-disclose]')
            return ok and not answer.is_visible()
        if k=='search_results':
            initial=items()
            if not initial:return False
            fill('[data-query]','zznoresult84391')
            empty=not items()
            fill('[data-query]','')
            return empty and initial==items()
        if k=='todo':
            marker='Review 84391'
            fill('[data-new-task]',marker)
            click('[data-add-task]')
            tasks=page.locator('[data-task]:visible')
            ok=any(marker in t for t in tasks.all_inner_texts()) and not loc('[data-new-task]').input_value(timeout=300)
            n=tasks.count()
            click('[data-add-task]')
            return ok and n==tasks.count()
        if k=='tabs':
            tabs=page.locator('[role=tab]:visible')
            def active(i):
                return tabs.nth(i).evaluate("""e=>{const p=document.getElementById(e.getAttribute('aria-controls'));return e.getAttribute('aria-selected')==='true'&&p?.getAttribute('role')==='tabpanel'&&p.offsetWidth&&p.innerText.trim()}""",timeout=400)
            a=active(0)
            tabs.nth(1).click(timeout=600);page.wait_for_timeout(150)
            b=active(1)
            return a and b and a!=b and not active(0) and page.locator('[role=tabpanel]:visible').count()==1
        return False
    for k in (['regions'] if c['count'] else [])+c['actions']:
        detail=RULES.get(k,'Match the requested number of regions, headings, spacing and desktop/mobile arrangement.')
        try:ok=time.monotonic()<deadline and bool(check(k))
        except Exception:ok=False
        results.append(dict(viewport=view,name=k,status='passed' if ok else 'issues',detail='Observed' if ok else detail))
    return results

def verify(report,req):
    c=req.get('experience')
    if not c or report.get('status')=='unavailable':return report
    required=set(c['actions'])
    if c['count']:required.add('regions')
    passed={(r.get('viewport'),r.get('name')) for r in report.get('feature_checks',[]) if r.get('status')=='passed'}
    missing=[v+'/'+k for v in ('mobile','desktop') for k in sorted(required) if (v,k) not in passed]
    if not missing:return report
    return dict(report,status='issues',issues=report.get('issues',[])+['Missing or failed website behavior: '+', '.join(missing)])
