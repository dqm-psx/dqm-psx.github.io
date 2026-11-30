"""Authored highlight links remain safe and optional in preview and release copy."""
import json
from pathlib import Path
import tempfile
import unittest

import website_highlights as highlights


class HighlightLinksTests(unittest.TestCase):
    def test_optional_mappings_and_missing_answers_leave_plain_escaped_text(self):
        self.assertEqual(highlights.get_links({'version': '1.0.75'}), {})
        text = 'Auto battle & quick items <remain> readable.'
        expected = 'Auto battle &amp; quick items &lt;remain&gt; readable.'
        self.assertEqual(highlights.render_text(text, {}, {'auto-battle'}), expected)
        self.assertEqual(highlights.render_text(text, {'Auto battle': 'auto-battle'}, set()), expected)

    def test_multiple_and_repeated_phrases_preserve_surrounding_copy(self):
        text = 'Auto battle & battle speed: Auto battle, then Quick Items.'
        links = {'Auto battle': 'auto-battle', 'battle speed': 'battle-speed'}
        self.assertEqual(highlights.render_text(text, links, {'auto-battle', 'battle-speed'}),
                         '<a href="#auto-battle">Auto battle</a> &amp; '
                         '<a href="#battle-speed">battle speed</a>: '
                         '<a href="#auto-battle">Auto battle</a>, then Quick Items.')

    def test_longest_phrases_and_word_boundaries_avoid_nested_or_partial_links(self):
        text = 'Auto battle speed, Auto battle, battle; battles, prebattle, battle2.'
        links = {'battle': 'battle', 'Auto battle': 'auto-battle',
                 'Auto battle speed': 'battle-speed'}
        self.assertEqual(highlights.render_text(text, links, set(links.values())),
                         '<a href="#battle-speed">Auto battle speed</a>, '
                         '<a href="#auto-battle">Auto battle</a>, '
                         '<a href="#battle">battle</a>; battles, prebattle, battle2.')

    def test_phrases_are_literal_case_sensitive_and_html_escaped(self):
        text = 'A+B and a+b; <img onerror="bad"> & "quoted".'
        links = {'A+B': 'literal-label', '<img onerror="bad">': 'safe-answer'}
        self.assertEqual(highlights.render_text(text, links, set(links.values())),
                         '<a href="#literal-label">A+B</a> and a+b; '
                         '<a href="#safe-answer">&lt;img onerror=&quot;bad&quot;&gt;</a>'
                         ' &amp; &quot;quoted&quot;.')

    def test_missing_answer_does_not_disable_other_links(self):
        links = {'Auto battle': 'auto-battle', 'Quick Items': 'quick-items'}
        self.assertEqual(highlights.render_text('Auto battle & Quick Items.', links, {'quick-items'}),
                         'Auto battle &amp; <a href="#quick-items">Quick Items</a>.')

    def test_invalid_mapping_and_url_or_markup_targets_are_rejected(self):
        invalid = [None, [], 'auto-battle', {'': 'auto-battle'}, {' ': 'auto-battle'},
                   {'Auto\nbattle': 'auto-battle'}, {'Auto battle': None},
                   {'Auto battle': '#auto-battle'}, {'Auto battle': 'AutoBattle'},
                   {'Auto battle': 'javascript:alert(1)'},
                   {'Auto battle': 'https://example.com'},
                   {'Auto battle': 'auto-battle" onclick="bad'},
                   {'Auto battle': '<b>auto-battle</b>'}]
        for links in invalid:
            with self.subTest(links=links), self.assertRaises(ValueError):
                highlights.get_links({'faqLinks': links})
            with self.subTest(render=links), self.assertRaises(ValueError):
                highlights.render_text('Auto battle', links, set())

    def test_loads_only_exact_version_and_preserves_absent_mapping(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / 'data/release-presentations'
            folder.mkdir(parents=True)
            (folder / 'v1.0.76.json').write_text(json.dumps({
                'version': '1.0.76', 'faqLinks': {'Future feature': 'future-feature'},
            }), encoding='utf-8')
            self.assertEqual(highlights.load_links(root, '1.0.75'), {})
            path = folder / 'v1.0.75.json'
            path.write_text(json.dumps({'version': '1.0.75'}), encoding='utf-8')
            self.assertEqual(highlights.load_links(root, '1.0.75'), {})
            links = {'Milly’s Coatol': 'milly-coatl-fix'}
            path.write_text(json.dumps({'version': '1.0.75', 'faqLinks': links}), encoding='utf-8')
            self.assertEqual(highlights.load_links(root, '1.0.75'), links)

    def test_version_mismatch_and_path_traversal_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / 'data/release-presentations'
            folder.mkdir(parents=True)
            (folder / 'v1.0.75.json').write_text('{"version":"1.0.76"}', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'does not match'):
                highlights.load_links(root, '1.0.75')
            for version in ('../1.0.75', '1.0.75/extra', None):
                with self.subTest(version=version), self.assertRaises(ValueError):
                    highlights.load_links(root, version)


if __name__ == '__main__':
    unittest.main()
