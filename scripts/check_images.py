"""Check an app's pinned images before they reach the store.

  check_images.py APP [APP ...] [--boot] [--report FILE]
  check_images.py --changed BASE_REF [--boot] [--report FILE]

For each image:
  1. Architectures: the pinned digest includes linux/amd64 and linux/arm64 (unless amd64_only).
  2. 16 KB pages: no ARM64 executable or library has a LOAD segment that can't be mapped with
     16 KB pages (the Raspberry Pi 5 kernel default). Layers are streamed from the registry;
     nothing is pulled or extracted.
With --boot, the app is started with Docker Compose the way Umbrel would start it, and the
service behind Umbrel's app proxy must answer HTTP.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import fnmatch
import gzip
import http.client
import json
import multiprocessing
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import time

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import registry  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CONFIG = Path(__file__).resolve().parent / 'app-updates.yml'
PAGE = 16384
EM_AARCH64 = 183


def misaligned_segment(header, phdrs=None):
    """Describe the first LOAD segment that can't be mapped with 16 KB pages, or None.

    `header` is the start of a 64-bit little-endian AArch64 ELF file; when `phdrs` is None,
    it must include the program headers at `e_phoff`. Returns None for anything that is not
    such a file.
    """
    if len(header) < 64 or header[:4] != b'\x7fELF' or header[4] != 2 or header[5] != 1:
        return None
    if struct.unpack_from('<H', header, 18)[0] != EM_AARCH64:
        return None
    phoff = struct.unpack_from('<Q', header, 32)[0]
    phentsize, phnum = struct.unpack_from('<HH', header, 54)
    if phentsize < 24:
        return None
    if phdrs is None:
        phdrs = header[phoff:]
    for i in range(phnum):
        start = i * phentsize
        if start + 24 > len(phdrs):
            return None
        p_type, _, p_offset, p_vaddr = struct.unpack_from('<IIQQ', phdrs, start)
        if p_type == 1 and (p_offset - p_vaddr) % PAGE:
            return f'LOAD offset {p_offset:#x} vaddr {p_vaddr:#x}'
    return None


def _layer_stream(response, media_type):
    if 'zstd' in media_type:
        import zstandard  # only needed for zstd layers
        return zstandard.ZstdDecompressor().stream_reader(response)
    if 'gzip' in media_type or media_type.endswith('.tar.gz'):
        return gzip.GzipFile(fileobj=response)
    return response


def scan_layer(stream, ignore=()):
    """Scan one layer on its own, so layers can be scanned in any order; see merge_layers.

    Returns (problems, links, replaced, hidden, opaque). `links` maps hard links whose target has
    no problem in this layer to the paths to look up in the layers below.
    """
    current, links, replaced, hidden, opaque = {}, {}, set(), set(), set()
    with tarfile.open(fileobj=stream, mode='r|') as tar:
        for member in tar:
            path = member.name.removeprefix('./').lstrip('/')
            directory, _, name = path.rpartition('/')
            if name == '.wh..wh..opq':  # opaque directory: lower-layer children are hidden
                opaque.add(directory + '/' if directory else '')
                continue
            if name.startswith('.wh.'):
                hidden.add((directory + '/' if directory else '') + name[4:])
                continue
            replaced.add(path)
            current.pop(path, None)
            links.pop(path, None)
            if member.islnk():  # a hard link is the same file under another name
                target = member.linkname.removeprefix('./').lstrip('/')
                if not any(fnmatch.fnmatch(path, pattern) for pattern in ignore):
                    if target in current:
                        current[path] = current[target]
                    else:
                        links[path] = links.get(target, ()) + (target,)
                continue
            if not member.isreg() or member.size < 64:
                continue
            handle = tar.extractfile(member)
            header = handle.read(64)
            if (
                len(header) < 64
                or header[:4] != b'\x7fELF'
                or header[4] != 2
                or header[5] != 1
                or struct.unpack_from('<H', header, 18)[0] != EM_AARCH64
            ):
                continue
            # Program headers can sit anywhere; patchelf moves them to the end of the file.
            phoff = struct.unpack_from('<Q', header, 32)[0]
            phentsize, phnum = struct.unpack_from('<HH', header, 54)
            table_size = phentsize * phnum
            if phoff < 64 or phentsize < 24 or table_size == 0 or phoff + table_size > member.size:
                continue
            skip = phoff - 64
            while skip > 0:
                chunk = handle.read(min(skip, 65536))
                if not chunk:
                    break
                skip -= len(chunk)
            if skip > 0:
                continue
            phdrs = handle.read(table_size)
            problem = misaligned_segment(header, phdrs)
            if problem and not any(fnmatch.fnmatch(path, pattern) for pattern in ignore):
                current[path] = problem
    return current, links, replaced, hidden, opaque


def merge_layers(results):
    """Apply scan_layer results, lowest layer first, and return {path: problem} for the final image."""
    bad = {}
    for current, links, replaced, hidden, opaque in results:
        for path, targets in links.items():
            problem = next((bad[target] for target in targets if target in bad), None)
            if problem:
                current[path] = problem
        # Whiteouts only hide entries from lower layers, wherever they appear in this layer's
        # archive (OCI image spec), so this layer's own results are added last.
        bad = {
            path: problem for path, problem in bad.items()
            if path not in replaced
            and not any(path == h or path.startswith(h + '/') for h in hidden)
            and not any(path.startswith(prefix) for prefix in opaque)
        }
        bad.update(current)
    return bad


def scan_layers(layers, ignore=()):
    """Scan readable tar streams, lowest layer first; {path: problem} for the final image."""
    return merge_layers(scan_layer(stream, ignore) for stream in layers)


def _scan_blob(reg, repo, layer, ignore):
    with registry.open_blob(reg, repo, layer['digest']) as response:
        return scan_layer(_layer_stream(response, layer['mediaType']), ignore)


def scan_images(indexes, ignore=()):
    """{ref: {path: problem}} for the ARM64 images of {ref: index}.

    Decompressing takes most of the time, so layers are scanned in parallel processes.
    """
    layers = {}
    for ref, index in indexes.items():
        reg, repo, _, digest = registry.parse_ref(ref)
        manifest = registry.platform_manifest(reg, repo, digest, 'arm64', index=index)
        layers[ref] = [(reg, repo, layer) for layer in manifest['layers']]
    if not layers:
        return {}
    # Spawned, not forked: check_app calls this while another thread boots the app.
    with ProcessPoolExecutor(2 * (os.cpu_count() or 1), multiprocessing.get_context('spawn')) as pool:
        # The largest layers start first, so none is left to run alone at the end.
        order = sorted({(ref, i) for ref in layers for i in range(len(layers[ref]))},
                       key=lambda item: -layers[item[0]][item[1]][2].get('size', 0))
        futures = {(ref, i): pool.submit(_scan_blob, *layers[ref][i], ignore) for ref, i in order}
        return {ref: merge_layers(futures[ref, i].result() for i in range(len(layers[ref]))) for ref in layers}


def check_platforms(ref, amd64_only, index=None):
    if index is None:
        reg, repo, _, digest = registry.parse_ref(ref)
        _, index = registry.manifest(reg, repo, digest)
    found = registry.platforms(index)
    need = {'amd64'} if amd64_only else {'amd64', 'arm64'}
    missing = need - found if found else need - {'amd64'}  # single-arch manifests are assumed AMD64
    return found or {'single-arch'}, missing


def umbrel_env(app, workdir):
    """Environment umbrelOS provides to an app, plus whatever its exports.sh adds."""
    app_data = workdir / 'app-data' / app
    shutil.copytree(ROOT / app, app_data, ignore=shutil.ignore_patterns('.gitkeep'))
    (workdir / 'umbrel' / 'data' / 'storage' / 'downloads').mkdir(parents=True)
    for path in [app_data, workdir / 'umbrel']:
        for sub in [path, *path.rglob('*')]:
            if sub.is_dir():
                sub.chmod(0o777)  # Umbrel creates these for its own user; containers use various UIDs
    env = dict(os.environ, APP_ID=app, APP_DATA_DIR=str(app_data), UMBREL_ROOT=str(workdir / 'umbrel'),
               APP_PASSWORD='ci-test-password-1234', APP_SEED='0' * 64, DEVICE_HOSTNAME='umbrel',
               DEVICE_DOMAIN_NAME='umbrel.local', APP_DOMAIN='umbrel.local', APP_HIDDEN_SERVICE='not-enabled.onion',
               # Docker's default bridge; umbrelOS uses its app network's gateway, 10.21.0.1.
               GATEWAY_IP='172.17.0.1')
    exports = ROOT / app / 'exports.sh'
    if exports.exists():
        out = subprocess.run(['bash', '-c', f'set -a; . "{exports}"; env -0'], env=env, check=True,
                             capture_output=True).stdout
        env = dict(item.split('=', 1) for item in out.decode().split('\0') if '=' in item)
    return env


def probe_often(services):
    """Run the health checks other services wait for every second during startup.

    Docker otherwise waits a whole interval (often 10 seconds) before the first probe.
    """
    for service in services.values():
        needs = service.get('depends_on')
        for name, need in needs.items() if isinstance(needs, dict) else ():
            check = services[name].get('healthcheck')
            if need.get('condition') == 'service_healthy' and check:
                check.setdefault('start_period', check.get('interval', '30s'))
                check['start_interval'] = '1s'


def boot(app, timeout=300):
    """Start the app like Umbrel does and wait for the proxied service to answer HTTP."""
    manifest = yaml.safe_load((ROOT / app / 'umbrel-app.yml').read_text())
    compose = yaml.safe_load((ROOT / app / 'docker-compose.yml').read_text())
    proxy = compose['services'].pop('app_proxy')['environment']
    for setting in manifest.get('environment', []):  # umbrelOS injects app settings into these services
        for service in setting['services']:
            env = compose['services'][service].setdefault('environment', {})
            value = str(setting.get('default', ''))
            if isinstance(env, list):
                env.append(f'{setting["name"]}={value}')
            else:
                env.setdefault(setting['name'], value)
    probe_often(compose['services'])
    workdir = Path(tempfile.mkdtemp(prefix=f'{app}-'))
    compose_file = workdir / 'docker-compose.yml'
    env = base = None
    def logs():
        return subprocess.run(base + ['logs', '--tail', '60'], env=env, capture_output=True, text=True).stdout[-6000:]

    try:
        env = umbrel_env(app, workdir)
        compose_file.write_text(yaml.safe_dump(compose, sort_keys=False))
        # --compatibility names containers <project>_<service>_1, as umbrelOS does; apps rely on it.
        base = ['docker', 'compose', '--compatibility', '-p', app, '-f', str(compose_file)]
        container = proxy['APP_HOST']
        started = subprocess.run(base + ['up', '-d', '--quiet-pull'], env=env, capture_output=True, text=True)
        if started.returncode:
            return False, f'docker compose up failed\n\n{started.stderr[-3000:]}\n{logs()}'
        deadline, last = time.time() + timeout, 'no answer'
        while time.time() < deadline:
            ip = subprocess.run(['docker', 'inspect', '-f', '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}',
                                 container], capture_output=True, text=True).stdout.split()
            if ip:
                url = f'http://{ip[0]}:{proxy["APP_PORT"]}/'
                conn = http.client.HTTPConnection(ip[0], int(proxy['APP_PORT']), timeout=10)
                try:
                    conn.request('GET', '/')
                    response = conn.getresponse()
                    if response.status < 500:
                        return True, f'{url} answered HTTP {response.status}'
                    last = f'HTTP {response.status}'
                except (http.client.HTTPException, OSError) as error:
                    last = str(error)
                finally:
                    conn.close()
            time.sleep(0.5)
        return False, f'{container}:{proxy["APP_PORT"]} did not answer within {timeout}s ({last})\n\n{logs()}'
    finally:
        if base is not None:
            # The data is thrown away, so there is nothing to shut down cleanly.
            subprocess.run(base + ['down', '-v', '--timeout', '0'], env=env, capture_output=True)
        shutil.rmtree(workdir, ignore_errors=True)


def changed_apps(base_ref):
    names = subprocess.run(['git', 'diff', '--name-only', f'{base_ref}...HEAD'], cwd=ROOT,
                           capture_output=True, text=True, check=True).stdout.split()
    apps = {name.split('/', 1)[0] for name in names if name.startswith('t3code-') and '/' in name}
    if CONFIG.relative_to(ROOT).as_posix() in names:
        # The checks read only apps.<id>; image tag rules matter to the updater alone.
        base = subprocess.run(['git', 'show', f'{base_ref}:{CONFIG.relative_to(ROOT).as_posix()}'], cwd=ROOT,
                              capture_output=True, text=True)
        old = (yaml.safe_load(base.stdout) or {}).get('apps', {}) if base.returncode == 0 else {}
        new = yaml.safe_load(CONFIG.read_text())['apps']
        apps |= {app for app in old.keys() | new.keys() if old.get(app) != new.get(app)}
    return sorted(app for app in apps if app != 't3code-t3-code' and (ROOT / app / 'docker-compose.yml').exists())


def check_app(app, config, do_boot):
    # Booting mostly waits for downloads and the app, so it runs alongside the scan.
    with ThreadPoolExecutor(1) as background:
        booting = background.submit(boot, app) if do_boot else None
        ok, lines = check_app_images(app, config)
        if booting:
            booted, detail = booting.result()
            ok &= booted
            if booted:
                lines.append(f'- ✅ boot: {detail}')
            else:
                lines += [f'- ❌ boot: {detail.splitlines()[0]}', '', '<details><summary>Logs</summary>', '', '```',
                          '\n'.join(detail.splitlines()[2:]), '```', '</details>']
    return ok, '\n'.join(lines) + '\n'


def check_app_images(app, config):
    settings = config['apps'].get(app, {})
    amd64_only = settings.get('amd64_only')
    ignore = tuple(settings.get('scan_ignore', ()))
    images = {name: svc['image'] for name, svc in
              yaml.safe_load((ROOT / app / 'docker-compose.yml').read_text())['services'].items() if 'image' in svc}
    lines, ok = [f'### {app}', ''], True
    indexes, checked = {}, {}
    for ref in dict.fromkeys(images.values()):
        reg, repo, _, digest = registry.parse_ref(ref)
        _, indexes[ref] = registry.manifest(reg, repo, digest)
        checked[ref] = check_platforms(ref, amd64_only, index=indexes[ref])
    problems = {} if amd64_only else scan_images(
        {ref: index for ref, index in indexes.items() if not checked[ref][1]}, ignore)
    for service, ref in images.items():
        short = ref.split('@')[0]
        found, missing = checked[ref]
        bad = problems.get(ref)
        if missing:
            ok = False
            lines.append(f'- ❌ `{service}` `{short}`: missing {", ".join(sorted(missing))} (has {", ".join(sorted(found))})')
            continue
        if amd64_only:
            lines.append(f'- ✅ `{service}` `{short}`: AMD64 (this app is AMD64 only; ARM64 scan skipped)')
            continue
        if bad:
            ok = False
            lines.append(f'- ❌ `{service}` `{short}`: {len(bad)} ARM64 file(s) cannot load with 16 KB pages (Raspberry Pi 5):')
            lines += [f'  - `{path}`: {problem}' for path, problem in sorted(bad.items())[:15]]
        else:
            lines.append(f'- ✅ `{service}` `{short}`: AMD64 + ARM64, every ARM64 binary loads with 16 KB pages')
    return ok, lines


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('apps', nargs='*')
    parser.add_argument('--changed', metavar='BASE_REF')
    parser.add_argument('--boot', action='store_true')
    parser.add_argument('--report', type=Path)
    parser.add_argument('--list', action='store_true', help='print the apps that would be checked as JSON')
    args = parser.parse_args()
    apps = changed_apps(args.changed) if args.changed else args.apps
    if args.list:
        print(json.dumps(apps))
        return
    config = yaml.safe_load(CONFIG.read_text())
    all_ok, report = True, []
    for app in apps:
        ok, text = check_app(app, config, args.boot)
        all_ok &= ok
        report.append(text)
        print(text, flush=True)
    if args.report:
        args.report.write_text('\n'.join(report))
    sys.exit(0 if all_ok else 1)


if __name__ == '__main__':
    main()
