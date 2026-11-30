"""Website-owned feature explanations, staged explicitly before release publication."""
from copy import deepcopy
import json
from pathlib import Path
import re

import release_catalog as catalog

RELATIVE_PATH = Path('data/feature-faq.json')
SCREENSHOT_PATH = re.compile(r'assets/(?:[A-Za-z0-9][A-Za-z0-9._-]*/)*[A-Za-z0-9][A-Za-z0-9._-]*\.(?:png|jpg|jpeg|webp|gif|avif)')


def validate_screenshots(screenshots, root=None):
    """Keep images outside answer HTML, with local raster assets and plain text."""
    catalog.require(isinstance(screenshots, list), 'FAQ screenshots must be an array')
    for shot in screenshots:
        required = {'src', 'alt', 'caption', 'width', 'height'}
        catalog.require(isinstance(shot, dict) and set(shot) in (required, required | {'font', 'role'}),
                        'FAQ screenshot needs src, alt, caption, width and height')
        if 'font' in shot:
            catalog.require(shot['font'] in ('onion', 'green-onion', 'red-onion')
                            and shot['role'] in ('dialogue', 'menu', 'battle'),
                            'FAQ font screenshot needs a supported font and text role')
        catalog.require(isinstance(shot['src'], str) and SCREENSHOT_PATH.fullmatch(shot['src']),
                        'FAQ screenshot must use a normalized local assets image path')
        catalog.require(catalog.text(shot['alt']) and catalog.text(shot['caption']),
                        'FAQ screenshot needs nonempty alt text and caption')
        catalog.require(all(type(shot[key]) is int and shot[key] > 0 for key in ('width', 'height')),
                        'FAQ screenshot dimensions must be positive integers')
        if root is not None:
            assets = (Path(root) / 'assets').resolve()
            path = (Path(root) / shot['src']).resolve()
            catalog.require(path.is_relative_to(assets) and path.is_file(),
                            'FAQ screenshot asset is missing or outside assets: ' + shot['src'])
    return screenshots


def validate_document(data):
    catalog.require(isinstance(data, dict) and data.get('schemaVersion') == 1
                    and isinstance(data.get('releases'), list), 'Unsupported website FAQ document')
    versions = []
    for release in data['releases']:
        catalog.require(isinstance(release, dict), 'Invalid website FAQ release entry')
        version = release.get('version')
        catalog.require(isinstance(version, str) and catalog.VERSION.fullmatch(version),
                        'Invalid website FAQ release version')
        versions.append(version)
        answers = release.get('faq')
        catalog.require(isinstance(answers, list)
                        and all(isinstance(answer, dict) for answer in answers),
                        'Website FAQ must be an array of explanations')
        catalog.identifiers([answer.get('id') for answer in answers], 'Website FAQ anchors')
        for answer in answers:
            catalog.require(answer.get('section') in catalog.SECTIONS
                            and catalog.text(answer.get('question')), 'Incomplete website FAQ question')
            catalog.require(isinstance(answer.get('answerHtml'), str), 'Website FAQ answerHtml is missing')
            catalog.AnswerHTML(answer['answerHtml'])
            if 'screenshots' in answer:
                validate_screenshots(answer['screenshots'])
            # Shared fixes can ship in every build without a selectable feature ID.
            catalog.identifiers(answer.get('features'), 'Website FAQ features')
    catalog.require(len(versions) == len(set(versions)), 'Duplicate website FAQ release version')
    return data


def load(root):
    path = Path(root) / RELATIVE_PATH
    if not path.is_file():
        return {'schemaVersion': 1, 'releases': []}
    return validate_document(json.loads(path.read_text(encoding='utf-8')))


def apply(releases, root):
    """Return releases with chosen website revisions; never import release prose."""
    versions = {record['version']: record for record in load(root)['releases']}
    result = []
    for release in releases:
        if release.get('schemaVersion') != 2:
            continue
        catalog.validate_catalog(release)
        version = release['version']
        if version not in versions:
            continue
        record = deepcopy(release)
        record['faq'] = deepcopy(versions[version]['faq'])
        catalog.validate_catalog(record)
        result.append(record)
    return result


def proposed_document(record, current):
    """Carry reviewed choices forward and report source proposals separately."""
    catalog.validate_catalog(record)
    validate_document(current)
    target = next((row for row in current['releases'] if row['version'] == record['version']), None)
    prior = [row for row in current['releases']
             if tuple(map(int, row['version'].split('.'))) < tuple(map(int, record['version'].split('.')))]
    previous = max(prior, key=lambda row: tuple(map(int, row['version'].split('.')))) if prior else None
    baseline = target or previous
    available = {feature['id'] for feature in record['features']}
    answers = deepcopy(baseline['faq'] if baseline else record['faq'])
    retired = []
    if target is None:
        # A new revision can only refer to features in its release. Never alter
        # an existing revision, including its deliberate deletions or mappings.
        for answer in answers:
            removed = [feature for feature in answer['features'] if feature not in available]
            if removed:
                retired.append({'id': answer['id'], 'features': removed})
                answer['features'] = [feature for feature in answer['features'] if feature in available]
    chosen = {answer['id']: answer for answer in answers}
    proposals = [deepcopy(answer) for answer in record['faq']
                 if baseline is None or chosen.get(answer['id']) != answer]
    candidate = deepcopy(record)
    candidate['faq'] = answers
    catalog.validate_catalog(candidate)
    updated = deepcopy(current)
    if target is None:
        updated['releases'].append({'version': record['version'], 'faq': answers})
    validate_document(updated)
    return updated, {'version': record['version'],
                     'added': [answer['id'] for answer in proposals if baseline is None or answer['id'] not in chosen],
                     'suggestions': [answer['id'] for answer in proposals if baseline is not None and answer['id'] in chosen],
                     'proposals': proposals, 'retiredReferences': retired}


def prepare(record, root):
    """Explicitly add a review draft in the website checkout; performs no publication."""
    from update_release import atomic_write
    path = Path(root) / RELATIVE_PATH
    current = load(root) if path.exists() else {'schemaVersion': 1, 'releases': []}
    updated, report = proposed_document(record, current)
    if updated != current or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(path, json.dumps(updated, ensure_ascii=False, indent=2) + '\n')
    return report
