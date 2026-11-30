"""Preview one website FAQ revision without preparing or changing a release."""
import argparse
from html import escape
import json
from pathlib import Path
import shutil
import tempfile

import build_site
import release_catalog
import update_release
import website_faq
import website_highlights


SOURCE_FILES = ('index.html', '404.html', 'theme.css', 'homepage.css', 'theme.js',
                'gallery-data.js', 'homepage.js', '.nojekyll', 'data', 'downloads', 'assets')
PRESENTATION_SCRIPT = '''<script>
(() => {
  const selectors = Array.from(document.querySelectorAll("[data-presentation-edition-select]"));
  function chooseEdition(selector) {
    const option = selector.selectedOptions[0];
    selectors.forEach(other => { other.value = option.value; });
    document.getElementById("edition-description").textContent = option.dataset.description;
    document.getElementById("download").setAttribute("aria-label",
      `Download ${option.textContent} v${selector.dataset.version}`);
  }
  selectors.forEach(selector => selector.addEventListener("change", () => chooseEdition(selector)));
  chooseEdition(selectors[0]);
})();
</script>'''


def render_highlights(notes, links=None, faq_ids=()):
    """Render authored notes and groups with optional links to selected answers."""
    links = links or {}
    release_catalog.require(isinstance(notes, list) and bool(notes),
                            'Presentation needs nonempty highlights')
    rows = []
    for note in notes:
        if isinstance(note, dict):
            release_catalog.require(set(note) == {'text', 'items'}
                                    and release_catalog.text(note['text'])
                                    and isinstance(note['items'], list) and bool(note['items'])
                                    and all(release_catalog.text(item) for item in note['items']),
                                    'Highlight groups need plain text and nonempty plain-text items')
            children = ''.join(f'<li>{website_highlights.render_text(item, links, faq_ids)}</li>'
                               for item in note['items'])
            content = website_highlights.render_text(note['text'], links, faq_ids) + f'<ul>{children}</ul>'
        else:
            release_catalog.require(release_catalog.text(note),
                                    'Presentation needs nonempty plain-text highlights')
            content = website_highlights.render_text(note, links, faq_ids)
        rows.append(f'<li>{content}</li>')
    return ''.join(rows)


def presentation_page(source, root, version, presentation, *, faq_ids=()):
    """Show authored plans without borrowing an older package's download facts."""
    release_catalog.require(isinstance(presentation, dict)
                            and set(presentation) in ({'version', 'highlights'}, {'version', 'highlights', 'faqLinks'})
                            and presentation['version'] == version,
                            'Presentation needs matching version, highlights and optional FAQ links')
    items = render_highlights(presentation['highlights'], website_highlights.get_links(presentation), faq_ids)
    manifest = json.loads((root / 'downloads/releases.json').read_text(encoding='utf-8'))
    releases = manifest.get('releases', [])
    release_catalog.require(bool(releases) and releases[0].get('schemaVersion') == 2,
                            'Presentation needs the current two-edition release descriptions')
    current = releases[0]
    editions = current.get('editions', [])
    release_catalog.require(len(editions) == 2 and all(isinstance(edition, dict) for edition in editions)
                            and {edition.get('id') for edition in editions} == set(release_catalog.EDITION_NAMES)
                            and current.get('defaultEdition') in release_catalog.EDITION_NAMES,
                            'Presentation needs both published editions and a default')
    for edition in editions:
        release_catalog.require(edition.get('name') == release_catalog.EDITION_NAMES[edition['id']]
                                and release_catalog.text(edition.get('description')),
                                'Presentation needs published edition names and descriptions')

    def picker(identifier):
        options = ''.join(
            f'<option value="{edition["id"]}" data-description="{escape(edition["description"], quote=True)}"'
            + (' selected' if edition['id'] == current['defaultEdition'] else '')
            + f'>{escape(edition["name"])}</option>' for edition in editions)
        return (f'<div class="edition-picker"><label for="{identifier}">Edition</label>'
                f'<select id="{identifier}" data-presentation-edition-select data-version="{version}">'
                f'{options}</select></div>')

    edition = next(row for row in editions if row['id'] == current['defaultEdition'])
    hero = (picker('hero-edition')
            + f'<button id="download" type="button" class="button button-gold" disabled aria-disabled="true" '
            + f'aria-label="Download {escape(edition["name"])} v{version}">Download v{version}</button>')
    card = f'''          <h2 id="patch-title">Download &amp; installation</h2>
          <article class="release-download" aria-labelledby="release-title">
            <div class="release-heading">
              <h3 id="release-title">Latest patch <span class="release-version">v{version}</span></h3>
              {picker('release-edition')}
              <p id="edition-description">{escape(edition['description'])}</p>
            </div>
            <details id="release-notes" class="release-notes" open><summary>What’s new in v{version}?</summary><ul>{items}</ul></details>
          </article>
'''
    install = (f'<button type="button" class="button button-outline" disabled aria-disabled="true">'
               f'Download v{version}</button>')
    for start, end, content, indent in (
        (update_release.HERO_START, update_release.HERO_END, hero, 12),
        (update_release.START, update_release.END, card, 10),
        (update_release.INSTALL_START, update_release.INSTALL_END, install, 16),
    ):
        source = update_release.replace_block(source, start, end, content, indent)
    release_catalog.require('</body>' in source, 'Website page needs a closing body element')
    return source.replace('</body>', PRESENTATION_SCRIPT + '\n</body>', 1)


def draft_page(root, version, presentation=None):
    """Render selected FAQ copy, optionally with authored release presentation."""
    release_catalog.require(isinstance(version, str) and release_catalog.VERSION.fullmatch(version),
                            'Invalid FAQ preview version')
    revisions = website_faq.load(root)['releases']
    selected = next((row for row in revisions if row['version'] == version), None)
    release_catalog.require(selected is not None, 'Website FAQ revision not found: v' + version)
    answers = [{**answer, 'since': None} for answer in selected['faq']]
    source = (root / 'index.html').read_text(encoding='utf-8')
    source = update_release.replace_block(
        source, update_release.FAQ_START, update_release.FAQ_END,
        update_release.render_faq_answers(answers, root=root), 8)
    source = update_release.replace_block(
        source, update_release.FAQ_NAV_START, update_release.FAQ_NAV_END,
        update_release.render_faq_navigation(answers), 14)
    release_catalog.require('</head>' in source and '<body>' in source,
                            'Website page needs head and body elements')
    source = source.replace('</head>', '  <meta name="robots" content="noindex">\n</head>', 1)
    return (presentation_page(source, root, version, presentation,
                              faq_ids={answer['id'] for answer in answers})
            if presentation is not None else source)


def preview(version, output, root=build_site.ROOT, *, presentation=None):
    root, output = Path(root).resolve(), Path(output).resolve()
    protected = (root, *(root / name for name in ('assets', 'data', 'downloads', 'tools')))
    release_catalog.require(output != root and not root.is_relative_to(output)
                            and all(not output.is_relative_to(path) for path in protected[1:]),
                            'Choose an isolated FAQ preview directory outside website source assets')
    release_catalog.require(not output.exists() or (output.is_dir()
                            and (not any(output.iterdir()) or (output / '.dqm-site-build').is_file())),
                            'Choose an empty directory or a previous homepage build for the FAQ preview')
    copy = json.loads(Path(presentation).read_text(encoding='utf-8')) if presentation is not None else None
    html = draft_page(root, version, copy)
    with tempfile.TemporaryDirectory(prefix='dqm-faq-preview-') as directory:
        staging = Path(directory)
        for name in SOURCE_FILES:
            source = root / name
            if source.is_dir():
                shutil.copytree(source, staging / name)
            else:
                shutil.copyfile(source, staging / name)
        (staging / 'index.html').write_text(html, encoding='utf-8')
        build_site.build(output, root=staging)
    print(f'FAQ preview built in {output}')
    print(f'Preview locally with: python -m http.server 4174 --bind 127.0.0.1 --directory "{output}"')
    print('Open http://127.0.0.1:4174/')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--presentation', type=Path,
                        help='Local JSON with matching version and authored highlights; disables downloads')
    args = parser.parse_args()
    preview(args.version, args.output, presentation=args.presentation)
