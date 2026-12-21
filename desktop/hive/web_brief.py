"""Carry explicit owner requirements into generation and independent browser checks.

These conservative rules are a coverage map, not a general language interpreter.
The writer still receives the full request; unsupported features remain for review.
"""
import re

NOUN = r'(?:people|persons?|students?|attendees?|volunteers?|members?|participants?|items?|books?|products?|plants?|projects?|entries|rows|tasks?)'
QUALIFIERS = r'(?:[ -]+(?:fictional|demo|sample|example|different|unique|distinct|registered|test|named|real)){0,3}'
COUNT_PATTERN = r'\b(\d{1,5})' + QUALIFIERS + r'[ -]+' + NOUN + r'\b'


def coverage_gaps(goal, requirements):
    if requirements['kind'] != 'general' and requirements['count'] is None and re.search(COUNT_PATTERN, str(goal).lower()):
        return ['Requested record count is ambiguous or outside the 1–200 item check limit; exact completeness is unverified.']
    return []


def apply_coverage(report, goal, requirements):
    gaps = coverage_gaps(goal, requirements)
    if gaps and report['status'] != 'unavailable':
        return {**report, 'status':'issues', 'issues':report.get('issues', [])+gaps,
                'feature_checks':report.get('feature_checks', [])+[
                    {'name':'requirement_coverage','viewport':'all','status':'issues','detail':gap} for gap in gaps]}
    from .site_plan import grade
    from .experience import verify
    return grade(verify(report,requirements),requirements)


def derive_requirements(goal):
    text = str(goal).lower()
    # Exclude simple negative clauses from feature detection, without discarding
    # the original request from the writer's context.
    positive = re.sub(r'\b(?:no|without|do not|don.t)\s+[^;.\n]+', '', text)
    checklist = bool(re.search(r'\b(?:attend[ae]nce|check[ -]*lists?|roll\s*call|check[ -]?in)\b', positive))
    collection = checklist or bool(re.search(r'\b(?:catalog(?:ue)?|collection|directory|roster|portfolio|list)\b', positive))
    counts = {int(n) for n in re.findall(COUNT_PATTERN, positive)}
    counts.update(int(n) for n in re.findall(r'\b(?:check\s*list|roster|list|catalog(?:ue)?)\s+(?:of|for|with)\s+(\d{1,5})\b', positive))
    count = next(iter(counts)) if len(counts) == 1 else None
    if count is not None:
        collection = True
    # Bigger/ambiguous requests are still passed intact to generation; a bounded
    # checker must not silently replace the requested amount with its own limit.
    from .site_plan import layout
    plan=layout(goal)
    if plan and plan['market']:count=None;collection=checklist=False
    from .experience import contract
    experience=contract(positive,'collection' if collection and not checklist else 'checklist' if checklist else 'general',bool(plan and plan['market']))
    return {**({'experience':experience} if experience else {}),**({'layout':plan} if plan else {}),'kind': 'checklist' if checklist else 'collection' if collection else 'general',
            'count': count if count is not None and 1 <= count <= 200 else None,
            'search': bool(re.search(r'\bsearch(?:able|ing)?\b', positive)),
            'bulk': checklist and bool(re.search(r'\b(?:mark|select|check)\s+(?:them\s+)?all\b|\ball[ /-](?:present|checked)\b', positive)),
            'reset': bool(re.search(r'\breset\b|\bclear\s+all\b', positive)),
            'motion': bool(re.search(r'\b(?:animations?|animated|motion|transitions?)\b', positive))}


def verification_guidance(requirements):
    """Fixed DOM conventions let HIVE observe real behavior, not author test code."""
    kind = requirements['kind']
    from .site_plan import guidance
    lines = [guidance(requirements['layout'])] if requirements.get('layout') else []
    if kind != 'general':
        count = requirements['count']
        lines.append('Create exactly ' + str(count) + ' distinct records, all initially visible.' if count else
                     'Render every requested record, all initially visible.')
        lines.append('Each rendered record root uses data-hive-item, stable unique data-hive-id, and data-hive-name containing its display name. Use one compact data array and render function. Generate demo records with Array.from only when names were not supplied; label demo data.')
        if kind == 'checklist':
            lines.append('Each row contains one labeled native checkbox. Store checked state by stable ID outside rendering. Start unchecked unless the owner specifies otherwise. Show numeric-only counters in data-hive-count="checked", data-hive-count="total" and data-hive-count="remaining" elements. Count the WHOLE roster, not filtered rows. Remaining equals total minus checked.')
        if requirements['search']:
            lines.append('Use data-hive-search on the labeled input. Filter case-insensitively by data-hive-name. Empty query shows all. Use data-hive-empty for the visible no-results message. Clearing search must preserve every selection and restore all rows.')
        if requirements['bulk']:
            lines.append('Use data-hive-action="all" on the Mark all present button; update every record including hidden rows, then render correct totals.')
        if requirements['reset']:
            lines.append('Use data-hive-action="reset" on Reset; clear selections and search, restore all rows and initial counts without dialogs.')
    if requirements['motion']:
        lines.append('Include purposeful, noticeable entrance motion plus short checkbox/state and hover/focus feedback. Use transform/opacity and a bounded stagger (all records visible within 600ms). Respect prefers-reduced-motion by disabling nonessential animations/transitions; never keep content invisible waiting for animation.')
    from .experience import guide
    lines.append(guide(requirements))
    return '\n'.join(lines)
