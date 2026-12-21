"""Bounded, isolated browser checks for generated self-contained HTML.

The checker has fixed probes, not a general browser/JavaScript tool. A receipt
describes observations only; passing is not proof of visual quality, full
accessibility, business logic, a working backend, or deployment.
"""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
try:
    from .web_acceptance import validate_requirements, run_features, run_motion
except ImportError:  # The isolated helper is launched directly by filename.
    from web_acceptance import validate_requirements, run_features, run_motion

MAX_HTML = 60000
TIMEOUT_SECONDS = 40
DOCUMENT_URL = 'https://hive-check.invalid/'
CSP = ("sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; "
       "style-src 'unsafe-inline'; img-src data:; connect-src 'none'; "
       "frame-src 'none'; object-src 'none'; worker-src 'none'; base-uri 'none'; "
       "form-action 'none'; frame-ancestors 'none'")
PERMISSIONS = ('camera=(), microphone=(), geolocation=(), payment=(), usb=(), '
               'serial=(), bluetooth=(), clipboard-read=(), clipboard-write=()')
SCOPE = [
    'Target viewports: 390x844 and 1440x900 in a fresh offline browser; see status and viewports for completed runs.',
    'Probe scope: horizontal overflow, visible content, title, language, viewport, heading, control labels and section links.',
    'Interaction scope: script errors, up to two text/search fields, two selects and six button clicks; see input_samples and button_samples.',
    'When explicit requirements are supplied, fixed list count, selection, search, bulk/reset and motion checks are reported in feature_checks.',
    'Not a full accessibility audit, visual design review, exhaustive feature test, backend test or deployment.',
]
VIEWPORTS = (('mobile', 390, 844), ('desktop', 1440, 900))

# This script is constant application code. No model-provided expression,
# selector, URL, command, or filesystem location is evaluated by the checker.
PROBE = r'''() => {
  const visible = e => { const r=e.getBoundingClientRect(), s=getComputedStyle(e);
    return r.width>0 && r.height>0 && s.display!=='none' && s.visibility!=='hidden'; };
  const compact = v => String(v||'').replace(/\s+/g,' ').trim();
  const name = e => compact(e.getAttribute('aria-label')) ||
    compact((e.getAttribute('aria-labelledby')||'').split(/\s+/).map(id=>document.getElementById(id)?.textContent||'').join(' ')) ||
    compact(Array.from(e.labels||[]).map(l=>l.textContent).join(' ')) ||
    (/^(button|submit|reset)$/i.test(e.type||'') ? compact(e.value) : '') ||
    compact(e.alt) || (e.tagName==='INPUT' || e.tagName==='SELECT' || e.tagName==='TEXTAREA' ? '' : compact(e.textContent)) ||
    compact(e.title);
  const controls=Array.from(document.querySelectorAll('button,input:not([type=hidden]),select,textarea,[role=button],a[href]')).slice(0,500);
  const unnamed=controls.filter(e=>visible(e)&&!name(e)).map(e=>e.tagName.toLowerCase()+(e.type?' type='+e.type:'')).slice(0,12);
  const broken=[];
  for(const a of Array.from(document.querySelectorAll('a[href^="#"]')).slice(0,500)) {
    const raw=a.getAttribute('href'); if(!visible(a))continue;
    if(raw==='#'){broken.push('empty # link');continue;}
    let id; try{id=decodeURIComponent(raw.slice(1));}catch(_){broken.push('invalid fragment');continue;}
    if(!document.getElementById(id) && !Array.from(document.getElementsByName(id)).some(e=>e.tagName==='A'))broken.push(id.slice(0,80));
  }
  return { title:compact(document.title).slice(0,120), language:compact(document.documentElement.lang).slice(0,30),
    viewport_meta:/\bwidth\s*=\s*device-width\b/i.test(document.querySelector('meta[name="viewport" i]')?.content||''),
    headings:document.querySelectorAll('h1').length,
    visible_text:compact(document.body?.innerText).length,
    horizontal_overflow:Math.max(document.documentElement.scrollWidth,document.body?.scrollWidth||0)>innerWidth+2,
    overflowing_elements:Array.from(document.querySelectorAll('body *')).slice(0,5000).filter(e=>{const r=e.getBoundingClientRect();return visible(e)&&(r.right>innerWidth+2||r.left< -2);}).slice(0,5).map(e=>({element:e.tagName.toLowerCase()+(e.id?'#'+e.id:'')+(typeof e.className==='string'&&e.className?'.'+e.className.trim().split(/\s+/).join('.'):''),width:Math.round(e.getBoundingClientRect().width)})),
    viewport_width:innerWidth, document_width:Math.max(document.documentElement.scrollWidth,document.body?.scrollWidth||0),
    unlabeled_controls:unnamed, broken_section_links:broken.slice(0,12),
    control_count:controls.length,
    visible_checkbox_count:controls.filter(e=>e.tagName==='INPUT'&&e.type==='checkbox'&&visible(e)).length,
    checked_checkbox_count:controls.filter(e=>e.tagName==='INPUT'&&e.type==='checkbox'&&visible(e)&&e.checked).length,
    dom_elements:document.querySelectorAll('*').length };
}'''
DISABLE_RTC = r'''(() => {
  for (const key of ['RTCPeerConnection','webkitRTCPeerConnection']) {
    try { Object.defineProperty(window,key,{value:undefined,writable:false,configurable:false}); } catch (_) {}
  }
})()'''


def _base(content):
    return {'status': 'unavailable', 'sha256': hashlib.sha256(content.encode('utf-8')).hexdigest(),
            'checked_at': datetime.now(timezone.utc).isoformat(), 'issues': [],
            'checks': [], 'viewports': [], 'button_samples': [], 'input_samples': [], 'screenshots': [], 'scope': SCOPE[:],
            'feature_checks': []}


def _browser_path():
    candidates = []
    for variable in ('PROGRAMFILES', 'PROGRAMFILES(X86)', 'LOCALAPPDATA'):
        root = os.environ.get(variable)
        if root:
            candidates.extend([Path(root)/'Google/Chrome/Application/chrome.exe',
                               Path(root)/'Microsoft/Edge/Application/msedge.exe'])
    for name in ('google-chrome', 'chromium', 'chromium-browser', 'msedge'):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    return next((str(path) for path in candidates if path.is_file()), None)


def _browser_environment():
    # The browser never inherits API keys or HIVE authentication variables.
    permitted = {'SYSTEMROOT','WINDIR','TEMP','TMP','TMPDIR','LOCALAPPDATA','PROGRAMFILES',
                 'PROGRAMFILES(X86)','PATH','COMSPEC','LANG','LC_ALL','DISPLAY'}
    return {key: value for key, value in os.environ.items() if key.upper() in permitted}


def _output_directory(value):
    if value is None:
        return None
    target = Path(value).absolute()
    # The caller supplies this path, never the model or generated document.
    for item in (target, *target.parents):
        if item.is_symlink() or (hasattr(item, 'is_junction') and item.is_junction()):
            raise ValueError('Screenshot directory must not contain links')
    target.mkdir(parents=True, exist_ok=True)
    return target.resolve()


def _add_issue(receipt, message):
    value = str(message).replace('\n', ' ')[:240]
    if value not in receipt['issues'] and len(receipt['issues']) < 20:
        receipt['issues'].append(value)


def _script_error(receipt, error):
    message = str(error).split('\n')[0][:130]
    stack = str(getattr(error, 'stack', '') or '')
    frame = next((line.strip() for line in stack.splitlines()
                  if line.strip().startswith('at ') or DOCUMENT_URL in line), '')
    _add_issue(receipt, 'JavaScript error: ' + message + (' | ' + frame if frame else ''))


def _sample_inputs(page, receipt, started):
    """Exercise only fixed non-sensitive controls in the isolated preview."""
    groups = (
        ('text', 'input:not([type]),input[type="text"],input[type="search"]'),
        ('select', 'select'),
    )
    for kind, selector in groups:
        controls = page.locator(selector)
        sampled = 0
        for index in range(min(controls.count(), 30)):
            if time.monotonic() - started > 18:
                receipt['input_sample_note'] = 'Stopped sampling at the time budget.'
                return
            if sampled >= 2:
                break
            control = controls.nth(index)
            try:
                if not control.is_visible() or not control.is_enabled():
                    continue
                if kind == 'text' and not control.is_editable():
                    continue
                sample = {'kind':kind, 'index':index, 'status':'not_changed'}
                before = len(receipt['issues'])
                sampled += 1
                if kind == 'text':
                    control.fill('hive-check-no-match', timeout=600)
                    control.press('Tab', timeout=600)
                    page.wait_for_timeout(100)
                    control.fill('', timeout=600)
                    control.press('Tab', timeout=600)
                    sample['status'] = 'filled_and_cleared'
                else:
                    # Fixed probe only, not a model-supplied selector/expression.
                    options = control.locator('option').evaluate_all('''options => options.slice(0,100).map((o,index)=>({
                        index,selected:o.selected,disabled:o.disabled||!!o.closest('optgroup')?.disabled}))''')
                    original = [option['index'] for option in options if option['selected']]
                    alternative = next((option['index'] for option in options
                                        if not option['disabled'] and not option['selected']), None)
                    if alternative is None:
                        sample['status'] = 'no_enabled_alternative'
                    else:
                        control.select_option(index=alternative, timeout=600)
                        page.wait_for_timeout(100)
                        control.select_option(index=original, timeout=600)
                        sample['status'] = 'changed_and_restored'
                page.wait_for_timeout(100)
                sample['new_issue_count'] = len(receipt['issues']) - before
                receipt['input_samples'].append(sample)
            except Exception as error:
                receipt['input_samples'].append({'kind':kind, 'index':index, 'status':'could_not_complete',
                                                 'note':str(error).split('\n')[0][:180]})


def _findings(receipt, label, probe):
    if not probe['title']:
        _add_issue(receipt, 'Missing page title.')
    if not probe['language']:
        _add_issue(receipt, 'Set a language on the html element (for example lang="en").')
    if not probe['viewport_meta']:
        _add_issue(receipt, 'Add a device-width viewport meta tag for mobile layout.')
    if not probe['headings']:
        _add_issue(receipt, 'Missing primary h1 heading.')
    if probe['visible_text'] < 10:
        _add_issue(receipt, label + ': the rendered page has little or no visible text.')
    if probe['horizontal_overflow']:
        _add_issue(receipt, f"{label}: horizontal overflow ({probe['document_width']}px document in {probe['viewport_width']}px viewport).")
        if probe.get('overflowing_elements'):
            _add_issue(receipt, label + ': overflowing elements: ' + ', '.join(item['element']+' '+str(item['width'])+'px' for item in probe['overflowing_elements']))
    if probe['unlabeled_controls']:
        _add_issue(receipt, label + ': visible controls need accessible names: ' + ', '.join(probe['unlabeled_controls']))
    if probe['broken_section_links']:
        _add_issue(receipt, label + ': broken or placeholder section links: ' + ', '.join(probe['broken_section_links']))
    if probe['dom_elements'] > 5000:
        _add_issue(receipt, 'The document exceeds the 5000-element inspection budget; some controls were not inspected.')


def _run_browser(content, output_dir=None, requirements=None):
    requirements = validate_requirements(requirements)
    receipt = _base(content)
    if requirements is not None:
        receipt['requirements'] = requirements
    started = time.monotonic()
    executable = _browser_path()
    if not executable:
        receipt['note'] = 'Browser checks did not run: install Google Chrome or Microsoft Edge.'
        return receipt
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        receipt['note'] = 'Browser checks did not run: the Playwright Python package is not installed.'
        return receipt
    try:
        destination = _output_directory(output_dir)
        with sync_playwright() as automation:
            browser = automation.chromium.launch(
                executable_path=executable, headless=True, chromium_sandbox=True, timeout=8000,
                env=_browser_environment(),
                proxy={'server': 'http://127.0.0.1:9', 'bypass': ''},
                args=['--proxy-bypass-list=<-loopback>', '--force-webrtc-ip-handling-policy=disable_non_proxied_udp',
                      '--disable-background-networking', '--disable-component-update', '--disable-sync'])
            try:
                context = browser.new_context(accept_downloads=False, permissions=[], service_workers='block',
                                              offline=True, viewport={'width':1440,'height':900}, reduced_motion='reduce')
                context.set_default_timeout(1500)
                context.set_default_navigation_timeout(2500)
                context.add_init_script(DISABLE_RTC)
                context.route_web_socket('**/*', lambda socket: socket.close())

                def route_request(route):
                    request = route.request
                    if request.url == DOCUMENT_URL and request.is_navigation_request() and request.frame == page.main_frame:
                        route.fulfill(status=200, content_type='text/html; charset=utf-8', body=content,
                                      headers={'Content-Security-Policy':CSP, 'Permissions-Policy':PERMISSIONS,
                                               'Cache-Control':'no-store', 'X-Content-Type-Options':'nosniff'})
                    else:
                        _add_issue(receipt, 'A request was blocked: this preview must work without network access or external files.')
                        route.abort('blockedbyclient')

                context.route('**/*', route_request)
                plan=(requirements or {}).get('layout')
                if plan:
                    try:from .site_plan import fixture,probe as section_probe
                    except ImportError:from site_plan import fixture,probe as section_probe
                page = context.new_page()
                context.on('page', lambda popup: popup.close())
                page.on('pageerror', lambda error: _script_error(receipt, error))
                page.on('dialog', lambda dialog: dialog.dismiss())
                page.on('download', lambda download: download.cancel())

                def console_message(message):
                    # CSP failures identify unsupported external assets, storage,
                    # native dialogs, or forms; unrelated browser warnings do not.
                    if message.type == 'error' and ('Content Security Policy' in message.text or 'sandboxed' in message.text):
                        _add_issue(receipt, 'Preview restriction: ' + message.text)
                page.on('console', console_message)
                seed=1
                if plan and plan['market']:
                    import secrets
                    seed=secrets.randbelow(300)+1
                    page.add_init_script(script=fixture(plan,seed))
                for label, width, height in VIEWPORTS:
                    page.set_viewport_size({'width':width,'height':height})
                    page.goto(DOCUMENT_URL, wait_until='domcontentloaded')
                    page.wait_for_timeout(250)
                    probe = page.evaluate(PROBE)
                    receipt['viewports'].append({'name':label,'width':width,'height':height,**probe})
                    _findings(receipt, label, probe)
                    if destination:
                        target = destination / (label + '.jpg')
                        if target.exists():
                            raise ValueError('Screenshot target already exists; use a fresh check directory')
                        page.screenshot(path=str(target), type='jpeg', quality=70, full_page=False, timeout=2000,
                                        animations='disabled')
                        receipt['screenshots'].append(str(target))
                    if plan:
                        receipt['feature_checks'].extend(section_probe(page,requirements,label,seed))
                    if requirements and requirements.get('experience'):
                        try:from .experience import probe as behavior
                        except ImportError:from experience import probe as behavior
                        receipt['feature_checks'].extend(behavior(page,requirements['experience'],label,started+27))
                        page.goto(DOCUMENT_URL, wait_until='domcontentloaded')
                        page.wait_for_timeout(250)
                    receipt['feature_checks'].extend(run_features(page, requirements, viewport=label, deadline=started + 29))
                if requirements and requirements['motion']:
                    receipt['feature_checks'].extend(run_motion(page, DOCUMENT_URL))
                for finding in receipt['feature_checks']:
                    if finding['status'] != 'passed':
                        _add_issue(receipt, finding['viewport'] + ': ' + finding['name'] + ': ' + finding['detail'])
                if receipt['feature_checks']:
                    # Generic samples must start from a fresh document, not the
                    # state left behind by a specific acceptance exercise.
                    page.goto(DOCUMENT_URL, wait_until='domcontentloaded')
                    page.wait_for_timeout(100)
                _sample_inputs(page, receipt, started)
                buttons = page.locator('button,input[type="button"],input[type="submit"],input[type="reset"],[role="button"]')
                for index in range(min(buttons.count(), 6)):
                    if time.monotonic() - started > 18:
                        receipt['button_sample_note'] = 'Stopped sampling at the time budget.'
                        break
                    button = buttons.nth(index)
                    if not button.is_visible() or not button.is_enabled():
                        continue
                    before = len(receipt['issues'])
                    sample = {'index':index, 'status':'not_clicked'}
                    try:
                        # A fixed locator and browser click, never eval of a
                        # generated test or arbitrary model-selected JavaScript.
                        state_js='''()=>JSON.stringify([document.body.innerText.slice(0,50000),location.hash,scrollY,
                        [...document.querySelectorAll('input,select,textarea,button,details')].slice(0,80).map(e=>[e.value,e.checked,e.open,e.disabled,e.getAttribute('aria-expanded'),e.getAttribute('aria-pressed'),e.getAttribute('aria-selected')])])'''
                        previous_state=page.evaluate(state_js)
                        button.click(timeout=600, no_wait_after=True)
                        page.wait_for_timeout(100)
                        sample['status'] = 'clicked'
                        sample['observed_change']=previous_state!=page.evaluate(state_js)
                        if not sample['observed_change']:sample['note']='No immediate text, navigation or control change observed. Review manually.'
                    except Exception as error:
                        sample['status'] = 'could_not_click'
                        sample['note'] = str(error).split('\n')[0][:180]
                    sample['new_issue_count'] = len(receipt['issues']) - before
                    receipt['button_samples'].append(sample)
                receipt['checks'] = ['two_viewport_render','horizontal_overflow','visible_content','title_language_viewport_heading',
                                     'visible_control_names','internal_section_links','javascript_errors','sample_text_and_select_inputs',
                                     'sample_button_clicks']
                if receipt['feature_checks']:
                    receipt['checks'].append('requested_feature_behavior')
                receipt['status'] = 'issues' if receipt['issues'] else 'passed'
                receipt['note'] = 'These limited browser checks ran. See feature_checks for exercised requirements; untested features and visual quality still need review.'
                context.close()
            finally:
                browser.close()
    except Exception as error:
        receipt['status'] = 'unavailable'
        receipt['note'] = 'Browser checks were incomplete: ' + str(error).split('\n')[0][:240]
    receipt['duration_seconds'] = round(time.monotonic() - started, 2)
    return receipt


def _stop_process_tree(process):
    # The helper creates its own browser. Never terminate an existing user
    # browser or identify processes by a generic executable name.
    try:
        import psutil
        parent = psutil.Process(process.pid)
        descendants = parent.children(recursive=True)
        for child in reversed(descendants):
            try:
                child.kill()
            except psutil.Error:
                pass
        try:
            parent.kill()
        except psutil.Error:
            pass
        psutil.wait_procs(descendants, timeout=2)
    except Exception:
        process.kill()


def check_html(content, output_dir=None, *, requirements=None):
    """Return a bounded draft receipt without running generated shell/native code.

    HTML runs only inside the restricted browser. output_dir is an optional
    trusted caller-selected directory for viewport screenshots, not a model tool
    parameter. Even hung document scripts are bounded by the helper watchdog.
    """
    if not isinstance(content, str) or not 100 <= len(content) <= MAX_HTML:
        raise ValueError('Website size must be 100–60000 characters')
    requirements = validate_requirements(requirements)
    receipt = _base(content)
    if requirements is not None:
        receipt['requirements'] = requirements
    request = json.dumps({'content':content,'output_dir':str(output_dir) if output_dir is not None else None,
                          'requirements':requirements})
    try:
        process = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), '--worker'],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   text=True, encoding='utf-8',
                                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        try:
            stdout, _ = process.communicate(request, timeout=TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            _stop_process_tree(process)
            process.communicate(timeout=3)
            receipt['note'] = f'Browser checks timed out after {TIMEOUT_SECONDS} seconds; the page may contain a blocked or long-running script.'
            return receipt
        if process.returncode != 0 or len(stdout) > 100000:
            receipt['note'] = 'The isolated browser checker did not complete.'
            return receipt
        result = json.loads(stdout)
        if result.get('sha256') != receipt['sha256'] or result.get('status') not in ('passed','issues','unavailable'):
            raise ValueError('Invalid browser receipt')
        if requirements is not None and result.get('requirements') != requirements:
            raise ValueError('Browser receipt requirements do not match the request')
        return result
    except Exception as error:
        receipt['note'] = 'Browser checks could not start: ' + str(error).split('\n')[0][:200]
        return receipt


if __name__ == '__main__' and sys.argv[1:] == ['--worker']:
    payload = json.loads(sys.stdin.read(400000))
    document = payload['content']
    if not isinstance(document, str) or not 100 <= len(document) <= MAX_HTML:
        raise ValueError('Invalid HTML input')
    print(json.dumps(_run_browser(document, payload.get('output_dir'), payload.get('requirements'))))
