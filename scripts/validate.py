"""Validate the community store contract without an Umbrel host."""
from pathlib import Path
import re
import yaml

root = Path(__file__).resolve().parents[1]
store = yaml.safe_load((root / 'umbrel-app-store.yml').read_text())
app_dirs = sorted(p.parent for p in root.glob('*/umbrel-app.yml'))
assert {p.name for p in app_dirs} == {'t3code-t3-code', 't3code-minecraft-server-manager'}, app_dirs

ports = {}
for app_dir in app_dirs:
    app_id = app_dir.name
    app = yaml.safe_load((app_dir / 'umbrel-app.yml').read_text())
    compose = yaml.safe_load((app_dir / 'docker-compose.yml').read_text())
    assert app['id'] == app_id and app_id.startswith(store['id'] + '-'), app_id
    assert app['manifestVersion'] == 1 and isinstance(app['version'], str), app_id
    for key in ['name', 'tagline', 'icon', 'description', 'developer', 'website', 'repo', 'support', 'submitter']:
        assert app.get(key), f'{app_id}: missing {key}'
    assert app['port'] not in ports, f'{app_id}: port {app["port"]} already used by {ports.get(app["port"])}'
    ports[app['port']] = app_id
    services = compose['services']
    proxy_host = services['app_proxy']['environment']['APP_HOST']
    service_name = proxy_host.removeprefix(f'{app_id}_').removesuffix('_1')
    assert proxy_host == f'{app_id}_{service_name}_1' and service_name in services, proxy_host
    for name, service in services.items():
        if name == 'app_proxy':
            continue
        assert '@sha256:' in service['image'], f'{app_id}/{name}: image must be pinned by digest'
        assert not any(key in service for key in ['ports', 'privileged', 'network_mode', 'cap_add']), f'{app_id}/{name}'
        for volume in service.get('volumes', []):
            source = volume.split(':', 1)[0]
            assert source.startswith('${APP_DATA_DIR}/') or volume == '/var/run/docker.sock:/var/run/docker.sock', volume

# T3 Code: no Docker socket, unprivileged user, password-gated setup page.
app_id = 't3code-t3-code'
app = yaml.safe_load((root / app_id / 'umbrel-app.yml').read_text())
services = yaml.safe_load((root / app_id / 'docker-compose.yml').read_text())['services']
assert app['storage'] == {'dataRoot': 'data'}
assert app['path'] == '/umbrel' and app['port'] == 3774
assert services['app_proxy']['environment'] == {'APP_HOST': f'{app_id}_server_1', 'APP_PORT': 8080}
server = services['server']
assert server['user'] == '1000:1000' and server['init']
assert server['environment']['APP_PASSWORD'] == '${APP_PASSWORD}'
assert server['volumes'] == ['${APP_DATA_DIR}/data/home:/home/node']
assert re.fullmatch(r'ghcr.io/syntaxbube/t3-code-docker-container:[\w.-]+(?:@sha256:[0-9a-f]{64})?', server['image'])
assert (root / app_id / 'data/home/.gitkeep').exists()

# Minecraft Server Manager: drives sibling containers, so DATA_DIR_HOST must be the host path of /data.
app_id = 't3code-minecraft-server-manager'
services = yaml.safe_load((root / app_id / 'docker-compose.yml').read_text())['services']
assert services['app_proxy']['environment'] == {'APP_HOST': f'{app_id}_panel_1', 'APP_PORT': 25564}
panel = services['panel']
assert re.fullmatch(r'ghcr.io/anefzaoui/minecraft-server-manager:v[\d.]+@sha256:[0-9a-f]{64}', panel['image'])
assert panel['volumes'] == ['${APP_DATA_DIR}/data:/data', '/var/run/docker.sock:/var/run/docker.sock']
assert panel['environment']['DATA_DIR_HOST'] == '${APP_DATA_DIR}/data'
assert panel['environment']['TRUST_PROXY'] == '1'
# Server containers are siblings, so a sidecar must stop them when the app stops.
shutdown = services['shutdown']
assert re.fullmatch(r'docker:[\d.]+-cli@sha256:[0-9a-f]{64}', shutdown['image'])
assert shutdown['depends_on'] == ['panel'] and shutdown['environment']['DATA_DIR_HOST'] == '${APP_DATA_DIR}/data'
assert shutdown['volumes'] == ['/var/run/docker.sock:/var/run/docker.sock']
assert 'trap stop_servers TERM' in shutdown['command'][0] and 'docker stop' in shutdown['command'][0]
assert (root / app_id / 'data/.gitkeep').exists()

print(f'Store manifest and {len(app_dirs)} apps (metadata, proxy, persistence, pinned images): valid')
