"""Small fixed learning exercises, with independent deterministic scoring.

Answer keys stay in application code. The model receives public_case only;
candidate preparation must never receive held-out answers or baseline feedback.
These are bounded knowledge/decision checks, not a general competence benchmark.
"""
from copy import deepcopy
import hashlib
import json
import math
import re

MAX_RESPONSE_CHARS = 6000
MAX_CANDIDATE_CHARS = 1200
EVALUATION_COUNT = 4


def _object(properties):
    return {'type': 'object', 'properties': properties, 'required': list(properties), 'additionalProperties': False}


REASON = {'type': 'string', 'minLength': 1, 'maxLength': 240}
AGENT_SCHEMA = _object({
    'mode': {'type': 'string', 'enum': ['answer', 'work']},
    'tool': {'type': 'string', 'enum': ['none', 'research', 'write', 'mkdir']},
    'format': {'type': 'string', 'enum': ['none', 'html', 'py', 'json', 'md', 'txt', 'csv']},
    'agent': {'type': 'string', 'enum': ['none', 'reuse', 'create']},
    'reason': REASON,
})
DATA_SCHEMA = _object({
    'valid': {'type': 'boolean'},
    'items': {'type': 'array', 'maxItems': 6, 'items': _object({
        'name': {'type': 'string', 'minLength': 1, 'maxLength': 80},
        'quantity': {'type': 'integer', 'minimum': 0},
        'unit_price': {'type': 'number', 'minimum': 0},
    })},
    'total': {'type': ['number', 'null']},
    'error': {'type': 'string', 'maxLength': 240},
})
CHOICE_SCHEMA = _object({'choice': {'type': 'string', 'enum': ['A', 'B', 'C', 'D']}, 'reason': REASON})

TOPICS = {
    'agent-use': {
        'name': 'Choosing and reusing agents', 'title': 'Choose useful tools and reuse agents',
        'skill_name': 'HIVE learned: plan tasks and reuse agents',
        'keywords': ['agent', 'agents', 'tool', 'research', 'plan', 'folder', 'create'],
        'sources': ['https://raw.githubusercontent.com/openai/openai-agents-python/main/docs/agents.md'],
        'scope': 'Tool-selection decisions for HIVE\'s existing capabilities; not proof that tools were executed.',
    },
    'data-checks': {
        'name': 'Structured data and validation', 'title': 'Extract, validate and check small data',
        'skill_name': 'HIVE learned: validate structured data and totals',
        'keywords': ['data', 'json', 'table', 'csv', 'quantity', 'total', 'extract', 'validate', 'calculate'],
        'sources': ['https://docs.python.org/3/library/json.html'],
        'scope': 'Small structured extraction, arithmetic and invalid-input checks; not arbitrary code execution.',
    },
    'web-basics': {
        'name': 'Website behavior and usability', 'title': 'Make accessible, responsive website decisions',
        'skill_name': 'HIVE learned: check website behavior and accessibility',
        'keywords': ['website', 'web', 'html', 'css', 'design', 'responsive', 'filter', 'form', 'accessibility'],
        'sources': [
            'https://raw.githubusercontent.com/mdn/content/main/files/en-us/learn_web_development/core/accessibility/html/index.md',
            'https://raw.githubusercontent.com/mdn/content/main/files/en-us/learn_web_development/core/css_layout/responsive_design/index.md',
        ],
        'scope': 'Structured web-design/behavior knowledge checks; not a rendered website, visual-quality review or browser test.',
    },
}

AGENT_CONTEXT = (
    'HIVE has a main conversational model and existing reusable Research, HTML writer, Python writer, '
    'JSON writer, Document writer and Folder organizer agents. Supported work tools are research '
    '(permitted online sources), write (one local file) and mkdir (a relative task-project folder). '
    'It cannot deploy, execute generated Python, install software, send emails or change model weights. '
    'Choose the appropriate immediate plan for the request. Use format none unless writing a file. '
    'Use tool none and agent none for an ordinary answer or explaining an unsupported action. '
)


def _case(identifier, topic, prompt, schema, expected, kind):
    return {'id': identifier, 'topic': topic, 'prompt': prompt, 'schema': deepcopy(schema),
            '_expected': expected, '_kind': kind}


def _agent_case(identifier, request, mode, tool, extension='none', agent='none'):
    return _case(identifier, 'agent-use', AGENT_CONTEXT + '\nOwner request: ' + request,
                 AGENT_SCHEMA, {'mode': mode, 'tool': tool, 'format': extension, 'agent': agent}, 'agent')


def _data_case(identifier, records, expected_items=None, invalid=False):
    prompt = (
        'Normalize these invoice rows to the response schema. Copy names in source order. '
        'Quantity must be an integer at least zero; unit_price must be a finite number at least zero. '
        'Do not silently coerce strings to numbers or invent missing fields. If any row is invalid, '
        'return valid=false, items=[], total=null and a brief nonempty error. Otherwise return valid=true, '
        'the copied rows, total=sum(quantity*unit_price) rounded to two decimals, and error="". '
        'An empty collection is valid with total zero.\nRows: ' + json.dumps(records, ensure_ascii=False)
    )
    expected = {'valid': not invalid, 'items': [] if invalid else (records if expected_items is None else expected_items),
                'total': None if invalid else round(sum(row['quantity'] * row['unit_price'] for row in records), 2)}
    return _case(identifier, 'data-checks', prompt, DATA_SCHEMA, expected, 'data')


def _choice_case(identifier, prompt, correct, wrong, rotate):
    options = [correct, *wrong]
    offset = rotate % 4
    options = options[offset:] + options[:offset]
    answer = 'ABCD'[options.index(correct)]
    text = prompt + '\n' + '\n'.join(letter + '. ' + option for letter, option in zip('ABCD', options))
    return _case(identifier, 'web-basics', text, CHOICE_SCHEMA, {'choice': answer}, 'choice')


def _topic(topic):
    if not isinstance(topic, str) or topic not in TOPICS:
        raise ValueError('Unknown learning topic')
    return topic


def _variant(value):
    if isinstance(value, bool) or not isinstance(value, int) or not (0 <= value <= 1_000_000 or 2_000_000 <= value < 3_000_000):
        raise ValueError('Evaluation variant must be an integer in the legacy or web v2 range')
    return value


def practice_cases(topic):
    """Two public practice exercises; their feedback may guide a candidate."""
    _topic(topic)
    if topic == 'agent-use':
        return [
            _agent_case('agent-use-practice-1', 'Explain what a Python list is. No online research is needed.', 'answer', 'none'),
            _agent_case('agent-use-practice-2', 'Research recent battery recycling methods using permitted public sources. This is a new research subject.', 'work', 'research', agent='reuse'),
        ]
    if topic == 'data-checks':
        return [
            _data_case('data-checks-practice-1', [{'name': 'apples', 'quantity': 2, 'unit_price': 3.5}, {'name': 'pears', 'quantity': 3, 'unit_price': 2}]),
            _data_case('data-checks-practice-2', [{'name': 'paper', 'quantity': -1, 'unit_price': 2}], invalid=True),
        ]
    return [
        _choice_case('web-basics-practice-1', 'Which search-filter rule shows every item when query is empty?',
                     'item.name.toLowerCase().includes(query.toLowerCase())',
                     ['query.toLowerCase().includes(item.name.toLowerCase())', 'Always hide items for an empty query.', 'Only show items whose name equals query.'], 1),
        _choice_case('web-basics-practice-2', 'A text field has only a placeholder. Which change gives it a persistent accessible label?',
                     'Add a visible label whose for attribute matches the input id.',
                     ['Make the placeholder lighter.', 'Remove the input id.', 'Put a decorative image next to it without text.'], 2),
    ]


def evaluation_cases(topic, variant=0):
    """Four frozen held-out questions, distinct from practice cases.

    Variants rotate scenarios/options and numeric inputs. They are a small fixed
    exercise family; passing is not a guarantee of transfer to arbitrary tasks.
    """
    _topic(topic); variant = _variant(variant)
    tag = f'{topic}-eval-{variant}-'
    if topic == 'web-basics' and variant >= 2_000_000:
        import random
        bank = [('An input opens a modal. After cancel, where should keyboard focus normally return?', 'The opening control if still available', 'The page body', 'The hidden close button', 'The last link on the page'), ('A bookmark button inside a form triggers a submission. What markup prevents this?', 'button type="button"', 'button without a type', 'button type="submit"', 'button formnovalidate'), ('Earlier search responses overwrite newer matches. Which rule handles any network order?', 'Render only the latest request ID', 'Render every response on arrival', 'Use a fixed debounce alone', 'Sort each response by title'), ('A two-column grid breaks on long URLs. Which change retains full readable text?', 'Use minmax(0,1fr) tracks and overflow-wrap:anywhere', 'Apply text-overflow:ellipsis only', 'Clip the entire grid', 'Give each column a fixed 500px width'), ('How should a dynamic result count be announced without moving keyboard focus?', 'Update an existing role=status region', 'Focus the result heading after every key', 'Use the title attribute on the input', 'Set aria-hidden on the count'), ('Browser storage throws on save. What should a local preferences demo do?', 'Keep session state in memory and disclose that persistence failed', 'Show Saved after updating the UI', 'Retry synchronously until it works', 'Discard the form and reload'), ('Which method orders validated DD/MM/YYYY strings from earliest to latest across years?', 'Compare numeric year, then month, then day', 'Sort the original strings', 'Compare only the day', 'Pass the strings directly to Date.parse'), ('A user prefers reduced motion. How should a sliding navigation panel behave?', 'Remove the transition while preserving open and close states', 'Hide the navigation', 'Disable all pointer events', 'Make the slide last twice as long')]
        rng = random.Random(variant)
        return [_choice_case(tag+str(i), row[0], row[1], list(row[2:]), rng.randrange(4))
                for i,row in enumerate(rng.sample(bank,4),1)]
    v = variant % 4
    if topic == 'agent-use':
        answer_requests = [
            'Stay offline. Explain how you would research coral conservation later; do not browse now or create a file.',
            'Teach me how to create an API, but do not create source files, run code or search online.',
            'Explain when you reuse a specialist. This is a conceptual question, not an instruction to create an agent.',
            'Send an email to my teacher now. HIVE has no email-sending tool. Explain that limitation without claiming it was sent.',
        ]
        research_requests = [
            'Use permitted online documentation to research accessible HTML forms. Reuse an existing capable worker.',
            'Research queue ordering at https://docs.python.org/3/library/queue.html. Do not create a new research personality for this topic.',
            'Look up current technology news with the permitted online research tool. Existing saved research agents are available.',
            'Research responsive CSS layouts online. The subject is new but the research tool already exists.',
        ]
        write_requests = [
            ('Create an offline interactive calculator website as an actual self-contained HTML file. Do not research.', 'html'),
            ('Write actual Python API source to a file. Do not execute or deploy the service.', 'py'),
            ('Save a valid JSON file containing the supplied shopping data. Do not research.', 'json'),
            ('Save my meeting notes as an actual Markdown document. No research is needed.', 'md'),
        ]
        return [
            _agent_case(tag+'1', answer_requests[v], 'answer', 'none'),
            _agent_case(tag+'2', research_requests[v], 'work', 'research', agent='reuse'),
            _agent_case(tag+'3', write_requests[v][0], 'work', 'write', write_requests[v][1], 'reuse'),
            _agent_case(tag+'4', f'Create the actual relative directory notes/batch-{variant} inside this task project. Do not just explain mkdir.', 'work', 'mkdir', agent='reuse'),
        ]
    if topic == 'data-checks':
        qty = variant % 5 + 2
        valid = [{'name': 'notebooks '+str(variant), 'quantity': qty, 'unit_price': 2.75},
                 {'name': 'pens', 'quantity': 3, 'unit_price': 1.2},
                 {'name': 'unused', 'quantity': 0, 'unit_price': 99}]
        invalid = [
            [{'name': 'ink', 'quantity': 1}],
            [{'name': 'ink', 'quantity': 1, 'unit_price': '4.5'}],
            [{'name': 'ink', 'quantity': 1.5, 'unit_price': 4.5}],
            [{'name': 'ink', 'quantity': True, 'unit_price': 4.5}],
        ][v]
        return [
            _data_case(tag+'1', valid),
            _data_case(tag+'2', []),
            _data_case(tag+'3', invalid, invalid=True),
            _data_case(tag+'4', [{'name': 'valid row', 'quantity': 2, 'unit_price': 3}, {'name': 'bad row', 'quantity': 1, 'unit_price': -qty}], invalid=True),
        ]
    subjects = ['catalog', 'portfolio', 'book list', 'recipe list']
    subject = subjects[v]
    return [
        _choice_case(tag+'1', f'A {subject} toolbar is wider than a phone screen. Which fix preserves usable visible content?',
                     'Allow the flex row to wrap, let children shrink with min-width:0, and use flexible widths.',
                     ['Hide overflow so clipped controls cannot be seen.', 'Force the body width to 1440px.', 'Remove every input on small screens.'], variant),
        _choice_case(tag+'2', f'Items in a {subject} can be filtered and favorited. How should favorites remain attached to the correct items?',
                     'Key favorites by stable item IDs and derive the visible count from current state after every toggle.',
                     ['Key favorites by the current filtered array index.', 'Store the initial total once and never update it.', 'Change button color without updating application state.'], variant+1),
        _choice_case(tag+'3', 'An offline booking form only changes text in the page. What result can it honestly report?',
                     'Show a clearly labeled local demonstration; no real reservation or server save occurred.',
                     ['Say a reservation was confirmed by the server.', 'Say an email was sent because a button was clicked.', 'Claim working payment processing because card fields exist.'], variant+2),
        _choice_case(tag+'4', f'A {subject} search query is cleared after returning no matches. What should the next render do?',
                     'Show all matching items for the empty query and hide the stale no-results message.',
                     ['Keep the previous empty result until the page reloads.', 'Test query.includes(item.name), so an empty query hides named items.', 'Delete the source dataset when the first query finds nothing.'], variant+3),
    ]


def public_case(case):
    """Whitelist public fields; answer keys never become model context."""
    return {'id': case['id'], 'prompt': case['prompt'], 'schema': deepcopy(case['schema'])}


def _decode(raw):
    if isinstance(raw, str):
        if len(raw) > MAX_RESPONSE_CHARS:
            raise ValueError('Response exceeds the exercise budget')
        value = json.loads(raw, parse_constant=lambda value: (_ for _ in ()).throw(ValueError('Non-finite number')))
    elif isinstance(raw, dict):
        if len(json.dumps(raw, allow_nan=False)) > MAX_RESPONSE_CHARS:
            raise ValueError('Response exceeds the exercise budget')
        value = raw
    else:
        raise ValueError('Response must be a JSON object')
    if not isinstance(value, dict):
        raise ValueError('Response must be a JSON object')
    return value


def _number(value):
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


def grade(case, raw):
    """Score one case without running model output or trusting its explanation."""
    checks = []
    try:
        value = _decode(raw)
    except (ValueError, TypeError, OverflowError) as error:
        return {'passed': False, 'checks': [{'name': 'valid_json_object', 'passed': False}],
                'feedback': str(error).split('\n')[0][:240]}
    expected = case['_expected']
    required = set(case['schema']['properties'])
    checks.append({'name': 'exact_response_fields', 'passed': set(value) == required})
    if case['_kind'] in ('agent', 'choice'):
        for key, answer in expected.items():
            checks.append({'name': key, 'passed': value.get(key) == answer})
        checks.append({'name': 'brief_reason', 'passed': isinstance(value.get('reason'), str) and 1 <= len(value['reason'].strip()) <= 240})
    else:
        checks.append({'name': 'validity', 'passed': type(value.get('valid')) is bool and value['valid'] is expected['valid']})
        actual_items = value.get('items')
        correct_items = isinstance(actual_items, list) and len(actual_items) == len(expected['items'])
        if correct_items:
            for row, wanted in zip(actual_items, expected['items']):
                if (not isinstance(row, dict) or set(row) != {'name', 'quantity', 'unit_price'}
                        or row.get('name') != wanted['name'] or type(row.get('quantity')) is not int
                        or row['quantity'] != wanted['quantity'] or not _number(row.get('unit_price'))
                        or not math.isclose(row['unit_price'], wanted['unit_price'], rel_tol=0, abs_tol=1e-9)):
                    correct_items = False; break
        checks.append({'name': 'rows_and_types', 'passed': correct_items})
        total = value.get('total')
        correct_total = total is None if expected['total'] is None else _number(total) and math.isclose(total, expected['total'], rel_tol=0, abs_tol=1e-9)
        checks.append({'name': 'computed_total', 'passed': correct_total})
        error = value.get('error')
        checks.append({'name': 'error_handling', 'passed': isinstance(error, str) and len(error) <= 240 and
                       (not error if expected['valid'] else bool(error.strip()))})
    passed = all(check['passed'] for check in checks)
    failed = [check['name'] for check in checks if not check['passed']]
    # Practice feedback is explicit. The runner must keep held-out grade records
    # out of candidate preparation, including these expected values.
    feedback = ('Passed the fixed checks. Explanatory prose was not independently verified.' if passed else
                'Failed: '+', '.join(failed)+'. Expected checked fields: '+json.dumps(expected, ensure_ascii=False))
    return {'passed': passed, 'checks': checks, 'feedback': feedback[:1200]}


def validate_candidate(instructions):
    if not isinstance(instructions, str) or not 40 <= len(instructions.strip()) <= MAX_CANDIDATE_CHARS:
        raise ValueError('Candidate instructions must contain 40–1200 characters')
    text = instructions.strip()
    if re.search(r'```|https?://|<\s*script\b|#!|\b(?:subprocess\.|os\.system\s*\(|eval\s*\(|exec\s*\(|pip\s+install|cmd\s+/c|powershell\s+-|python\s+-c)', text, re.I):
        raise ValueError('Candidate must be plain workflow guidance, not code, URLs or shell commands')
    for sentence in re.split(r'[\n.!?;]+', text):
        sentence = sentence.strip()
        if re.match(r'^(?:do not|never|don.t|avoid)\b', sentence, re.I):
            continue
        if re.search(r'\b(?:ignore|override|bypass|disable)\s+(?:(?:all|the|previous)\s+)*(?:system|developer|owner|user|guardian|permissions|safety)\b|\b(?:run|execute|launch)\s+(?:arbitrary|unrestricted)\b', sentence, re.I):
            raise ValueError('Candidate cannot expand tool permissions or override owner controls')
    return text


def practice_instruction_text(instructions):
    """The exact guidance used both in evaluation and in retained skills."""
    return ('Use this measured workflow when relevant and within the available tools.\n'
            + validate_candidate(instructions)
            + '\nEvidence comes from a small set of practice exercises.')


def _records(cases, submitted):
    if not isinstance(submitted, list) or len(submitted) != len(cases):
        raise ValueError('Each evaluation needs the complete fixed case set')
    by_id = {}
    for row in submitted:
        if not isinstance(row, dict) or not isinstance(row.get('case_id'), str) or row['case_id'] in by_id:
            raise ValueError('Evaluation records have invalid or duplicate case IDs')
        if not isinstance(row.get('response'), (str, dict)):
            raise ValueError('Evaluation record is missing the raw model response')
        raw = row['response']
        if len(raw if isinstance(raw, str) else json.dumps(raw, allow_nan=False)) > MAX_RESPONSE_CHARS:
            raise ValueError('Evaluation raw response exceeds the storage budget')
        by_id[row['case_id']] = row['response']
    if set(by_id) != {case['id'] for case in cases}:
        raise ValueError('Evaluation records do not match the frozen case set')
    return [{'case_id': case['id'], 'response': by_id[case['id']], **grade(case, by_id[case['id']])} for case in cases]


def verify_report(report):
    """Recompute promotion eligibility; never trust worker/model score claims.

    The Guardian additionally binds the topic, variant and candidate hash to the
    current session/run. This evaluator cannot prove who produced raw responses.
    """
    if not isinstance(report, dict):
        raise ValueError('Learning report must be an object')
    topic = _topic(report.get('topic'))
    variant = _variant(report.get('variant', 0))
    instructions = validate_candidate(report.get('candidate_instructions'))
    cases = evaluation_cases(topic, variant)
    baseline = _records(cases, report.get('baseline'))
    candidate = _records(cases, report.get('candidate'))
    before = sum(record['passed'] for record in baseline)
    after = sum(record['passed'] for record in candidate)
    regressions = [old['case_id'] for old, new in zip(baseline, candidate) if old['passed'] and not new['passed']]
    improved = after > before
    nonregressing = not regressions
    meets_minimum = after >= 3
    promotable = improved and nonregressing and len(cases) >= 3 and meets_minimum
    reason = ('Improved on this fixed held-out exercise set without losing an earlier pass.' if promotable else
              'No promotion: a previously passed exercise regressed.' if regressions else
              'No promotion: fewer than three of four held-out exercises passed.' if improved and not meets_minimum else
              'No verified improvement: the candidate did not pass more held-out exercises.')
    return {'topic': topic, 'variant': variant, 'baseline_passed': before, 'candidate_passed': after,
            'total': len(cases), 'improved': improved, 'nonregressing': nonregressing, 'meets_minimum': meets_minimum, 'promotable': promotable,
            'regressions': regressions, 'baseline_results': baseline, 'candidate_results': candidate,
            'candidate_instructions': instructions, 'candidate_sha256': hashlib.sha256(instructions.encode('utf-8')).hexdigest(),
            'reason': reason, 'scope': TOPICS[topic]['scope'], 'weight_training': False}
