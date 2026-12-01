import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).parents[1] / 'scripts/docker_push.sh'

FAKE_DOCKER_PY = """#!/usr/bin/env python3
import json
import os
import sys
from pathlib import Path

calls_path = Path(os.environ['FAKE_DOCKER_CALLS'])
spec = json.loads(Path(os.environ['FAKE_DOCKER_SPEC']).read_text())

existing = calls_path.read_text().splitlines() if calls_path.exists() else []
attempt_idx = len(existing)
with calls_path.open('a', encoding='utf-8') as f:
    f.write(json.dumps(sys.argv[1:]) + '\\n')

entry = spec[attempt_idx] if attempt_idx < len(spec) else spec[-1]
if entry.get('stdout'):
    sys.stdout.write(entry['stdout'])
    sys.stdout.flush()
if entry.get('stderr'):
    sys.stderr.write(entry['stderr'])
    sys.stderr.flush()
sys.exit(entry.get('exit', 0))
"""


class DockerPushTests(unittest.TestCase):
    """Unit tests for scripts/docker_push.sh retry and fail-fast behavior."""

    def run_push(self, attempts, image='ghcr.io/example/app:sha-123-amd64', extra_env=None):
        """Run docker_push.sh against a scripted fake docker binary."""
        with tempfile.TemporaryDirectory() as tmp:
            tmpdir = Path(tmp)
            fake_docker = tmpdir / 'docker'
            fake_docker.write_text(FAKE_DOCKER_PY, encoding='utf-8')
            fake_docker.chmod(fake_docker.stat().st_mode | stat.S_IXUSR)

            spec_path = tmpdir / 'spec.json'
            spec_path.write_text(json.dumps(attempts), encoding='utf-8')
            calls_path = tmpdir / 'calls.jsonl'

            env = os.environ.copy()
            env.update({
                'DOCKER_BIN': str(fake_docker),
                'FAKE_DOCKER_SPEC': str(spec_path),
                'FAKE_DOCKER_CALLS': str(calls_path),
                'PUSH_RETRY_DELAY': '0',
            })
            if extra_env:
                env.update(extra_env)

            cmd = [str(SCRIPT)] if image is None else [str(SCRIPT), image]
            proc = subprocess.run(cmd, env=env, text=True, capture_output=True, check=False)
            calls = (
                [json.loads(line) for line in calls_path.read_text(encoding='utf-8').splitlines()]
                if calls_path.exists()
                else []
            )
            return proc, calls

    def test_succeeds_on_first_attempt(self):
        image = 'ghcr.io/example/app:sha-123-amd64'
        proc, calls = self.run_push(
            [{'exit': 0, 'stdout': 'sha-123-amd64: digest: sha256:abc size: 123\n'}],
            image=image,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(calls, [['push', image]])
        self.assertIn('digest: sha256:abc', proc.stdout)
        self.assertEqual(proc.stderr, '')

    def test_retries_unknown_blob_and_succeeds(self):
        image = 'ghcr.io/example/app:sha-123-amd64'
        digest_line = 'sha-123-amd64: digest: sha256:deadbeef size: 2841\n'
        proc, calls = self.run_push(
            [
                {'exit': 1, 'stdout': '5f70bf18a086: Layer already exists\n', 'stderr': 'unknown blob\n'},
                {'exit': 1, 'stdout': '5f70bf18a086: Layer already exists\n', 'stderr': 'unknown blob\n'},
                {'exit': 0, 'stdout': digest_line},
            ],
            image=image,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(calls, [['push', image]] * 3)
        self.assertIn(digest_line, proc.stdout)
        self.assertIn('Transient push failure', proc.stderr)
        self.assertIn('attempt 1/4', proc.stderr)
        self.assertIn('attempt 2/4', proc.stderr)

    def test_retries_other_transient_errors(self):
        image = 'ghcr.io/example/app:sha-123-arm64'
        proc, calls = self.run_push(
            [
                {'exit': 1, 'stderr': 'received unexpected HTTP status: 503 Service Unavailable\n'},
                {'exit': 1, 'stderr': 'unexpected EOF\n'},
                {'exit': 0, 'stdout': 'pushed ok\n'},
            ],
            image=image,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(calls, [['push', image]] * 3)
        self.assertIn('pushed ok', proc.stdout)

    def test_stops_after_max_attempts(self):
        image = 'ghcr.io/example/app:sha-123-amd64'
        proc, calls = self.run_push(
            [{'exit': 7, 'stderr': 'unknown blob\n'}],
            image=image,
            extra_env={'PUSH_MAX_ATTEMPTS': '3'},
        )
        self.assertEqual(proc.returncode, 7)
        self.assertEqual(calls, [['push', image]] * 3)

    def test_does_not_retry_permanent_errors(self):
        cases = [
            'denied: permission_denied\n',
            'unauthorized: authentication required\n',
            'An image does not exist locally with the tag: ghcr.io/example/app\n',
        ]
        for msg in cases:
            with self.subTest(msg=msg.strip()):
                proc, calls = self.run_push([{'exit': 1, 'stderr': msg}])
                self.assertEqual(proc.returncode, 1)
                self.assertEqual(len(calls), 1)

    def test_does_not_carry_transient_match_across_attempts(self):
        image = 'ghcr.io/example/app:sha-123-amd64'
        proc, calls = self.run_push(
            [
                {'exit': 1, 'stderr': 'unknown blob\n'},
                {'exit': 5, 'stderr': 'denied: permission_denied\n'},
            ],
            image=image,
        )
        self.assertEqual(proc.returncode, 5)
        self.assertEqual(calls, [['push', image]] * 2)

    def test_requires_image_argument(self):
        proc, calls = self.run_push([{'exit': 0}], image=None)
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(calls, [])
        self.assertIn('Supply an image', proc.stderr)


if __name__ == '__main__':
    unittest.main()
