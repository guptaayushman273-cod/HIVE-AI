"""Fixed, bounded browser exercises for explicitly requested list behavior.

The contract is plain data from the request compiler, never executable tests.
These exercises verify observable behavior, not aesthetic quality or backends.
"""
import time


def validate_requirements(value):
    if value is None:
        return None
    allowed = {'experience','layout','posting','kind', 'count', 'search', 'bulk', 'reset', 'motion'}
    if not isinstance(value, dict) or set(value) - allowed:
        raise ValueError('Invalid website requirements')
    kind = value.get('kind', 'general')
    count = value.get('count')
    if kind not in ('general', 'checklist', 'collection'):
        raise ValueError('Unsupported website requirement kind')
    if count is not None and (type(count) is not int or not 1 <= count <= 200):
        raise ValueError('Website item count must be an integer from 1 to 200')
    result = {'kind': kind, 'count': count}
    if 'experience' in value:
        try:from .experience import validate
        except ImportError:from experience import validate
        result['experience']=validate(value['experience'])
    if 'layout' in value:
        try:from .site_plan import valid
        except ImportError:from site_plan import valid
        result['layout']=valid(value['layout'])
    if 'posting' in value:
        if value['posting'] not in ('click','enter'): raise ValueError('Invalid posting check')
        result['posting']=value['posting']
    for key in ('search', 'bulk', 'reset', 'motion'):
        result[key] = value.get(key, False)
        if type(result[key]) is not bool:
            raise ValueError('Website requirement flags must be booleans')
    if kind == 'general' and (count is not None or result['bulk']):
        raise ValueError('Item counts and bulk selection require a collection')
    return result


# All scripts and selectors are trusted constants. The document supplies only
# text and boolean observations; none of its content is evaluated as test code.
ITEMS = '[data-hive-item]'
SNAPSHOT = r'''() => {
  const visible = e => { const r=e.getBoundingClientRect(), s=getComputedStyle(e);
    if(!(r.width>0 && r.height>0 && s.display!=='none' && s.visibility!=='hidden'))return false;
    for(let p=e;p;p=p.parentElement)if(Number(getComputedStyle(p).opacity)<=.01)return false;
    return true; };
  const rows=Array.from(document.querySelectorAll('[data-hive-item]')).filter(visible).slice(0,201);
  const counter = key => {
    const es=Array.from(document.querySelectorAll('[data-hive-count="'+key+'"]')).filter(visible);
    return es.length===1 && /^\d+$/.test(es[0].textContent.trim()) ? Number(es[0].textContent.trim()) : null;
  };
  return { rows:rows.map(e=>({id:e.getAttribute('data-hive-id'),
    name:(e.getAttribute('data-hive-name')||e.querySelector('label')?.textContent||e.textContent||'').trim().slice(0,120),
    checkboxes:e.querySelectorAll('input[type="checkbox"]').length,
    checked:!!e.querySelector('input[type="checkbox"]')?.checked})),
    checked:counter('checked'), total:counter('total'), remaining:counter('remaining'),
    empty:Array.from(document.querySelectorAll('[data-hive-empty]')).some(e=>visible(e)&&e.textContent.trim().length>0)};
}'''
MOTION = r'''() => {
  const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);return r.width>0&&r.height>0&&s.visibility!=='hidden'&&s.display!=='none'};
  const duration=v=>Math.max(0,...v.split(',').map(x=>parseFloat(x)*(x.trim().endsWith('ms')?.001:1)).filter(Number.isFinite));
  let configured=0, maximum=0, active=0;
  for(const e of Array.from(document.querySelectorAll('body,body *')).slice(0,5000)){
    if(!visible(e))continue;const s=getComputedStyle(e);
    const css=Math.max(s.animationName==='none'?0:duration(s.animationDuration),s.transitionProperty==='none'?0:duration(s.transitionDuration));
    const live=e.getAnimations().map(a=>a.effect?.getComputedTiming()?.duration).filter(x=>typeof x==='number'&&Number.isFinite(x)).map(x=>x/1000);
    const d=Math.max(css,0,...live);if(d>.01)configured++;maximum=Math.max(maximum,d);
    active+=e.getAnimations().filter(a=>a.playState==='running'&&(a.effect?.getComputedTiming()?.duration||0)>10).length;
  }
  return {configured_elements:configured,max_duration_seconds:Math.round(maximum*1000)/1000,active_animations:active};
}'''


def run_features(page, requirements, *, viewport, deadline):
    """Exercise visible contract rows without trusting a model's self-report."""
    req = validate_requirements(requirements)
    if req and req.get('posting') and req['kind']=='general':return posting_probe(page,viewport,req['posting']=='enter')
    if req is None or req['kind'] == 'general':
        return []
    results = []

    def record(name, ok, detail):
        results.append({'name': name, 'viewport': viewport, 'status': 'passed' if ok else 'issues',
                        'detail': str(detail).replace('\n', ' ')[:220]})

    def snapshot():
        if time.monotonic() > deadline:
            raise TimeoutError('Feature check time budget reached')
        return page.evaluate(SNAPSHOT)

    def pause():
        page.wait_for_timeout(100)

    def counts(state, expected_total):
        expected_checked = sum(row['checked'] for row in state['rows'])
        return state['checked'] == expected_checked and state['total'] == expected_total and state['remaining'] == expected_total - expected_checked

    try:
        initial = snapshot()
        rows = initial['rows']
        total = len(rows)
        expected = req['count'] if req['count'] is not None else total
        if req['count'] is not None:
            record('item_count', total == expected and 0 < total <= 200,
                   f'Expected {expected} visible items; found {total}.')
        else:
            record('visible_records', 0 < total <= 200,
                   f'{total} visible items observed; no exact count was verified.')
        ids = [row['id'] for row in rows]
        unique = total > 0 and all(isinstance(key, str) and key.strip() for key in ids) and len(set(ids)) == total
        record('stable_unique_ids', unique, 'Every visible item needs its own non-empty data-hive-id.')
        if req['search']:
            record('search_control', page.locator('[data-hive-search]:visible').count() == 1,
                   'Create a visible labeled search input with the exact data-hive-search attribute.')
        if req['kind'] == 'checklist':
            record('numeric_counters', all(initial[key] is not None for key in ('checked','total','remaining')),
                   'Show numeric-only values in data-hive-count="checked", "total" and "remaining" elements.')
        for requested, action in ((req['bulk'],'all'),(req['reset'],'reset')):
            if requested:
                record(action+'_control', page.locator('[data-hive-action="'+action+'"]:visible').count() == 1,
                       'Create the requested button with data-hive-action="'+action+'".')
        if not total or total > 200 or not unique:
            return results
        checklist = req['kind'] == 'checklist'
        if checklist:
            native = all(row['checkboxes'] == 1 for row in rows)
            record('native_checkboxes', native, f'Expected one native checkbox per item across all {total} items.')
            record('initial_counters', counts(initial, total),
                   f'Expected {sum(row["checked"] for row in rows)} checked and {total} total; saw {initial["checked"]} and {initial["total"]}.')
            if native:
                exercises = [(0, 'first')]
                if total > 1:
                    exercises.append((total - 1, 'last'))
                if total > 2:
                    exercises.extend([(total // 2, 'middle'), (total // 2, 'middle_again')])
                for index, label in exercises:
                    before = snapshot()
                    selected = before['rows'][index]
                    page.locator(ITEMS + ':visible').nth(index).locator('input[type="checkbox"]').click(timeout=900)
                    pause()
                    after = snapshot()
                    expected_states = {row['id']: row['checked'] for row in before['rows']}
                    expected_states[selected['id']] = not selected['checked']
                    actual_states = {row['id']: row['checked'] for row in after['rows']}
                    record('toggle_' + label, actual_states == expected_states,
                           'Toggling an item must change that item only and retain all other selection state.')
                    record('counter_after_' + label, counts(after, total),
                           f'Counters must match all inputs; saw {after["checked"]} checked, {after["remaining"]} remaining and {after["total"]} total.')
        if req['search']:
            before = snapshot()
            search = page.locator('[data-hive-search]:visible')
            if search.count() != 1:
                record('search', False, 'Provide one visible labeled search input with data-hive-search.')
            else:
                search.fill('hive-unmatched-check-9f32', timeout=900)
                pause()
                empty = snapshot()
                record('search_no_results', not empty['rows'] and empty['empty'],
                       f'Unmatched search should hide every item and show an empty message; {len(empty["rows"])} remain.')
                if checklist:
                    record('search_empty_counters', empty['checked'] == before['checked'] and empty['total'] == total and empty['remaining'] == total-before['checked'],
                           'Search must keep global checked and total counters even when no items match.')
                search.fill('', timeout=900)
                pause()
                restored = snapshot()
                record('search_clear_restores', restored['rows'] == before['rows'] and not restored['empty'],
                       'Clearing search must restore every item with the same identity and selection, and hide the empty message.')
                query = before['rows'][-1]['name']
                if query:
                    search.fill(query, timeout=900)
                    pause()
                    matched = snapshot()
                    expected_ids = {row['id'] for row in before['rows'] if query.casefold() in row['name'].casefold()}
                    actual_ids = {row['id'] for row in matched['rows']}
                    record('search_match', actual_ids == expected_ids and not matched['empty'],
                           'Searching an existing item name must show exactly matching items and retain their identities.')
                    if checklist:
                        record('search_match_counters', matched['checked'] == before['checked'] and matched['total'] == total and matched['remaining'] == total-before['checked'],
                               'Filtered results must keep global checked and total counters.')
                    if checklist and matched['rows'] and all(row['checkboxes'] == 1 for row in matched['rows']):
                        target = matched['rows'][0]
                        page.locator(ITEMS + ':visible').first.locator('input[type="checkbox"]').click(timeout=900)
                        pause()
                        expected_states = {row['id']: row['checked'] for row in before['rows']}
                        expected_states[target['id']] = not target['checked']
                        filtered_after = snapshot()
                        record('filtered_selection_counters', filtered_after['checked'] == sum(expected_states.values()) and filtered_after['total'] == total and filtered_after['remaining'] == total-sum(expected_states.values()),
                               'Changing a filtered item must immediately update global counters, including hidden selections.')
                        search.fill('', timeout=900)
                        pause()
                        restored = snapshot()
                        actual_states = {row['id']: row['checked'] for row in restored['rows']}
                        record('filtered_selection_identity', actual_states == expected_states and counts(restored, total),
                               'Changing a filtered item must update that same item and global counters after clearing search.')
                    else:
                        search.fill('', timeout=900)
                        pause()
        if checklist and req['bulk']:
            control = page.locator('[data-hive-action="all"]:visible')
            if control.count() != 1:
                record('select_all', False, 'Provide one visible Mark all control with data-hive-action="all".')
            else:
                search = page.locator('[data-hive-search]:visible')
                filtered = req['search'] and search.count() == 1 and bool(rows[-1]['name'])
                if filtered:
                    search.fill(rows[-1]['name'], timeout=900)
                    pause()
                control.click(timeout=900)
                pause()
                if filtered:
                    search.fill('', timeout=900)
                    pause()
                state = snapshot()
                record('select_all', len(state['rows']) == total and all(row['checked'] for row in state['rows']) and counts(state, total),
                       f'Mark all must check all {total} items, including items hidden by search, and update counters.')
        if req['reset']:
            control = page.locator('[data-hive-action="reset"]:visible')
            if control.count() != 1:
                record('reset', False, 'Provide one visible reset control with data-hive-action="reset".')
            else:
                search = page.locator('[data-hive-search]:visible')
                has_search = req['search'] and search.count() == 1
                if has_search:
                    search.fill('hive-unmatched-reset-check', timeout=900)
                    pause()
                control.click(timeout=900)
                pause()
                state = snapshot()
                ok = len(state['rows']) == total and {row['id'] for row in state['rows']} == set(ids) and not state['empty']
                if checklist:
                    ok = ok and not any(row['checked'] for row in state['rows']) and counts(state, total)
                if has_search:
                    ok = ok and search.input_value(timeout=900) == ''
                record('reset', ok, 'Reset must restore the complete item list and clear all selections and counters.')
    except Exception as error:
        record('feature_check_completed', False, 'Could not finish the required interaction checks: ' + str(error).split('\n')[0])
    return results


def run_motion(page, document_url):
    """Observe both media preferences. Does not rate artistic sophistication."""
    results = []
    try:
        samples = {}
        for preference in ('no-preference', 'reduce'):
            page.emulate_media(reduced_motion=preference)
            page.goto(document_url, wait_until='domcontentloaded')
            page.wait_for_timeout(80)
            samples[preference] = page.evaluate(MOTION)
        normal, reduced = samples['no-preference'], samples['reduce']
        results.append({'name': 'motion_present', 'viewport': 'desktop',
                        'status': 'passed' if normal['configured_elements'] > 0 else 'issues',
                        'detail': 'Requested motion needs an observable animation or transition on visible content.', 'observed': normal})
        suppressed = reduced['max_duration_seconds'] <= .01 and reduced['active_animations'] == 0
        results.append({'name': 'reduced_motion', 'viewport': 'desktop',
                        'status': 'passed' if suppressed else 'issues',
                        'detail': 'Reduced-motion preference must suppress nonessential animation and transitions.', 'observed': reduced})
    except Exception as error:
        results.append({'name': 'motion_check_completed', 'viewport': 'desktop', 'status': 'issues',
                        'detail': ('Could not finish motion checks: ' + str(error).split('\n')[0])[:220]})
    finally:
        page.emulate_media(reduced_motion='reduce')
    return results

def posting_probe(page, viewport, enter):
    import re
    outcome={'name':'Local message posting','viewport':viewport,'status':'issues'}
    try:
        field=page.locator('textarea:visible,input[type=text]:visible,input:not([type]):visible')
        button=page.get_by_role('button',name=re.compile(r'\b(send|post|log|add|publish|submit|record)\b',re.I))
        if field.count()!=1 or button.count()!=1:
            raise ValueError('Expected one visible message input and one clearly named posting button')
        def text():
            return page.locator('body').inner_text(timeout=700)
        for i,marker in enumerate(['HIVE-731 <b>move</b>','HIVE-829'] if enter else ['HIVE-731 <b>move</b>']):
            field.fill(marker,timeout=800)
            if i:field.press('Enter',timeout=800)
            else:button.click(timeout=800)
            page.wait_for_timeout(180)
            visible=text()
            if visible.count(marker)!=1 or field.input_value(timeout=600).strip():
                raise ValueError(('Enter' if i else 'Click')+' must show the input once as literal text and clear the field')
            if i and 'HIVE-731 <b>move</b>' not in visible:
                raise ValueError('Adding the second message lost the first')
        outcome.update(status='passed',detail='Observed literal posting and clearing using click'+(' and Enter' if enter else ''))
    except Exception as exc:
        outcome['detail']=str(exc)[:190]
    return [outcome]
