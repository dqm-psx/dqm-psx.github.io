"""A future FAQ can be reviewed without creating or advertising a release."""
from copy import deepcopy
from html.parser import HTMLParser
import json
from pathlib import Path
import tempfile
import unittest

import preview_faq
import update_release


class FAQPreviewTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / 'source'
        self.output = Path(temporary.name) / 'preview'
        self.root.mkdir()
        for name in ('data', 'downloads', 'assets/faq'):
            (self.root / name).mkdir(parents=True)
        old = [self.answer('quality-of-life-features', 'quality-of-life'),
               self.answer('movement-settings', 'quality-of-life'),
               self.answer('greattree-arena', 'additional-content'),
               self.answer('traveling-colosseum', 'restored-content')]
        new = deepcopy(old)
        new[0]['answerHtml'] = '<p>Future battle controls.</p>'
        new += [self.answer('font-choice', 'fonts'), self.answer('hidden-gate', 'restored-content')]
        new[-2]['screenshots'] = [{'src': 'assets/faq/font.png', 'alt': 'Font comparison',
                                   'caption': 'Example lettering', 'width': 320, 'height': 240}]
        self.document = {'schemaVersion': 1, 'releases': [
            {'version': '1.0.74', 'faq': old}, {'version': '1.0.75', 'faq': new}]}
        (self.root / 'data/feature-faq.json').write_text(json.dumps(self.document))
        (self.root / 'data/screenshots.json').write_text('{"screenshots": []}')
        (self.root / 'assets/faq/font.png').write_bytes(b'image fixture')
        (self.root / 'downloads/current.zip').write_bytes(b'published package fixture')
        self.editions = [
            {'id': 'enhanced', 'name': 'Enhanced', 'description': 'English with additional features.'},
            {'id': 'translation-only', 'name': 'Translation only', 'description': 'English and bug fixes.'},
        ]
        (self.root / 'downloads/releases.json').write_text(json.dumps({'schemaVersion': 1, 'releases': [{
            'schemaVersion': 2, 'version': '1.0.74', 'defaultEdition': 'enhanced', 'editions': self.editions,
        }]}))
        for name in ('theme.css', 'homepage.css', 'theme.js', 'gallery-data.js', 'homepage.js', '.nojekyll'):
            (self.root / name).write_text('')
        self.current = (update_release.HERO_START
                        + '<a href="downloads/current.zip">Download v1.0.74</a>'
                        + update_release.HERO_END + update_release.START
                        + '<select data-edition-select data-version="1.0.74"></select>'
                        + '<p>Reviewed v1.0.74 release notes.</p>'
                        + '<details><summary>Verify the ZIP download</summary>'
                        + '<p>SHA-256 · 123 bytes</p><code>published-checksum</code></details>'
                        + update_release.END + update_release.INSTALL_START
                        + '<a href="downloads/current.zip">Download</a>' + update_release.INSTALL_END)
        html = ('<!doctype html>\n<html><head>\n'
                '  <script src="theme.js"></script>\n'
                '  <link rel="stylesheet" href="theme.css">\n'
                '  <link rel="stylesheet" href="homepage.css">\n'
                '  <script src="gallery-data.js" defer></script>\n'
                '  <script src="homepage.js" defer></script>\n'
                '</head><body>' + self.current + '\n'
                + update_release.FAQ_NAV_START + '\n'
                + update_release.render_faq_navigation(old) + update_release.FAQ_NAV_END + '\n'
                + update_release.FAQ_START + '\n'
                + update_release.render_faq_answers(old, root=self.root) + update_release.FAQ_END
                + '\n</body></html>')
        (self.root / 'index.html').write_text(html, encoding='utf-8')
        (self.root / '404.html').write_text('<html><head><script src="/theme.js"></script></head>'
                                          '<body><a href="/index.html">Home</a></body></html>')

    @staticmethod
    def answer(identifier, section):
        return {'id': identifier, 'section': section, 'question': identifier + '?',
                'answerHtml': '<p>Established explanation.</p>', 'features': []}

    def test_faq_only_build_preserves_source_downloads_and_ordinary_collapsed_answers(self):
        before = {path.relative_to(self.root): path.read_bytes()
                  for path in self.root.rglob('*') if path.is_file()}
        preview_faq.preview('1.0.75', self.output, self.root)
        html = (self.output / 'index.html').read_text(encoding='utf-8')
        self.assertNotIn('Draft FAQ preview', html)
        self.assertNotIn('faq-draft', html)
        self.assertIn('<meta name="robots" content="noindex">', html)
        self.assertIn(self.current, html)
        self.assertNotIn('Download v1.0.75', html)
        self.assertNotIn('Available since', html)
        for anchor in ('faq-quality', 'faq-fonts'):
            self.assertIn(f'href="#{anchor}"', html)
        for anchor in ('quality-of-life-features', 'font-choice', 'hidden-gate',
                       'movement-settings', 'greattree-arena', 'traveling-colosseum'):
            self.assertIn(f'<details id="{anchor}">', html)
        self.assertLess(html.index('id="faq-quality"'), html.index('id="faq-fonts"'))
        self.assertLess(html.index('id="faq-fonts"'), html.index('id="faq-additions"'))
        self.assertEqual((self.output / 'assets/faq/font.png').read_bytes(), b'image fixture')
        self.assertEqual((self.output / 'downloads/current.zip').read_bytes(), b'published package fixture')
        self.assertEqual(before, {path.relative_to(self.root): path.read_bytes()
                                  for path in self.root.rglob('*') if path.is_file()})

    def test_planned_presentation_has_consistent_labels_notes_and_no_package_facts(self):
        copy = {'version': '1.0.75', 'highlights': [
            'Battle controls.', 'Fonts.', 'GreatLog arena.', 'Shared Survival records.',
            'Hidden Gate.', 'Traveling Colosseum teams.',
        ]}
        presentation = self.root.parent / 'presentation.json'
        presentation.write_text(json.dumps(copy))
        before = {path.relative_to(self.root): path.read_bytes()
                  for path in self.root.rglob('*') if path.is_file()}
        preview_faq.preview('1.0.75', self.output, self.root, presentation=presentation)
        html = (self.output / 'index.html').read_text(encoding='utf-8')
        for text in ('Download v1.0.75', 'Latest patch <span class="release-version">v1.0.75',
                     'What’s new in v1.0.75?'):
            self.assertIn(text, html)
        for text in ('Draft FAQ preview', 'faq-draft', 'v1.0.74', 'downloads/current.zip',
                     'Verify the ZIP', 'SHA-256', 'published-checksum', 'data-bytes',
                     'data-sha256', 'data-href', 'data-edition-select', 'data-edition-download',
                     'View release on GitHub', ' MB'):
            self.assertNotIn(text, html)
        notes = html.split('<details id="release-notes"', 1)[1].split('</details>', 1)[0]
        self.assertEqual(notes.count('<li>'), 6)
        for note in copy['highlights']:
            self.assertIn('<li>' + note + '</li>', notes)
        self.assertIn('class="release-notes" open>', html)
        self.assertIn('<meta name="robots" content="noindex">', html)

        class Elements(HTMLParser):
            def __init__(self):
                super().__init__()
                self.buttons, self.selects, self.options = [], [], []

            def handle_starttag(self, tag, attrs):
                target = {'button': self.buttons, 'select': self.selects, 'option': self.options}.get(tag)
                if target is not None:
                    target.append(dict(attrs))

        elements = Elements()
        elements.feed(html)
        self.assertEqual(len(elements.buttons), 2)
        for button in elements.buttons:
            self.assertIn('disabled', button)
            self.assertEqual(button['aria-disabled'], 'true')
            self.assertNotIn('href', button)
        self.assertEqual(len(elements.selects), 2)
        for selector in elements.selects:
            self.assertIn('data-presentation-edition-select', selector)
            self.assertEqual(selector['data-version'], '1.0.75')
        self.assertEqual([option['data-description'] for option in elements.options],
                         [edition['description'] for edition in self.editions] * 2)
        self.assertEqual(before, {path.relative_to(self.root): path.read_bytes()
                                  for path in self.root.rglob('*') if path.is_file()})

    def test_grouped_highlights_preserve_hierarchy_and_escape_all_authored_text(self):
        copy = {'version': '1.0.75', 'highlights': [
            'Standalone & unchanged.',
            {'text': 'Quality <of> life:', 'items': ['L1 & R1.', '<script>not markup</script>']},
        ]}
        html = preview_faq.draft_page(self.root, '1.0.75', copy)
        self.assertIn('<ul><li>Standalone &amp; unchanged.</li>'
                      '<li>Quality &lt;of&gt; life:<ul><li>L1 &amp; R1.</li>'
                      '<li>&lt;script&gt;not markup&lt;/script&gt;</li></ul></li></ul>', html)

    def test_grouped_highlights_link_selected_faq_without_requiring_omitted_answers(self):
        copy = {'version': '1.0.75', 'highlights': [
            'Hidden Gate: explore.',
            {'text': 'Fonts & settings:', 'items': ['Hidden Gate & omitted feature.']},
            'Unrelated note.',
        ], 'faqLinks': {'Hidden Gate': 'hidden-gate', 'Fonts & settings': 'font-choice',
                        'omitted feature': 'omitted-answer'}}
        html = preview_faq.draft_page(self.root, '1.0.75', copy)
        notes = html.split('<details id="release-notes"', 1)[1].split('</details>', 1)[0]
        self.assertEqual(notes.count('<a href="#hidden-gate">Hidden Gate</a>'), 2)
        self.assertIn('<a href="#font-choice">Fonts &amp; settings</a>', notes)
        self.assertIn(' &amp; omitted feature.', notes)
        self.assertNotIn('href="#omitted-answer"', notes)
        self.assertIn('<li>Unrelated note.</li>', notes)

    def test_presentation_rejects_invalid_highlight_groups(self):
        for note in ({'text': 'Group', 'items': []},
                     {'text': '', 'items': ['Child']},
                     {'text': 'Group', 'items': ['']},
                     {'text': 'Group', 'items': 'Child'},
                     {'text': 'Group'},
                     {'text': 'Group', 'items': ['Child'], 'html': '<b>extra</b>'},
                     {'text': 'Group', 'items': [{'text': 'Nested', 'items': ['Child']}]},
                     None):
            with self.subTest(note=note), self.assertRaises(ValueError):
                preview_faq.draft_page(self.root, '1.0.75',
                                       {'version': '1.0.75', 'highlights': [note]})

    def test_presentation_rejects_version_mismatch_extra_facts_and_empty_notes(self):
        valid = {'version': '1.0.75', 'highlights': ['Authored note.'] * 6}
        for copy in ({**valid, 'version': '1.0.76'}, {**valid, 'sha256': 'invented'},
                     {**valid, 'highlights': []},
                     {**valid, 'highlights': [''] * 6}):
            with self.subTest(copy=copy), self.assertRaises(ValueError):
                preview_faq.draft_page(self.root, '1.0.75', copy)

    def test_unknown_version_and_unsafe_outputs_fail_without_writing(self):
        with self.assertRaisesRegex(ValueError, 'revision not found'):
            preview_faq.preview('1.0.76', self.output, self.root)
        self.assertFalse(self.output.exists())
        for output in (self.root, self.root.parent, self.root / 'assets/preview', self.root / 'data/preview'):
            with self.subTest(output=output), self.assertRaisesRegex(ValueError, 'isolated'):
                preview_faq.preview('1.0.75', output, self.root)
        self.output.mkdir()
        unrelated = self.output / 'keep.txt'
        unrelated.write_text('keep')
        with self.assertRaisesRegex(ValueError, 'empty directory'):
            preview_faq.preview('1.0.75', self.output, self.root)
        self.assertEqual(unrelated.read_text(), 'keep')


if __name__ == '__main__':
    unittest.main()
