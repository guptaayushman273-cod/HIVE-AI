"""Bounded invoice-row validation and exact decimal arithmetic."""
from decimal import Decimal, ROUND_HALF_UP, localcontext
import json
import re

FIELDS = {'name', 'quantity', 'unit_price'}
MAX_ROWS = 100
MAX_TOTAL = Decimal('1000000000000')


def invalid(message):
    return {'valid': False, 'items': [], 'total': None, 'error': message}


def validate_rows(rows):
    if not isinstance(rows, list) or len(rows) > MAX_ROWS:
        return invalid('Provide a JSON array with at most 100 rows.')
    total = Decimal(0)
    for number, row in enumerate(rows, 1):
        if not isinstance(row, dict) or set(row) != FIELDS:
            return invalid(f'Row {number} needs exactly name, quantity and unit_price.')
        if not isinstance(row['name'], str) or not 1 <= len(row['name'].strip()) <= 80:
            return invalid(f'Row {number} needs a name containing 1–80 characters.')
        quantity, price = row['quantity'], row['unit_price']
        if type(quantity) is not int or not 0 <= quantity <= 1_000_000_000:
            return invalid(f'Row {number} quantity must be a nonnegative integer within one billion.')
        if type(price) not in (int, float, Decimal):
            return invalid(f'Row {number} unit_price must be a finite nonnegative number. Numeric strings are rejected.')
        decimal_price = Decimal(str(price))
        if not decimal_price.is_finite() or not 0 <= decimal_price <= MAX_TOTAL:
            return invalid(f'Row {number} unit_price must be a finite nonnegative number within one trillion.')
        if decimal_price.as_tuple().exponent < -12:
            return invalid(f'Row {number} unit_price supports up to 12 decimal places.')
        with localcontext() as context:
            context.prec = 40
            total += Decimal(quantity) * decimal_price
        if total > MAX_TOTAL:
            return invalid('The total exceeds the supported limit of one trillion.')
    total = total.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    normalized = [{**row, 'unit_price':float(row['unit_price']) if isinstance(row['unit_price'],Decimal) else row['unit_price']} for row in rows]
    return {'valid': True, 'items': normalized, 'total': float(total), 'error': ''}


def _unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON field '+key)
        result[key] = value
    return result


def check_request(goal):
    """Recognize only an explicit single-purpose request followed by JSON."""
    text = str(goal).strip()
    start = text.find('[')
    if start < 0:
        return None
    prefix = text[:start].strip()
    prefix = re.sub(r'```(?:json)?\s*$', '', prefix, flags=re.I).strip()
    if len(prefix) > 240 or not re.match(r'^(?:please\s+)?(?:check|validate|verify|calculate|compute|total)\b', prefix, re.I):
        return None
    if not re.search(r'\b(?:invoice|rows?|data|json|totals?|items?)\b', prefix, re.I):
        return None
    allowed_words = set('please check validate verify calculate compute total totals these the my this following all invoice invoices rows row data items item json and of for hive verification'.split())
    if not re.fullmatch(r'[A-Za-z\s:,.?!-]+', prefix) or set(re.findall(r'[a-z]+', prefix.lower())) - allowed_words:
        return None
    # Such a request may also ask to save/research/transform something. Let the
    # general planner handle the whole task rather than silently doing one part.
    if re.search(r'\b(?:then|afterwards|save|write|create|export|research|search|online|send|convert|sort|group|tax|discount|average)\b', prefix, re.I):
        return None
    raw = re.sub(r'\s*```\s*$', '', text[start:]).strip()
    if not raw.endswith(']'):
        return None
    try:
        rows = json.loads(raw, object_pairs_hook=_unique_fields, parse_float=Decimal,
                          parse_constant=lambda token: (_ for _ in ()).throw(ValueError('Non-finite JSON number '+token)))
    except (ValueError, RecursionError) as error:
        result = invalid('Invalid JSON. '+str(error).split('\n')[0][:180])
    else:
        result = validate_rows(rows)
    return {**result, 'method': 'Validated every row and summed quantity × unit_price using decimal arithmetic.',
            'rounding': 'The final sum is rounded to two decimal places, with halves rounded up.'}


def render(receipt):
    if not receipt['valid']:
        return 'Data check failed. '+receipt['error']+'\n\nCorrect the input and send it again. The total is unavailable because validation failed.'
    return (f"Data check passed for {len(receipt['items'])} row(s).\n\nThe total is {receipt['total']:.2f}.\n\n"
            +receipt['method']+' '+receipt['rounding'])
