import importlib.util
from pathlib import Path
import unittest

import yaml

SCRIPTS = Path(__file__).parents[1] / 'scripts'
spec = importlib.util.spec_from_file_location('release_notes', SCRIPTS / 'release_notes.py')
rn = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rn)


class RepoParsingTests(unittest.TestCase):
    def test_github_repo_extracts_owner_and_name(self):
        self.assertEqual(rn.github_repo('https://github.com/org/app'), 'org/app')
        self.assertEqual(rn.github_repo('https://github.com/org/app/'), 'org/app')
        self.assertEqual(rn.github_repo('https://github.com/org/app.git'), 'org/app')
        self.assertIsNone(rn.github_repo('https://docs.capy.ai/dock'))
        self.assertIsNone(rn.github_repo(''))
        self.assertIsNone(rn.github_repo(None))


class FetchReleasesTests(unittest.TestCase):
    def test_collects_intermediate_stable_releases_and_ignores_monorepo_or_prereleases(self):
        pages = {
            'https://api.github.com/repos/org/app/releases?per_page=30': [
                {'tag_name': 'v1.0.8-rc.1', 'prerelease': True, 'draft': False, 'body': 'rc'},
                {'tag_name': 'ts-v3.0.0', 'prerelease': False, 'draft': False, 'body': 'other pkg'},
                {'tag_name': 'v1.0.7', 'prerelease': False, 'draft': False, 'body': '- Fix A', 'html_url': 'https://example/v1.0.7'},
                {'tag_name': 'v1.0.6', 'prerelease': False, 'draft': False, 'body': '- Feat B', 'html_url': 'https://example/v1.0.6'},
                {'tag_name': 'v1.0.5', 'prerelease': False, 'draft': False, 'body': '- Old', 'html_url': 'https://example/v1.0.5'},
            ],
        }
        releases = rn.fetch_releases('org/app', '1.0.7', old_version='1.0.5', fetch_json=lambda u: pages.get(u))
        self.assertEqual([r['tag_name'] for r in releases], ['v1.0.7', 'v1.0.6'])

    def test_falls_back_to_direct_tag_and_handles_four_part_trailing_zero(self):
        calls = []

        def fake_fetch(url):
            calls.append(url)
            if url.endswith('/releases?per_page=30'):
                return [{'tag_name': 'v0.9.3-nightly.1', 'prerelease': True, 'draft': False, 'body': ''}]
            if url.endswith('/releases/tags/v0.9.2'):
                return {'tag_name': 'v0.9.2', 'prerelease': False, 'draft': False, 'body': '- Kobo sync'}
            return None

        releases = rn.fetch_releases('Kareadita/Kavita', '0.9.2.0', fetch_json=fake_fetch)
        self.assertEqual([r['tag_name'] for r in releases], ['v0.9.2'])
        self.assertIn('https://api.github.com/repos/Kareadita/Kavita/releases/tags/v0.9.2', calls)

    def test_network_error_returns_empty_list(self):
        def boom(_url):
            raise RuntimeError('offline')

        self.assertEqual(rn.fetch_releases('org/app', '1.0.0', fetch_json=boom), [])


class CleaningTests(unittest.TestCase):
    def test_strips_unclosed_details_html_comments_and_sentence_heading_colon(self):
        body = (
            '**v0.1.17** · 2562 changes from 240 contributors\n\n'
            '- **Voice notes.** Record audio in the composer.\n'
            '- **Fork.** Use `/fork` to start a thread.\n\n'
            '### Plus 2285 more bug fixes.\n\n'
            '<details>\n<summary>Full changelog</summary>\n\n'
            '* fix: truncated before closing tag'
        )
        cleaned = rn.clean_markdown(body, app_name='T3 Code', version='0.1.17')
        self.assertIn('- Voice notes. Record audio in the composer.', cleaned)
        self.assertIn('Plus 2285 more bug fixes.', cleaned)
        self.assertNotIn('Plus 2285 more bug fixes.:', cleaned)
        self.assertNotIn('Full changelog', cleaned)
        self.assertNotIn('truncated before closing tag', cleaned)

    def test_preserves_inline_code_html_tags_and_strips_pr_clutter(self):
        body = (
            '## What\'s Changed\n\n'
            '### &nbsp;&nbsp;&nbsp;🚀 Features\n'
            '- **icons**:\n'
            '  - Add icons for sftpgo &nbsp;-&nbsp; by @amir20 and **Claude Opus 5.5** '
            'in https://github.com/amir20/dozzle/issues/5816 [<samp>(cb68a)</samp>](https://github.com/amir20/dozzle/commit/cb68a)\n'
            '- Fixed `<style>` handling (thanks @alice - #613).\n'
            '- New Crowdin translations (#7428) @[github-actions[bot]](https://github.com/apps/github-actions)\n\n'
            '## Downloads\n'
            '| OS | File |\n|---|---|\n| Mac | app.dmg |\n\n'
            '## Updating\n'
            '- Run docker compose pull\n'
        )
        cleaned = rn.clean_markdown(body, app_name='Dozzle', version='11.6.3')
        self.assertIn('Features:\n- icons: Add icons for sftpgo', cleaned)
        self.assertIn('- Fixed <style> handling.', cleaned)
        self.assertIn('- New Crowdin translations', cleaned)
        self.assertNotIn('@amir20', cleaned)
        self.assertNotIn('github-actions', cleaned)
        self.assertNotIn('app.dmg', cleaned)
        self.assertNotIn('docker compose pull', cleaned)

    def test_converts_packagr_commit_table_to_bullets(self):
        body = (
            'Timestamp | SHA | Message | Author\n'
            '--- | --- | --- | ---\n'
            '2026-12-16 | 18122497 | (v0.11.0) Automated packaging of release by Packagr | bot\n'
            '2026-12-16 | 5ab970dd | feat(frontend): show status<li>detail Co-Authored-By: Claude | dev\n'
        )
        cleaned = rn.clean_markdown(body, app_name='Scrutiny', version='0.11.0')
        self.assertEqual(cleaned, '- feat(frontend): show status')

    def test_filters_dependabot_noise_and_deduplicates_when_real_changes_exist(self):
        body = (
            '## Features\n'
            '- Add widget\n'
            '- Add widget\n'
            '## Bug Fixes\n'
            '- deps: Update all non-major dependencies\n'
            '- Chore(deps): Bump foo from 1.0 to 1.1\n'
        )
        cleaned = rn.clean_markdown(body)
        self.assertEqual(cleaned, 'Features:\n- Add widget')

    def test_respects_budget_without_orphan_heading(self):
        body = (
            '## Features\n'
            '- Short first item.\n'
            '## Bug Fixes\n'
            '- ' + ('Very long bug fix description ' * 10) + '\n'
        )
        cleaned = rn.clean_markdown(body, max_chars=50)
        self.assertEqual(cleaned, 'Features:\n- Short first item.')
        self.assertNotIn('Bug Fixes:', cleaned)


class FormattingTests(unittest.TestCase):
    def test_multi_release_and_fallback_and_yaml_roundtrip(self):
        releases = [
            {'tag_name': 'v1.2.0', 'html_url': 'https://github.com/o/r/releases/tag/v1.2.0', 'body': '- Added dark mode'},
            {'tag_name': 'v1.1.0', 'html_url': 'https://github.com/o/r/releases/tag/v1.1.0', 'body': '- Fixed crash'},
        ]
        notes = rn.format_release_notes('Demo', '1.2.0', releases, extra_lines=['Also updated postgres from 18.1 to 18.7.'])
        self.assertIn('1.2.0:\n- Added dark mode', notes)
        self.assertIn('1.1.0:\n- Fixed crash', notes)
        self.assertIn('Also updated postgres from 18.1 to 18.7.', notes)
        self.assertIn('Full release notes: https://github.com/o/r/releases/tag/v1.2.0', notes)
        parsed = yaml.safe_load(rn.yaml_block(notes))
        self.assertEqual(parsed['releaseNotes'], notes)

    def test_empty_release_falls_back_to_version_summary(self):
        notes = rn.format_release_notes(
            'PufferPanel',
            '3.0.9',
            [{'tag_name': 'v3.0.9', 'html_url': 'https://github.com/pufferpanel/pufferpanel/releases/tag/v3.0.9', 'body': ''}],
        )
        self.assertEqual(
            notes,
            'Updated PufferPanel to 3.0.9.\n\nFull release notes: https://github.com/pufferpanel/pufferpanel/releases/tag/v3.0.9',
        )

    def test_no_releases_falls_back_cleanly(self):
        self.assertEqual(rn.format_release_notes('SpiderFoot', '4.4.10', []), 'Updated SpiderFoot to 4.4.10.')


if __name__ == '__main__':
    unittest.main()
