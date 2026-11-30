"""Link explicitly selected highlight phrases to available website FAQ answers."""
from html import escape
import json
from pathlib import Path
import re

import release_catalog as catalog


def get_links(presentation):
    """Validate optional website-owned phrase-to-answer mappings."""
    catalog.require(isinstance(presentation, dict), 'Presentation must be an object')
    links = presentation.get('faqLinks', {})
    catalog.require(isinstance(links, dict), 'Presentation faqLinks must be an object')
    for phrase, target in links.items():
        catalog.require(catalog.text(phrase), 'Highlight link phrases must be nonempty plain text')
        catalog.require(isinstance(target, str) and catalog.IDENTIFIER.fullmatch(target),
                        'Highlight link targets must be FAQ identifiers')
    return dict(links)


def load_links(root, version):
    """Use mappings for exactly this release, without importing future copy."""
    catalog.require(isinstance(version, str) and catalog.VERSION.fullmatch(version),
                    'Invalid highlight release version')
    path = Path(root) / 'data/release-presentations' / f'v{version}.json'
    if not path.is_file():
        return {}
    presentation = json.loads(path.read_text(encoding='utf-8'))
    catalog.require(isinstance(presentation, dict) and presentation.get('version') == version,
                    'Highlight presentation version does not match its filename')
    return get_links(presentation)


def render_text(text, links, faq_ids):
    """Escape prose and link whole authored phrases only when their answer exists."""
    catalog.require(isinstance(text, str), 'Highlight text must be plain text')
    links = get_links({'faqLinks': links})
    available = {phrase: target for phrase, target in links.items() if target in faq_ids}
    if not available:
        return escape(text)
    phrases = sorted(available, key=len, reverse=True)
    pattern = re.compile(r'(?<!\w)(?:' + '|'.join(re.escape(phrase) for phrase in phrases) + r')(?!\w)')
    output = []
    end = 0
    for match in pattern.finditer(text):
        phrase = match.group()
        output.append(escape(text[end:match.start()]))
        output.append(f'<a href="#{available[phrase]}">{escape(phrase)}</a>')
        end = match.end()
    output.append(escape(text[end:]))
    return ''.join(output)
