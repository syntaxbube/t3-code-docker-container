# SPDX-License-Identifier: MIT
# Copyright (c) 2026 syntaxbube
"""Minimal client for Docker Hub, GHCR and lscr.io (served from GHCR).

Anonymous by default. In CI, GHCR_TOKEN (the workflow token) raises GHCR's rate limits.
"""
import base64
import functools
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

ACCEPT_INDEX = ', '.join([
    'application/vnd.oci.image.index.v1+json',
    'application/vnd.docker.distribution.manifest.list.v2+json',
    'application/vnd.oci.image.manifest.v1+json',
    'application/vnd.docker.distribution.manifest.v2+json',
])
_tokens = {}


class _DropAuthOnRedirect(urllib.request.HTTPRedirectHandler):
    """Blob downloads redirect to a CDN with a signed URL; sending the registry token there fails."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and urllib.parse.urlparse(newurl).netloc != urllib.parse.urlparse(req.full_url).netloc:
            new.remove_header('Authorization')
        return new


_opener = urllib.request.build_opener(_DropAuthOnRedirect)


def _with_retries(open_request, attempts=6):
    """Retry rate limits (429) and server errors, honouring Retry-After."""
    for attempt in range(attempts):
        try:
            return open_request()
        except urllib.error.HTTPError as error:
            if error.code != 429 and error.code < 500 or attempt == attempts - 1:
                raise
            delay = error.headers.get('Retry-After', '')
            time.sleep(min(int(delay), 120) if delay.isdigit() else 5 * 2 ** attempt)


def parse_ref(ref):
    """Split 'name:tag@sha256:...' into (registry, repository, tag, digest)."""
    name, _, digest = ref.partition('@')
    name, _, tag = name.rpartition(':') if ':' in name.rsplit('/', 1)[-1] else (name, '', '')
    first = name.split('/', 1)[0]
    if '.' in first or ':' in first:
        registry, repository = name.split('/', 1)
    else:
        registry, repository = 'docker.io', name
    if registry == 'docker.io' and '/' not in repository:
        repository = 'library/' + repository
    if registry == 'lscr.io':
        registry = 'ghcr.io'
    return registry, repository, tag or None, digest or None


def _endpoint(registry):
    return 'registry-1.docker.io' if registry == 'docker.io' else registry


def _token(registry, repository):
    key = (registry, repository)
    if key not in _tokens:
        if registry == 'docker.io':
            url = f'https://auth.docker.io/token?service=registry.docker.io&scope=repository:{repository}:pull'
        else:
            url = f'https://{registry}/token?scope=repository:{repository}:pull'
        headers = {}
        if registry == 'ghcr.io' and os.environ.get('GHCR_TOKEN'):
            credentials = base64.b64encode(f'token:{os.environ["GHCR_TOKEN"]}'.encode()).decode()
            headers['Authorization'] = 'Basic ' + credentials
        request = urllib.request.Request(url, headers=headers)
        with _with_retries(lambda: urllib.request.urlopen(request, timeout=60)) as response:
            _tokens[key] = json.load(response)['token']
    return _tokens[key]


def _open(registry, repository, path, accept=None):
    url = f'https://{_endpoint(registry)}/v2/{repository}/{path}'
    for attempt in range(2):
        headers = {'Authorization': 'Bearer ' + _token(registry, repository)}
        if accept:
            headers['Accept'] = accept
        request = urllib.request.Request(url, headers=headers)
        try:
            return _with_retries(lambda: _opener.open(request, timeout=300))
        except urllib.error.HTTPError as error:
            if error.code == 401 and attempt == 0:
                error.close()
                _tokens.pop((registry, repository), None)
                continue
            raise


def _hub_recent_tags(repository, pages=5):
    """Docker Hub's most recently updated tags. Its registry API rate-limits long tag lists, and
    new releases are always among the recent tags, so this reads Hub's own API instead."""
    tags = []
    url = f'https://hub.docker.com/v2/repositories/{repository}/tags?page_size=100&ordering=last_updated'
    for _ in range(pages):
        with _with_retries(lambda: urllib.request.urlopen(url, timeout=60)) as response:
            page = json.load(response)
        tags += [result['name'] for result in page.get('results', [])]
        url = page.get('next')
        if not url:
            break
    return tuple(tags)


@functools.lru_cache(maxsize=None)
def list_tags(registry, repository):
    """Tags of a repository: recent ones on Docker Hub, every tag elsewhere."""
    if registry == 'docker.io':
        return _hub_recent_tags(repository)
    tags, path = [], 'tags/list?n=1000'
    while path:
        with _open(registry, repository, path) as response:
            tags += json.load(response).get('tags') or []
            link = response.headers.get('Link', '')
        match = re.search(r'<([^>]+)>;\s*rel="next"', link)
        path = None
        if match:
            parsed = urllib.parse.urlparse(match[1])
            path = 'tags/list?' + parsed.query
    return tuple(tags)


def manifest(registry, repository, reference):
    """(digest, parsed manifest) for a tag or digest."""
    with _open(registry, repository, f'manifests/{reference}', ACCEPT_INDEX) as response:
        return response.headers['Docker-Content-Digest'], json.load(response)


def platforms(index):
    """Linux architectures in an image index; an empty set means a single-architecture manifest."""
    return {
        m['platform']['architecture'] + (('/' + m['platform']['variant']) if m['platform'].get('variant') and m['platform']['architecture'] != 'arm64' else '')
        for m in index.get('manifests', [])
        if m.get('platform', {}).get('os') == 'linux'
    }


def platform_manifest(registry, repository, index_digest, architecture, index=None):
    """The single-platform manifest for an architecture inside an index, or None."""
    if index is None:
        _, index = manifest(registry, repository, index_digest)
    if 'manifests' not in index:
        return index
    for entry in index['manifests']:
        platform = entry.get('platform', {})
        if platform.get('os') == 'linux' and platform.get('architecture') == architecture:
            return manifest(registry, repository, entry['digest'])[1]
    return None


def open_blob(registry, repository, digest):
    return _open(registry, repository, f'blobs/{digest}')
