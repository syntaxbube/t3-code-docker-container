# SPDX-License-Identifier: MIT
# Copyright (c) 2026 syntaxbube
"""Boot the Mem0 app with freshly built images and use it the way its owner would.

  mem0_smoke.py SERVER_IMAGE DASHBOARD_IMAGE VERSION

Starts t3code-mem0/docker-compose.yml as umbrelOS would (check_images.umbrel_env), with the
given images in place of the pinned ones and a stand-in for the OpenAI API, so no provider
account is needed. Then, through the edge proxy that Umbrel's app proxy talks to, it goes
through the setup wizard's requests, signs in to the dashboard, creates an API key, adds and
searches a memory with it, and checks that everything is still there after the containers
are recreated.
"""
import http.client
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_images import ROOT, umbrel_env  # noqa: E402

APP = 't3code-mem0'
EMAIL = 'owner@example.com'
PASSWORD = 'smoke-test-password'
MEMORY = 'Loves green tea'
# The address a browser uses for the app on Umbrel; redirects must keep it.
HOST = 'umbrel.local:8871'
# The only API routes that answer without a key or sign-in. Umbrel's login covers register;
# the rest of /mem0-api relies on Mem0's own auth.
PUBLIC_ROUTES = {('GET', '/auth/setup-status'), ('POST', '/auth/register'),
                 ('POST', '/auth/login'), ('POST', '/auth/refresh')}

# OpenAI stand-in: embeddings are hashed bags of words (so related texts are close), and every
# chat completion extracts the same memory, in the JSON shape mem0's add() asks for.
FAKE_OPENAI = r'''
import base64, hashlib, json, math, re, struct, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

def embed(text):
    vector = [0.0] * 1536
    for word in re.findall(r"[a-z]+", text.lower()):
        vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % 1536] += 1.0
    norm = math.sqrt(sum(v * v for v in vector)) or 1.0
    return [v / norm for v in vector]

class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        if self.path.endswith("/embeddings"):
            inputs = body["input"] if isinstance(body["input"], list) else [body["input"]]
            data = []
            for i, text in enumerate(inputs):
                vector = embed(text)
                if body.get("encoding_format") == "base64":
                    vector = base64.b64encode(struct.pack("<%df" % len(vector), *vector)).decode()
                data.append({"object": "embedding", "index": i, "embedding": vector})
            out = {"object": "list", "data": data, "model": body.get("model"),
                   "usage": {"prompt_tokens": 1, "total_tokens": 1}}
        elif self.path.endswith("/chat/completions"):
            content = json.dumps({"memory": [{"text": "MEMORY"}]})
            out = {"id": "chatcmpl-smoke", "object": "chat.completion", "created": int(time.time()),
                   "model": body.get("model"),
                   "choices": [{"index": 0, "finish_reason": "stop",
                                "message": {"role": "assistant", "content": content}}],
                   "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}
        else:
            self.send_error(404)
            return
        payload = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
'''.replace('MEMORY', MEMORY)


class Edge:
    """HTTP client for the edge container, without following redirects."""

    def __init__(self, host):
        self.host = host

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection(self.host, 8080, timeout=120)
        headers = {'host': HOST, **(headers or {})}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers['content-type'] = 'application/json'
        try:
            conn.request(method, path, body=data, headers=headers)
            response = conn.getresponse()
            raw = response.read()
        finally:
            conn.close()
        try:
            parsed = json.loads(raw)
        except ValueError:
            parsed = raw.decode(errors='replace')
        return response.status, response.headers, parsed


def redirects_to(status, headers, path):
    location = headers.get('location', '')
    return status in (301, 302, 303, 307, 308) and location in (path, f'http://{HOST}{path}')


def check(condition, message):
    if not condition:
        raise AssertionError(message)
    print(f'ok: {message}', flush=True)


def wait_for_edge(timeout=420):
    deadline, last = time.time() + timeout, 'no answer'
    while time.time() < deadline:
        ip = subprocess.run(['docker', 'inspect', '-f', '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}',
                             f'{APP}_edge_1'], capture_output=True, text=True).stdout.split()
        if ip:
            try:
                status, _, _ = Edge(ip[0]).request('GET', '/api/health')
                if status == 200:
                    return Edge(ip[0])
                last = f'HTTP {status}'
            except OSError as error:
                last = str(error)
        time.sleep(5)
    raise AssertionError(f'the edge proxy did not answer within {timeout}s ({last})')


def sign_in(edge):
    status, _, tokens = edge.request('POST', '/mem0-api/auth/login', {'email': EMAIL, 'password': PASSWORD})
    check(status == 200 and tokens.get('access_token'), f'sign in through /mem0-api/auth/login (HTTP {status})')
    return tokens


def main():
    server_image, dashboard_image, version = sys.argv[1:4]
    installed = subprocess.run(['docker', 'run', '--rm', '--entrypoint', 'pip', server_image, 'show', 'mem0ai'],
                               capture_output=True, text=True, check=True).stdout
    check(f'Version: {version}\n' in installed, f'the server image has mem0ai {version}')
    # The workflow copies upstream's LICENSE into both build contexts; assert it landed in-image.
    for image, path in ((server_image, '/app/LICENSE'), (dashboard_image, '/app/public/LICENSE')):
        lic = subprocess.run(['docker', 'run', '--rm', '--entrypoint', 'cat', image, path],
                             capture_output=True, text=True, check=True).stdout
        check('Apache License' in lic and 'Version 2.0' in lic, f'{path} in {image} has the Apache-2.0 text')

    compose = yaml.safe_load((ROOT / APP / 'docker-compose.yml').read_text())
    compose['services'].pop('app_proxy')
    compose['services']['server']['image'] = server_image
    compose['services']['dashboard']['image'] = dashboard_image
    compose['services']['server']['environment']['OPENAI_BASE_URL'] = f'http://{APP}_fakeai_1:8000/v1'
    workdir = Path(tempfile.mkdtemp(prefix='mem0-smoke-'))
    (workdir / 'fake_openai.py').write_text(FAKE_OPENAI)
    compose['services']['fakeai'] = {
        'image': server_image, 'user': '1000:1000', 'command': ['python', '/fake/fake_openai.py'],
        'volumes': [f'{workdir}/fake_openai.py:/fake/fake_openai.py:ro'],
    }
    compose_file = workdir / 'docker-compose.yml'
    compose_file.write_text(yaml.safe_dump(compose, sort_keys=False))
    env = umbrel_env(APP, workdir)
    for keep in (ROOT / APP).rglob('.gitkeep'):  # umbrelOS installs them; Postgres must cope
        (Path(env['APP_DATA_DIR']) / keep.relative_to(ROOT / APP)).touch()
    base = ['docker', 'compose', '--compatibility', '-p', APP, '-f', str(compose_file)]
    ok = False
    try:
        subprocess.run(base + ['up', '-d', '--quiet-pull'], env=env, check=True)
        edge = wait_for_edge()

        status, headers, _ = edge.request('GET', '/')
        check(redirects_to(status, headers, '/setup'), f'a new install opens the setup wizard ({status} {headers.get("location")})')
        status, _, setup = edge.request('GET', '/mem0-api/auth/setup-status')
        check(status == 200 and setup == {'needsSetup': True}, 'the API answers under /mem0-api')

        # Umbrel's login guards /mem0-api/auth/register by path. The server decodes %2F and %5C,
        # so the edge must refuse them, or an encoded path would reach register unguarded.
        for path in ('/mem0-api/auth%2Fregister', '/mem0-api/auth%2fregister', '/mem0-api/auth%5Cregister'):
            status, _, _ = edge.request('POST', path, {'name': 'Intruder', 'email': 'intruder@example.com',
                                                       'password': 'intruder-password'})
            check(status == 400, f'the edge refuses the encoded path {path} (HTTP {status})')
        status, _, setup = edge.request('GET', '/mem0-api/auth/setup-status?next=a%2Fb')
        check(status == 200 and setup == {'needsSetup': True}, 'an encoded slash in a query string still works')

        # Everything under /mem0-api but register skips Umbrel's login, so Mem0 itself must
        # refuse anonymous callers on every route but the sign-in ones. This catches an update
        # that adds an open route.
        status, _, spec = edge.request('GET', '/mem0-api/openapi.json')
        check(status == 200 and spec.get('paths'), 'the API publishes its routes')
        open_routes = []
        for path, methods in spec['paths'].items():
            for method in methods:
                if (method.upper(), path) in PUBLIC_ROUTES:
                    continue
                concrete = re.sub(r'\{[^}]+\}', 'user', path)
                status, _, _ = edge.request(method.upper(), f'/mem0-api{concrete}')
                if status != 401:
                    open_routes.append(f'{method.upper()} {path}: HTTP {status}')
        check(not open_routes, f'every route but sign-in needs a key or a sign-in {open_routes}')

        # Setup wizard, step 1: the admin account.
        status, _, tokens = edge.request('POST', '/mem0-api/auth/register',
                                         {'name': 'Owner', 'email': EMAIL, 'password': PASSWORD})
        check(status == 200 and tokens.get('refresh_token'), f'the wizard creates the admin (HTTP {status})')
        status, _, _ = edge.request('POST', '/mem0-api/auth/register',
                                    {'name': 'Second', 'email': 'second@example.com', 'password': PASSWORD})
        check(status == 403, f'registration closes once the admin exists (HTTP {status})')
        status, headers, _ = edge.request('PUT', '/api/auth/refresh', {'refresh_token': tokens['refresh_token']})
        cookie = headers.get('set-cookie', '')
        check(status == 200 and cookie.startswith('mem0_refresh_token='), 'the dashboard stores the sign-in cookie')
        check('secure' not in cookie.lower(), 'the sign-in cookie works over plain HTTP (no Secure flag)')
        cookie = cookie.split(';', 1)[0]
        status, headers, refreshed = edge.request('POST', '/api/auth/refresh', headers={'cookie': cookie})
        check(status == 200 and refreshed.get('access_token'), 'the dashboard renews the sign-in through the server')
        cookie = headers.get('set-cookie', '').split(';', 1)[0]  # each renewal replaces the token
        check(cookie.startswith('mem0_refresh_token='), 'the renewal stores a new sign-in cookie')
        auth = {'authorization': f'Bearer {tokens["access_token"]}'}

        # Setup wizard, step 2: it asks for a key only if the server reports none.
        status, _, current = edge.request('GET', '/mem0-api/configure', headers=auth)
        current = current.get('effective_config') or current.get('config') or current
        check(status == 200 and not current['llm']['config'].get('api_key'),
              f'a new install has no AI key, so the wizard asks for one (HTTP {status}: {str(current)[:300]})')
        # The wizard saves the provider, with its key used for the model and for embeddings.
        provider = {'version': 'v1.1',
                    'llm': {'provider': 'openai', 'config': {'model': 'gpt-5-mini', 'api_key': 'sk-smoke'}},
                    'embedder': {'provider': 'openai',
                                 'config': {'model': 'text-embedding-3-small', 'api_key': 'sk-smoke'}}}
        status, _, body = edge.request('POST', '/mem0-api/configure', provider, auth)
        check(status == 200, f'the wizard saves the AI provider (HTTP {status}: {str(body)[:300]})')

        status, headers, _ = edge.request('GET', '/setup')
        check(redirects_to(status, headers, '/login'), f'the wizard closes once set up ({status} {headers.get("location")})')
        status, _, page = edge.request('GET', '/login')
        check(status == 200 and '<html' in page, 'the dashboard serves its sign-in page')
        status, _, page = edge.request('GET', '/dashboard/memories', headers={'cookie': cookie})
        check(status == 200 and '<html' in page, 'a signed-in browser opens the memories page')
        found = subprocess.run(base + ['exec', '-T', 'dashboard', 'grep', '-rlF', '"/mem0-api', '.next/static'],
                               env=env, capture_output=True, text=True).stdout
        check(found.strip(), 'the dashboard\'s browser code calls the API at /mem0-api')

        status, _, key = edge.request('POST', '/mem0-api/api-keys', {'label': 'smoke'}, auth)
        check(status == 201 and key.get('key'), f'create an API key (HTTP {status})')
        api = {'x-api-key': key['key']}

        status, _, added = edge.request('POST', '/mem0-api/memories', {
            'messages': [{'role': 'user', 'content': 'I drink green tea every morning.'}], 'user_id': 'alice'}, api)
        check(status == 200 and MEMORY in json.dumps(added), f'add a memory with the API key (HTTP {status}: {str(added)[:300]})')
        status, _, results = edge.request('POST', '/mem0-api/search',
                                          {'query': 'green tea', 'filters': {'user_id': 'alice'}}, api)
        check(status == 200 and MEMORY in json.dumps(results), f'search finds it (HTTP {status}: {str(results)[:300]})')
        status, _, _ = edge.request('GET', '/mem0-api/memories?user_id=alice')
        check(status == 401, f'the API refuses requests without a key (HTTP {status})')
        status, _, docs = edge.request('GET', '/mem0-api/docs')
        check(status == 200 and '/mem0-api/openapi.json' in docs, 'the API docs load under /mem0-api')
        status, headers, _ = edge.request('GET', '/mem0-api')
        check(redirects_to(status, headers, '/mem0-api/docs'), '/mem0-api leads to the docs')

        # An app update or restart recreates the containers; the data folders must keep everything.
        subprocess.run(base + ['down', '--timeout', '30'], env=env, check=True)
        subprocess.run(base + ['up', '-d', '--quiet-pull'], env=env, check=True)
        edge = wait_for_edge()
        status, _, setup = edge.request('GET', '/mem0-api/auth/setup-status')
        check(status == 200 and setup == {'needsSetup': False}, 'the admin account survives recreation')
        sign_in(edge)
        status, _, results = edge.request('POST', '/mem0-api/search',
                                          {'query': 'green tea', 'filters': {'user_id': 'alice'}}, api)
        check(status == 200 and MEMORY in json.dumps(results),
              f'the API key, provider settings and memory survive recreation (HTTP {status}: {str(results)[:300]})')
        ok = True
    finally:
        if not ok:
            print(subprocess.run(base + ['logs', '--tail', '80'], env=env, capture_output=True, text=True).stdout)
        subprocess.run(base + ['down', '-v', '--timeout', '30'], env=env, capture_output=True)
        shutil.rmtree(workdir, ignore_errors=True)


if __name__ == '__main__':
    main()
