"""Verify independent website wording and release publication ordering."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import prepare_website_release
import test_release_catalog as fixtures
import update_release
import website_faq


class WebsiteFAQTests(unittest.TestCase):
    def setUp(self):
        fixture = fixtures.ReleaseCatalogTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture = fixture
        self.root, self.page = fixture.root, fixture.page
        self.record, self.packages = fixtures.sample_catalog()
        fixture.write_release(self.record, self.packages)
        self.path = self.root / website_faq.RELATIVE_PATH

    def read(self):
        return json.loads(self.path.read_text())

    def write(self, data):
        self.path.write_text(json.dumps(data), encoding='utf-8')

    def test_release_refresh_never_overwrites_website_only_correction(self):
        data = self.read()
        data['releases'][0]['faq'][0]['answerHtml'] = '<p>Reviewed website correction.</p>'
        self.write(data)
        self.record['faq'][0]['answerHtml'] = '<p>Unreviewed upstream wording.</p>'
        manifest = {'schemaVersion': 1, 'releases': [self.record]}
        html = update_release.rendered_page(self.root, manifest)
        self.assertIn('Reviewed website correction.', html)
        self.assertNotIn('Unreviewed upstream wording.', html)
        self.assertEqual(self.read(), data)

    def test_correcting_website_faq_changes_no_package_or_release_catalog(self):
        before = {path.name: path.read_bytes() for path in (self.root / 'downloads').iterdir()}
        data = self.read()
        data['releases'][0]['faq'][0]['answerHtml'] = '<p>Clearer controls.</p>'
        self.write(data)
        update_release.update(self.root)
        self.assertIn('Clearer controls.', self.page.read_text())
        self.assertEqual(before, {path.name: path.read_bytes() for path in (self.root / 'downloads').iterdir()})

    def test_new_release_without_prepared_faq_keeps_reviewed_copy(self):
        newer, _ = fixtures.sample_catalog('1.0.75')
        newer['faq'][0]['answerHtml'] = '<p>Unreviewed incoming proposal.</p>'
        for edition in newer['editions']:
            edition['downloadUrl'] = f'https://github.com/dqm-psx/patch/releases/download/v1.0.75/{edition["file"]}'
        original = self.page.read_bytes()
        html = update_release.rendered_page(self.root, {'schemaVersion': 1, 'releases': [newer, self.record]})
        self.assertIn('v1.0.75', html)
        self.assertIn('Hold <strong>R1</strong>', html)
        self.assertNotIn('Unreviewed incoming proposal.', html)
        self.assertEqual(self.page.read_bytes(), original)

    def test_missing_website_document_renders_downloads_without_importing_proposals(self):
        self.path.unlink()
        html = update_release.rendered_page(self.root, {'schemaVersion': 1, 'releases': [self.record]})
        self.assertIn('Translation only', html)
        self.assertNotIn('Hold <strong>R1</strong>', html)
        self.assertFalse(self.path.exists())

    def test_first_preparation_seeds_reviewable_proposals(self):
        self.path.unlink()
        report = website_faq.prepare(self.record, self.root)
        self.assertEqual(self.read()['releases'][0]['faq'], self.record['faq'])
        self.assertEqual(report['proposals'], self.record['faq'])
        self.assertEqual(report['added'], [answer['id'] for answer in self.record['faq']])

    def test_future_faq_stays_hidden_until_its_release_is_present(self):
        newer, _ = fixtures.sample_catalog('1.0.75')
        newer['faq'][0]['answerHtml'] = '<p>New behavior only in the next release.</p>'
        self.fixture.write_website_faq(self.record, newer)
        html = update_release.feature_faq([self.record], self.root)
        self.assertIn('Hold <strong>R1</strong>', html)
        self.assertNotIn('New behavior', html)
        newer['publishedAt'] = '2026-11-12T00:00:00Z'
        self.record['publishedAt'] = '2026-11-11T00:00:00Z'
        html = update_release.feature_faq([self.record, newer], self.root)
        self.assertIn('New behavior only in the next release.', html)

    def test_explicit_preparation_preserves_corrections_and_reports_source_suggestions(self):
        data = self.read()
        data['releases'][0]['faq'][0]['answerHtml'] = '<p>Reviewed wording carried forward.</p>'
        self.write(data)
        newer, _ = fixtures.sample_catalog('1.0.75')
        newer['faq'][0]['answerHtml'] = '<p>Different suggested source wording.</p>'
        newer['faq'].append({'id': 'extra-help', 'section': 'quality-of-life',
                             'question': 'Another question?', 'answerHtml': '<p>Additional help.</p>',
                             'features': ['movement']})
        report = website_faq.prepare(newer, self.root)
        new_faq = self.read()['releases'][-1]['faq']
        self.assertEqual(new_faq[0]['answerHtml'], '<p>Reviewed wording carried forward.</p>')
        self.assertIn('extra-help', report['added'])
        self.assertNotIn('extra-help', [answer['id'] for answer in new_faq])
        self.assertEqual(report['proposals'], newer['faq'][0:1] + newer['faq'][2:])
        self.assertIn('movement-settings', report['suggestions'])
        self.assertEqual(self.read()['releases'][0], data['releases'][0])

    def test_repeated_preparation_never_replaces_target_version_edits(self):
        data = self.read()
        data['releases'][0]['faq'][0]['answerHtml'] = '<p>Later website correction.</p>'
        self.write(data)
        report = website_faq.prepare(self.record, self.root)
        self.assertEqual(self.read(), data)
        self.assertIn('movement-settings', report['suggestions'])

    def test_shared_fix_without_a_build_option_survives_next_release(self):
        data = self.read()
        answer = {'id': 'scene-memory', 'section': 'bug-fixes',
                  'question': 'How does scene cleanup work?',
                  'answerHtml': '<p>Both editions release old graphics.</p>', 'features': []}
        data['releases'][0]['faq'].append(answer)
        self.write(data)
        newer, _ = fixtures.sample_catalog('1.0.75')
        website_faq.prepare(newer, self.root)
        # Render just the new catalog to verify that preparation carried the answer forward.
        html = update_release.feature_faq([newer], self.root)
        self.assertIn('id="scene-memory"', html)
        self.assertIn('Both editions release old graphics.</p></div>', html)

    def test_retired_feature_references_leave_authored_answer_intact(self):
        data = self.read()
        answer = data['releases'][0]['faq'][0]
        answer['features'] = ['retired-feature']
        answer['answerHtml'] = '<p>Reviewed explanation worth keeping.</p>'
        self.write(data)
        newer, _ = fixtures.sample_catalog('1.0.75')
        report = website_faq.prepare(newer, self.root)
        carried = self.read()['releases'][-1]['faq'][0]
        self.assertEqual(carried, {**answer, 'features': []})
        self.assertEqual(report['retiredReferences'],
                         [{'id': answer['id'], 'features': ['retired-feature']}])
        self.assertEqual(self.read()['releases'][0], data['releases'][0])
        html = update_release.feature_faq([newer], self.root)
        self.assertIn('Reviewed explanation worth keeping.', html)

    def add_movement_feature(self, record):
        record['features'].append({'id': 'movement-upgrade', 'name': 'More movement options',
                                   'category': 'quality-of-life', 'requires': ['movement'],
                                   'introduced': record['version']})
        record['faq'][0]['features'].append('movement-upgrade')
        record['faq'][0]['answerHtml'] = '<p>Suggested wording for the extra movement setting.</p>'
        enhanced = next(edition for edition in record['editions'] if edition['id'] == 'enhanced')
        enhanced['features'].append('movement-upgrade')
        enhanced['build']['features'] = list(enhanced['features'])
        identity = {key: value for key, value in enhanced['build'].items() if key != 'buildId'}
        enhanced['build']['buildId'] = hashlib.sha256(
            json.dumps(identity, sort_keys=True, separators=(',', ':')).encode()).hexdigest()

    def test_new_feature_extension_is_proposed_without_changing_reviewed_mapping(self):
        data = self.read()
        data['releases'][0]['faq'][0]['answerHtml'] = '<p>Reviewed website wording.</p>'
        self.write(data)
        newer, _ = fixtures.sample_catalog('1.0.75')
        self.add_movement_feature(newer)
        report = website_faq.prepare(newer, self.root)
        answer = self.read()['releases'][-1]['faq'][0]
        self.assertEqual(answer['answerHtml'], '<p>Reviewed website wording.</p>')
        self.assertEqual(answer['features'], ['movement'])
        self.assertIn('movement-settings', report['suggestions'])
        self.assertEqual(report['proposals'][0], newer['faq'][0])
        website_faq.apply([newer], self.root)
        self.assertEqual(self.read()['releases'][0], data['releases'][0])

    def test_repreparing_changed_build_reports_proposals_without_altering_choices(self):
        data = self.read()
        data['releases'][0]['faq'][0]['answerHtml'] = '<p>Edited during release review.</p>'
        self.write(data)
        self.add_movement_feature(self.record)
        self.record['faq'].append({'id': 'extra-setting', 'section': 'quality-of-life',
                                   'question': 'How does the extra setting work?',
                                   'answerHtml': '<p>New suggested explanation.</p>',
                                   'features': ['movement-upgrade']})
        report = website_faq.prepare(self.record, self.root)
        answers = self.read()['releases'][0]['faq']
        self.assertEqual(answers[0]['answerHtml'], '<p>Edited during release review.</p>')
        self.assertEqual(answers[0]['features'], ['movement'])
        self.assertIn('extra-setting', report['added'])
        self.assertIn('movement-settings', report['suggestions'])
        self.assertEqual(self.read(), data)
        self.assertEqual(report['proposals'], [self.record['faq'][0], self.record['faq'][-1]])
        website_faq.apply([self.record], self.root)

    def test_deleted_or_combined_answers_stay_deleted_across_prepare_and_history(self):
        newer, _ = fixtures.sample_catalog('1.0.75')
        website_faq.prepare(newer, self.root)
        data = self.read()
        combined = {'id': 'chosen-help', 'section': 'quality-of-life',
                    'question': 'Which controls and fixes matter?',
                    'answerHtml': '<p>Reviewed combined explanation.</p>',
                    'features': ['movement', 'retail-fix']}
        data['releases'][-1]['faq'] = [combined]
        self.write(data)
        before = self.path.read_bytes()
        for _ in range(2):
            report = website_faq.prepare(newer, self.root)
            self.assertEqual(self.path.read_bytes(), before)
            self.assertEqual(report['proposals'], newer['faq'])
        html = update_release.feature_faq([self.record, newer], self.root)
        self.assertIn('Reviewed combined explanation.', html)
        self.assertNotIn('id="movement-settings"', html)
        self.assertNotIn('id="original-game-fix"', html)
        newest, _ = fixtures.sample_catalog('1.0.76')
        website_faq.prepare(newest, self.root)
        self.assertEqual(self.read()['releases'][-1]['faq'], [combined])

    def test_explicit_empty_revision_hides_previous_answers_and_stays_empty(self):
        newer, _ = fixtures.sample_catalog('1.0.75')
        data = self.read()
        data['releases'].append({'version': newer['version'], 'faq': []})
        self.write(data)
        before = self.path.read_bytes()
        report = website_faq.prepare(newer, self.root)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(report['proposals'], newer['faq'])
        self.assertEqual(update_release.feature_faq([self.record, newer], self.root), '')

    def test_unknown_website_feature_reference_still_rejects(self):
        data = self.read()
        data['releases'][0]['faq'][0]['features'] = ['unknown-feature']
        self.write(data)
        with self.assertRaisesRegex(ValueError, 'unknown feature'):
            update_release.rendered_page(self.root, {'schemaVersion': 1, 'releases': [self.record]})

    def test_later_published_backport_does_not_replace_newer_faq(self):
        newer, _ = fixtures.sample_catalog('1.0.75')
        newer['faq'][0]['answerHtml'] = '<p>Newer released behavior.</p>'
        newer['publishedAt'] = '2026-11-11T00:00:00Z'
        self.record['publishedAt'] = '2026-11-12T00:00:00Z'
        self.fixture.write_website_faq(self.record, newer)
        data = self.read()
        data['releases'][-1]['faq'][0]['answerHtml'] = '<p>Corrected newer released behavior.</p>'
        self.write(data)
        html = update_release.feature_faq([self.record, newer], self.root)
        self.assertIn('Corrected newer released behavior.', html)
        self.assertNotIn('Hold <strong>R1</strong>', html)

    def test_invalid_website_html_is_rejected_without_rendering(self):
        data = self.read()
        data['releases'][0]['faq'][0]['answerHtml'] = '<p onclick="bad()">Unsafe</p>'
        self.write(data)
        original = self.page.read_bytes()
        with self.assertRaisesRegex(ValueError, 'attributes'):
            update_release.update(self.root)
        self.assertEqual(self.page.read_bytes(), original)

    def test_screenshots_use_separate_validated_markup_and_escape_text(self):
        image = self.root / 'assets/faq/sample.png'
        image.parent.mkdir(parents=True)
        image.write_bytes(b'image fixture')
        data = self.read()
        shot = {'src': 'assets/faq/sample.png', 'alt': 'Terry & "friends"',
                'caption': '<A comparison>', 'width': 320, 'height': 240}
        data['releases'][0]['faq'][0]['screenshots'] = [shot]
        self.write(data)
        html = update_release.feature_faq([self.record], self.root)
        self.assertIn('<div class="faq-screenshots"><figure class="faq-screenshot">', html)
        self.assertIn('href="assets/faq/sample.png" aria-label="View full-size: Terry &amp; &quot;friends&quot;"', html)
        self.assertIn('alt="Terry &amp; &quot;friends&quot;" loading="lazy" width="320" height="240"', html)
        self.assertIn('<figcaption>&lt;A comparison&gt;</figcaption>', html)
        self.assertEqual(self.read(), data)
        image.unlink()
        with self.assertRaisesRegex(ValueError, 'asset is missing'):
            update_release.feature_faq([self.record], self.root)

    def test_screenshot_metadata_rejects_nonlocal_paths_and_invalid_fields(self):
        shot = {'src': 'assets/faq/sample.png', 'alt': 'Battle', 'caption': 'Battle preview',
                'width': 320, 'height': 240}
        invalid = [('src', path) for path in (
            'https://example.com/image.png', '//example.com/image.png', '/assets/image.png',
            'assets/../image.png', 'assets/faq/../../image.png', 'assets/./image.png',
            'assets//image.png', 'assets\\image.png', 'assets/%2e%2e/image.png',
            'assets/image.png?x=1', 'assets/image.png#fragment', 'assets/image.svg')]
        invalid += [('alt', ''), ('caption', ' '), ('alt', 'line\nbreak'),
                    ('width', 0), ('height', -1), ('width', True), ('height', 1.5)]
        for key, value in invalid:
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                website_faq.validate_screenshots([{**shot, key: value}])
        for shots in (None, {}, ['image.png'], [{**shot, 'onclick': 'bad()'}]):
            with self.subTest(shots=shots), self.assertRaises(ValueError):
                website_faq.validate_screenshots(shots)
        website_faq.validate_screenshots([{**shot, 'font': 'onion', 'role': 'dialogue'}])
        for metadata in ({'font': 'onion'}, {'role': 'dialogue'},
                         {'font': 'onion', 'role': 'dialogue" onclick="bad()'},
                         {'font': '<script>', 'role': 'battle'}):
            with self.subTest(metadata=metadata), self.assertRaises(ValueError):
                website_faq.validate_screenshots([{**shot, **metadata}])
        data = self.read()
        data['releases'][0]['faq'][0]['answerHtml'] = '<p>Photo<img src="assets/faq/sample.png"></p>'
        with self.assertRaisesRegex(ValueError, 'Unsupported FAQ HTML tag'):
            website_faq.validate_document(data)

    def test_font_chooser_requires_a_sample_for_every_available_selection(self):
        image = self.root / 'assets/faq/sample.png'
        image.parent.mkdir(parents=True)
        image.write_bytes(b'image fixture')
        shot = {'src': 'assets/faq/sample.png', 'alt': 'Font example',
                'caption': 'Sample', 'width': 320, 'height': 240}
        samples = [{**shot, 'font': font, 'role': role}
                   for role in ('dialogue', 'menu', 'battle')
                   for font in ('onion', 'green-onion', 'red-onion')]
        data = self.read()
        for incomplete in ([samples[-1]], samples[:-1], samples[:-1] + [samples[0]]):
            data['releases'][0]['faq'][0]['screenshots'] = incomplete
            self.write(data)
            html = update_release.feature_faq([self.record], self.root)
            self.assertNotIn('data-font-preview', html)
            self.assertIn('assets/faq/sample.png', html)
        data['releases'][0]['faq'][0]['screenshots'] = samples
        self.write(data)
        html = update_release.feature_faq([self.record], self.root)
        self.assertIn('data-font-preview', html)

    def test_future_screenshot_stays_hidden_without_its_release(self):
        newer, _ = fixtures.sample_catalog('1.0.75')
        newer['faq'][0]['screenshots'] = [{'src': 'assets/faq/future.png', 'alt': 'Future',
                                          'caption': 'Future preview', 'width': 320, 'height': 240}]
        self.fixture.write_website_faq(self.record, newer)
        # Unpublished assets need not exist for the current published page to render.
        html = update_release.feature_faq([self.record], self.root)
        self.assertNotIn('future.png', html)
        with self.assertRaisesRegex(ValueError, 'asset is missing'):
            update_release.feature_faq([self.record, newer], self.root)

    def test_preparation_checks_package_bytes_before_editing_website(self):
        with tempfile.TemporaryDirectory() as temporary:
            bundle = Path(temporary)
            (bundle / 'release.json').write_text(json.dumps(self.record))
            for name, data in self.packages.items():
                (bundle / name).write_bytes(data + b'corrupt')
            original = self.path.read_bytes()
            with self.assertRaisesRegex(ValueError, 'size or SHA-256 mismatch'):
                prepare_website_release.prepare(bundle, self.root)
            self.assertEqual(self.path.read_bytes(), original)


if __name__ == '__main__':
    unittest.main()
