import importlib.util
import io
from pathlib import Path
import shutil
import struct
import sys
import tarfile
import tempfile
import unittest

import yaml

SCRIPTS = Path(__file__).parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))


def load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


updater = load('update_apps')
checker = load('check_images')
ROOT = Path(__file__).parents[1]
CONFIG = updater.load_config()


class TagSelectionTests(unittest.TestCase):
    rule = {'tags': r'v(?P<version>\d+\.\d+\.\d+)'}

    def test_picks_highest_stable_and_never_downgrades(self):
        tags = ['v1.2.3', 'v1.10.0', 'v1.9.9', 'v2.0.0-rc.1', 'latest', 'v1.10.0-alpine']
        self.assertEqual(updater.newest_tag(self.rule, 'v1.2.3', tags), 'v1.10.0')
        self.assertIsNone(updater.newest_tag(self.rule, 'v1.10.0', tags))
        self.assertIsNone(updater.newest_tag(self.rule, 'v3.0.0', tags))

    def test_same_major_holds_databases(self):
        rule = {'tags': r'(?P<version>\d+\.\d+)-alpine', 'same_major': True}
        tags = ['16.11-alpine', '16.16-alpine', '17.9-alpine', '18.7-alpine', '16.16']
        self.assertEqual(updater.newest_tag(rule, '16.11-alpine', tags), '16.16-alpine')

    def test_linuxserver_date_tags_are_ignored(self):
        rule = CONFIG['images']['lscr.io/linuxserver/healthchecks']
        self.assertEqual(updater.newest_tag(rule, '5.0.3', ['5.0.20261020', '5.0.4']), '5.0.4')

    def test_unmatched_current_tag_is_an_error(self):
        with self.assertRaises(ValueError):
            updater.newest_tag(self.rule, 'latest', ['v1.0.0'])

    def test_versions_compare_numerically(self):
        self.assertGreater(updater.version_key('2026.1117.0'), updater.version_key('2026.1106.0'))
        self.assertGreater(updater.version_key('0.9.1.4'), updater.version_key('0.9.1'))

    def test_major_version_detection(self):
        self.assertTrue(updater.is_major(self.rule, 'v7.4.0', 'v8.0.0'))
        self.assertTrue(updater.is_major(self.rule, 'v9.9.9', 'v10.0.0'))
        self.assertFalse(updater.is_major(self.rule, 'v1.2.3', 'v1.10.0'))
        self.assertFalse(updater.is_major(self.rule, 'v0.8.8', 'v0.9.0'))


class ManifestTests(unittest.TestCase):
    def test_version_bumps(self):
        self.assertEqual(updater.bump_version('1.2.3-umbrel.4', '1.3.0'), '1.3.0-umbrel.1')
        self.assertEqual(updater.bump_version('1.2.3-umbrel.4', None), '1.2.3-umbrel.5')
        with self.assertRaises(ValueError):
            updater.bump_version('1.2.3', None)

    def test_replace_manifest_keeps_other_fields(self):
        text = 'name: X\nversion: "1.0.0-umbrel.1"\nreleaseNotes: >-\n  Old\n  notes.\ndeveloper: Y\n'
        result = updater.replace_manifest(text, '1.1.0-umbrel.1', ['New notes.'])
        self.assertEqual(yaml.safe_load(result), {
            'name': 'X', 'version': '1.1.0-umbrel.1', 'releaseNotes': 'New notes.', 'developer': 'Y'})


class ApplyTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        shutil.copytree(ROOT / 't3code-paperclip', self.root / 't3code-paperclip')
        # Pin the copy to fixed old versions, so the tests don't break when the real app is updated.
        self.pin('server', 'ghcr.io/paperclipai/paperclip:2026.1117.0@sha256:' + 'a' * 64)
        self.pin('db', 'postgres:18.1-alpine@sha256:' + 'a' * 64)
        manifest = self.root / 't3code-paperclip/umbrel-app.yml'
        current = yaml.safe_load(manifest.read_text())['version']
        manifest.write_text(manifest.read_text().replace(f'"{current}"', '"2026.1117.0-umbrel.1"', 1))

    def pin(self, service, ref):
        compose = self.root / 't3code-paperclip/docker-compose.yml'
        current = updater.services('t3code-paperclip', self.root)[service]
        text = compose.read_text()
        self.assertEqual(text.count(f'image: {current}'), 1, service)
        compose.write_text(text.replace(f'image: {current}', f'image: {ref}'))

    def run_apply(self, tags):
        return updater.apply('t3code-paperclip', CONFIG, list_tags=lambda reg, repo: tags[repo],
                             resolve=lambda reg, repo, tag: ('sha256:' + 'f' * 64, {}), root=self.root)

    def test_primary_update_resets_revision_and_pins_digest(self):
        current = updater.services('t3code-paperclip', self.root)
        result = self.run_apply({
            'paperclipai/paperclip': ['2026.1117.0', '2026.1201.0', '2026.1201.0-canary.1'],
            'library/postgres': [updater.image_tag(current['db']), '18.9-alpine', '19.1-alpine'],
        })
        compose = yaml.safe_load((self.root / 't3code-paperclip/docker-compose.yml').read_text())['services']
        manifest = yaml.safe_load((self.root / 't3code-paperclip/umbrel-app.yml').read_text())
        self.assertEqual(compose['server']['image'], 'ghcr.io/paperclipai/paperclip:2026.1201.0@sha256:' + 'f' * 64)
        self.assertEqual(compose['db']['image'], 'postgres:18.9-alpine@sha256:' + 'f' * 64)
        self.assertEqual(manifest['version'], '2026.1201.0-umbrel.1')
        self.assertIn('Updated Paperclip to 2026.1201.0.', manifest['releaseNotes'])
        self.assertIn('18.9-alpine', manifest['releaseNotes'])
        self.assertEqual(result['title'], 'Update Paperclip to 2026.1201.0-umbrel.1')
        self.assertEqual(result['key'], 'ghcr.io/paperclipai/paperclip:2026.1201.0 postgres:18.9-alpine')

    def test_sidecar_only_update_bumps_revision(self):
        current = updater.services('t3code-paperclip', self.root)
        before = yaml.safe_load((self.root / 't3code-paperclip/umbrel-app.yml').read_text())['version']
        self.run_apply({'paperclipai/paperclip': [updater.image_tag(current['server'])],
                        'library/postgres': ['18.9-alpine']})
        after = yaml.safe_load((self.root / 't3code-paperclip/umbrel-app.yml').read_text())['version']
        self.assertEqual(after, updater.bump_version(before, None))

    def test_only_major_updates_wait_for_a_maintainer(self):
        def auto_merge(server, db, **settings):
            config = {**CONFIG, 'apps': {'t3code-paperclip': {'primary': 'server', **settings}},
                      'images': {**CONFIG['images'], 'postgres': {'tags': CONFIG['images']['postgres']['tags']}}}
            self.pin('server', 'ghcr.io/paperclipai/paperclip:2026.1117.0@sha256:' + 'a' * 64)
            self.pin('db', 'postgres:18.1-alpine@sha256:' + 'a' * 64)
            tags = {'paperclipai/paperclip': [server], 'library/postgres': [db]}
            return updater.apply('t3code-paperclip', config, list_tags=lambda reg, repo: tags[repo],
                                 resolve=lambda reg, repo, tag: ('sha256:' + 'f' * 64, {}), root=self.root)['auto_merge']

        self.assertIs(auto_merge('2026.1201.0', '18.9-alpine'), True)
        self.assertIs(auto_merge('2027.0105.0', '18.1-alpine'), False)
        self.assertIs(auto_merge('2026.1201.0', '19.1-alpine'), False)  # a sidecar's major counts too
        self.assertIs(auto_merge('2027.0105.0', '18.1-alpine', auto_merge=True), True)

    def test_no_updates_changes_nothing(self):
        current = updater.services('t3code-paperclip', self.root)
        before = (self.root / 't3code-paperclip/docker-compose.yml').read_text()
        tags = {'paperclipai/paperclip': [updater.image_tag(current['server'])],
                'library/postgres': [updater.image_tag(current['db'])]}
        self.assertIsNone(self.run_apply(tags))
        self.assertEqual(before, (self.root / 't3code-paperclip/docker-compose.yml').read_text())

    def test_shared_image_updates_all_services_once_without_duplicate_notes(self):
        shutil.copytree(ROOT / 't3code-dusk-bot', self.root / 't3code-dusk-bot')
        current = updater.services('t3code-dusk-bot', self.root)
        resolve_calls = []

        def resolve(reg, repo, tag):
            resolve_calls.append((reg, repo, tag))
            return 'sha256:' + 'f' * 64, {}

        tags_by_repo = {
            'duskbotai/duskbot': ['v9.9.9'],
            'library/caddy': [updater.image_tag(current['edge'])],
            'library/docker': [updater.image_tag(current['shutdown'])],
        }
        result = updater.apply(
            't3code-dusk-bot',
            CONFIG,
            list_tags=lambda reg, repo: tags_by_repo[repo],
            resolve=resolve,
            root=self.root,
        )
        compose = yaml.safe_load((self.root / 't3code-dusk-bot/docker-compose.yml').read_text())['services']
        manifest = yaml.safe_load((self.root / 't3code-dusk-bot/umbrel-app.yml').read_text())
        expected_ref = 'ghcr.io/duskbotai/duskbot:v9.9.9@sha256:' + 'f' * 64
        self.assertEqual(resolve_calls, [('ghcr.io', 'duskbotai/duskbot', 'v9.9.9')])
        self.assertEqual(compose['server']['image'], expected_ref)
        self.assertEqual(compose['docker_bridge']['image'], expected_ref)
        self.assertEqual(compose['pairing']['image'], expected_ref)
        self.assertEqual(compose['edge']['image'], current['edge'])
        self.assertEqual(compose['shutdown']['image'], current['shutdown'])
        self.assertEqual(manifest['version'], '9.9.9-umbrel.1')
        self.assertEqual(manifest['releaseNotes'], 'Updated Dusk Bot to 9.9.9.')
        self.assertEqual(result['key'], 'ghcr.io/duskbotai/duskbot:v9.9.9')


class ConfigCoverageTests(unittest.TestCase):
    def test_every_app_and_image_has_a_rule(self):
        apps = {p.parent.name for p in ROOT.glob('t3code-*/umbrel-app.yml')} - {'t3code-t3-code'}
        self.assertEqual(apps, set(CONFIG['apps']))
        for app, settings in CONFIG['apps'].items():
            images = updater.services(app)
            if settings.get('skip'):
                continue
            self.assertIn(settings['primary'], images, app)
            manifest = yaml.safe_load((ROOT / app / 'umbrel-app.yml').read_text())
            primary_rule = CONFIG['images'][updater.image_name(images[settings['primary']])]
            primary_version = updater.tag_version(primary_rule, updater.image_tag(images[settings['primary']]))
            self.assertTrue(str(manifest['version']).startswith(primary_version + '-umbrel.'), app)
            compose = (ROOT / app / 'docker-compose.yml').read_text()
            for service, ref in images.items():
                # apply() rewrites literal image lines, so YAML anchors and aliases can't be updated.
                self.assertIn(f'image: {ref}\n', compose, f'{app}/{service}')
                rule = CONFIG['images'].get(updater.image_name(ref))
                self.assertIsNotNone(rule, f'{app}/{service}')
                self.assertIsNotNone(updater.tag_version(rule, updater.image_tag(ref)), f'{app}/{service}: {ref}')


def elf(load_segments, phoff=64, size=None):
    """A minimal 64-bit AArch64 ELF header followed by PT_LOAD program headers at phoff."""
    header = bytearray(max(size or 0, phoff + 56 * len(load_segments)))
    header[:6] = b'\x7fELF\x02\x01'
    struct.pack_into('<H', header, 18, 183)
    struct.pack_into('<Q', header, 32, phoff)
    struct.pack_into('<HH', header, 54, 56, len(load_segments))
    for i, (offset, vaddr) in enumerate(load_segments):
        struct.pack_into('<IIQQ', header, phoff + i * 56, 1, 4, offset, vaddr)
    return bytes(header)


def layer(files):
    """A tar layer from {path: bytes | ('link', target) | None (empty marker file)}."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w') as tar:
        for path, content in files.items():
            info = tarfile.TarInfo(path)
            if isinstance(content, tuple):
                info.type, info.linkname = tarfile.LNKTYPE, content[1]
                tar.addfile(info)
            else:
                data = content or b''
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
    buffer.seek(0)
    return buffer


GOOD = elf([(0, 0), (0x4000, 0x14000)])
BAD = elf([(0, 0), (0x5000, 0x14000)])


class PageScanTests(unittest.TestCase):
    def test_alignment(self):
        self.assertIsNone(checker.misaligned_segment(GOOD))
        self.assertIn('0x5000', checker.misaligned_segment(BAD))
        self.assertIsNone(checker.misaligned_segment(b'#!/bin/sh\n' + b'x' * 100))
        x86 = bytearray(BAD)
        struct.pack_into('<H', x86, 18, 62)
        self.assertIsNone(checker.misaligned_segment(bytes(x86)))

    def test_program_headers_at_end_of_large_file(self):
        relocated = elf([(0, 0), (0x5000, 0x14000)], phoff=200000, size=200200)
        self.assertEqual(set(checker.scan_layers([layer({'lib/big.so': relocated})])), {'lib/big.so'})

    def test_layers_whiteouts_links_and_ignores(self):
        bad = checker.scan_layers([
            layer({'usr/lib/a.so': BAD, 'usr/lib/b.so': BAD, 'opt/x/c.so': BAD, 'ok.so': GOOD,
                   'skip/d.so': BAD, './usr/lib/link.so': ('link', './usr/lib/a.so')}),
            layer({'usr/lib/.wh.b.so': None, 'opt/x/.wh..wh..opq': None, 'opt/x/new.so': GOOD,
                   'ok.so': BAD}),
        ], ignore=['skip/*'])
        self.assertEqual(set(bad), {'usr/lib/a.so', 'usr/lib/link.so', 'ok.so'})

    def test_whiteouts_only_hide_lower_layers(self):
        # A whiteout in a layer hides lower-layer files, wherever it sits in that layer's archive.
        bad = checker.scan_layers([
            layer({'opt/lib/old.so': BAD, 'usr/lib/x.so': BAD}),
            layer({'opt/lib/new.so': BAD, 'opt/lib/.wh..wh..opq': None,
                   'usr/lib/x.so': BAD, 'usr/lib/.wh.x.so': None}),
        ])
        self.assertEqual(set(bad), {'opt/lib/new.so', 'usr/lib/x.so'})

    def test_root_opaque_whiteout_hides_lower_layers(self):
        bad = checker.scan_layers([
            layer({'usr/lib/old.so': BAD}),
            layer({'.wh..wh..opq': None, 'usr/lib/new.so': GOOD}),
        ])
        self.assertEqual(bad, {})

    def test_hard_links_across_layers(self):
        bad = checker.scan_layers([
            layer({'lib/a.so': BAD, 'lib/ok.so': GOOD}),
            layer({'lib/b.so': ('link', 'lib/a.so'), 'lib/c.so': ('link', 'lib/b.so'),
                   'lib/d.so': ('link', 'lib/ok.so'), 'lib/.wh.a.so': None}),
        ])
        self.assertEqual(set(bad), {'lib/b.so', 'lib/c.so'})

    def test_non_aarch64_elf_with_large_phoff_is_skipped(self):
        other = bytearray(64)
        other[:6] = b'\x7fELF\x02\x01'
        struct.pack_into('<H', other, 18, 62)
        struct.pack_into('<Q', other, 32, 10**9)
        struct.pack_into('<HH', other, 54, 56, 4)
        self.assertEqual(checker.scan_layers([layer({'bin/x86': bytes(other)})]), {})


class BootTests(unittest.TestCase):
    def test_probes_often_only_where_a_service_waits(self):
        services = {
            'web': {'depends_on': {'db': {'condition': 'service_healthy'}, 'cache': {'condition': 'service_started'}}},
            'worker': {'depends_on': ['web']},
            'db': {'healthcheck': {'interval': '10s', 'retries': 5}},
            'cache': {'healthcheck': {'interval': '10s'}},
        }
        checker.probe_often(services)
        self.assertEqual(services['db']['healthcheck'],
                         {'interval': '10s', 'retries': 5, 'start_period': '10s', 'start_interval': '1s'})
        self.assertEqual(services['cache']['healthcheck'], {'interval': '10s'})


if __name__ == '__main__':
    unittest.main()
