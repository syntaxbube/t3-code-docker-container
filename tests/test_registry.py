import io
import json
from pathlib import Path
import sys
import unittest
from unittest import mock
import urllib.error
import urllib.request

SCRIPTS = Path(__file__).parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import registry  # noqa: E402


class ParseRefTests(unittest.TestCase):
    def test_parses_official_org_lscr_and_port_registries(self):
        self.assertEqual(
            registry.parse_ref('postgres:18.7-alpine@sha256:' + 'a' * 64),
            ('docker.io', 'library/postgres', '18.7-alpine', 'sha256:' + 'a' * 64),
        )
        self.assertEqual(
            registry.parse_ref('henrygd/beszel:0.21.2'),
            ('docker.io', 'henrygd/beszel', '0.21.2', None),
        )
        self.assertEqual(
            registry.parse_ref('lscr.io/linuxserver/healthchecks:5.0.3'),
            ('ghcr.io', 'linuxserver/healthchecks', '5.0.3', None),
        )
        self.assertEqual(
            registry.parse_ref('localhost:5000/org/app:1.0@sha256:abc'),
            ('localhost:5000', 'org/app', '1.0', 'sha256:abc'),
        )


class PlatformTests(unittest.TestCase):
    def test_platforms_normalizes_arm64_and_skips_attestations(self):
        index = {
            'manifests': [
                {'platform': {'os': 'linux', 'architecture': 'amd64'}},
                {'platform': {'os': 'linux', 'architecture': 'arm64', 'variant': 'v8'}},
                {'platform': {'os': 'linux', 'architecture': 'arm', 'variant': 'v7'}},
                {'platform': {'os': 'unknown', 'architecture': 'unknown'}},
            ]
        }
        self.assertEqual(registry.platforms(index), {'amd64', 'arm64', 'arm/v7'})
        self.assertEqual(registry.platforms({'layers': []}), set())

    def test_platform_manifest_reuses_passed_index(self):
        index = {
            'manifests': [
                {'digest': 'sha256:amd', 'platform': {'os': 'linux', 'architecture': 'amd64'}},
                {'digest': 'sha256:arm', 'platform': {'os': 'linux', 'architecture': 'arm64'}},
            ]
        }
        arm_manifest = {'layers': [{'digest': 'sha256:layer1'}]}
        with mock.patch.object(registry, 'manifest', return_value=('sha256:arm', arm_manifest)) as mocked:
            result = registry.platform_manifest('ghcr.io', 'org/app', 'sha256:idx', 'arm64', index=index)
        self.assertEqual(result, arm_manifest)
        mocked.assert_called_once_with('ghcr.io', 'org/app', 'sha256:arm')


class AuthAndRedirectTests(unittest.TestCase):
    def tearDown(self):
        registry._tokens.clear()

    def test_drop_auth_on_cross_host_redirect(self):
        handler = registry._DropAuthOnRedirect()
        req = urllib.request.Request(
            'https://registry-1.docker.io/v2/library/postgres/blobs/sha256:abc',
            headers={'Authorization': 'Bearer secret'},
        )
        cross_host = handler.redirect_request(
            req, None, 307, 'Temporary Redirect', {}, 'https://cdn.example.com/blob?sig=1'
        )
        self.assertIsNotNone(cross_host)
        self.assertIsNone(cross_host.get_header('Authorization'))

        same_host = handler.redirect_request(
            req, None, 307, 'Temporary Redirect', {}, 'https://registry-1.docker.io/v2/other'
        )
        self.assertIsNotNone(same_host)
        self.assertEqual(same_host.get_header('Authorization'), 'Bearer secret')

    def test_open_refreshes_expired_token_once_on_401(self):
        registry._tokens[('docker.io', 'library/alpine')] = 'expired'
        seen_auth = []

        def fake_open(req, timeout=300):
            seen_auth.append(req.get_header('Authorization'))
            if len(seen_auth) == 1:
                raise urllib.error.HTTPError(req.full_url, 401, 'Unauthorized', {}, io.BytesIO(b''))
            return io.BytesIO(json.dumps({'ok': True}).encode())

        def fake_urlopen(req, timeout=60):
            return io.BytesIO(json.dumps({'token': 'fresh'}).encode())

        with mock.patch.object(registry._opener, 'open', side_effect=fake_open), \
             mock.patch.object(urllib.request, 'urlopen', side_effect=fake_urlopen):
            with registry._open('docker.io', 'library/alpine', 'manifests/latest') as response:
                self.assertEqual(json.load(response), {'ok': True})
        self.assertEqual(seen_auth, ['Bearer expired', 'Bearer fresh'])
        self.assertEqual(registry._tokens[('docker.io', 'library/alpine')], 'fresh')

    def test_open_raises_if_refreshed_token_also_gets_401(self):
        registry._tokens[('docker.io', 'library/alpine')] = 'expired'

        def always_401(req, timeout=300):
            raise urllib.error.HTTPError(req.full_url, 401, 'Unauthorized', {}, io.BytesIO(b''))

        def fake_urlopen(req, timeout=60):
            return io.BytesIO(json.dumps({'token': 'fresh'}).encode())

        with mock.patch.object(registry._opener, 'open', side_effect=always_401) as mocked_open, \
             mock.patch.object(urllib.request, 'urlopen', side_effect=fake_urlopen):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                registry._open('docker.io', 'library/alpine', 'manifests/latest')
            ctx.exception.close()
        self.assertEqual(ctx.exception.code, 401)
        self.assertEqual(mocked_open.call_count, 2)


if __name__ == '__main__':
    unittest.main()
