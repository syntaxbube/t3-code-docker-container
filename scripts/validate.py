"""Validate the community store contract without an Umbrel host."""
from pathlib import Path
import re
import yaml

root = Path(__file__).resolve().parents[1]
store = yaml.safe_load((root / 'umbrel-app-store.yml').read_text())
app_dirs = sorted(p.parent for p in root.glob('*/umbrel-app.yml'))
assert len(app_dirs) == 33, [p.name for p in app_dirs]

# Host access beyond the app's own data folder is opt-in per app, so a new grant is a visible change.
# Mounting the Docker socket with :ro does not stop writes on Linux; it is still root-equivalent.
DOCKER_SOCKET = '/var/run/docker.sock:/var/run/docker.sock'
DOCKER_SOCKET_RO = DOCKER_SOCKET + ':ro'
DOWNLOADS = '${UMBREL_ROOT}/data/storage/downloads'
EXTRA_ACCESS = {
    't3code-minecraft-server-manager': {'panel': {'volumes': [DOCKER_SOCKET]}, 'shutdown': {'volumes': [DOCKER_SOCKET]}},
    't3code-pufferpanel': {'panel': {'volumes': [DOCKER_SOCKET]}, 'shutdown': {'volumes': [DOCKER_SOCKET]}},
    't3code-pelican-panel': {'wings': {'volumes': [DOCKER_SOCKET], 'ports': ['8869:8869', '8870:8870']},
                             'shutdown': {'volumes': [DOCKER_SOCKET]}},
    't3code-dozzle': {'web': {'volumes': [DOCKER_SOCKET_RO]}},
    't3code-beszel': {'agent': {'volumes': [DOCKER_SOCKET_RO], 'network_mode': 'host'}},
    't3code-dashdot': {'web': {'volumes': ['/:/mnt/host:ro'], 'privileged': True}},
    't3code-scrutiny': {'web': {'volumes': ['/run/udev:/run/udev:ro'], 'privileged': True}},
    't3code-prometheus': {'node_exporter': {'volumes': ['/:/host:ro,rslave'], 'network_mode': 'host'}},
    't3code-valheim': {'server': {'ports': ['2456-2457:2456-2457/udp']}},
    't3code-gamevault': {'server': {'volumes': [DOWNLOADS + '/games:/files']}},
    't3code-kavita': {'web': {'volumes': [DOWNLOADS + ':/downloads']}},
    't3code-unmanic': {'web': {'volumes': [DOWNLOADS + ':/library']}},
    # The edge proxy and pairing helper share the server's namespace to reach it on loopback;
    # docker_bridge exposes host Docker and private bot-desktop viewer ports to uid 1000 over
    # 0600 Unix sockets; shutdown supplies the static docker CLI and stops sibling desktops.
    't3code-dusk-bot': {
        'docker_bridge': {'volumes': [DOCKER_SOCKET], 'network_mode': 'host'},
        'edge': {'network_mode': 'service:server'},
        'pairing': {'network_mode': 'service:server'},
        'shutdown': {'volumes': [DOCKER_SOCKET]},
    },
}
CATEGORIES = {'files', 'bitcoin', 'networking', 'developer', 'media', 'social', 'ai', 'automation', 'finance', 'crypto'}

ports = {}
for app_dir in app_dirs:
    app_id = app_dir.name
    app = yaml.safe_load((app_dir / 'umbrel-app.yml').read_text())
    compose_text = (app_dir / 'docker-compose.yml').read_text()
    compose = yaml.safe_load(compose_text)
    assert app['id'] == app_id and app_id.startswith(store['id'] + '-'), app_id
    # 2.0 adds requiresHttps (umbrelOS 2.0+); Paperclip's setup needs a secure browser context.
    assert app['manifestVersion'] in (1, 2.0) and isinstance(app['version'], str), app_id
    assert app.get('requiresHttps', False) is False or app['manifestVersion'] == 2.0, app_id
    for key in ['name', 'tagline', 'icon', 'description', 'developer', 'website', 'repo', 'support', 'submitter']:
        assert app.get(key), f'{app_id}: missing {key}'
    assert app['category'] in CATEGORIES, f'{app_id}: category {app["category"]}'
    assert app['port'] not in ports, f'{app_id}: port {app["port"]} already used by {ports.get(app["port"])}'
    ports[app['port']] = app_id
    if '${APP_PASSWORD}' in compose_text or app.get('defaultPassword') == '$APP_PASSWORD':
        assert app.get('deterministicPassword') is True, f'{app_id}: APP_PASSWORD needs deterministicPassword'
    services = compose['services']
    proxy_host = services['app_proxy']['environment']['APP_HOST']
    service_name = proxy_host.removeprefix(f'{app_id}_').removesuffix('_1')
    assert proxy_host == f'{app_id}_{service_name}_1' and service_name in services, proxy_host
    for env_setting in app.get('environment', []):
        assert set(env_setting['services']) <= set(services), f'{app_id}: {env_setting["name"]}'
    extra = EXTRA_ACCESS.get(app_id, {})
    for name, service in services.items():
        if name == 'app_proxy':
            continue
        allowed = extra.get(name, {})
        assert re.fullmatch(r'\S+:[\w.-]+@sha256:[0-9a-f]{64}', service['image']), f'{app_id}/{name}: pin tag and digest'
        assert 'cap_add' not in service, f'{app_id}/{name}'
        for key in ['ports', 'privileged', 'network_mode']:
            assert service.get(key) == allowed.get(key), f'{app_id}/{name}: {key} not allowed'
        for volume in service.get('volumes', []):
            if volume.startswith('${APP_DATA_DIR}/data'):
                folder = volume.split(':', 1)[0].replace('${APP_DATA_DIR}/', '')
                assert (app_dir / folder / '.gitkeep').exists() or folder == 'data', f'{app_id}: missing {folder}/.gitkeep'
            else:
                assert volume in allowed.get('volumes', []), f'{app_id}/{name}: volume {volume} not allowed'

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
assert re.fullmatch(r'ghcr\.io/syntaxbube/t3-code-docker-container:[\w.-]+@sha256:[0-9a-f]{64}', server['image'])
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
assert (root / app_id / 'data/.gitkeep').exists()

# Game panels run servers as sibling containers, so a sidecar must stop them when the app stops.
# Compose stops a service before the services it depends on. MSM and PufferPanel stop the sidecar
# first, so the panel records clean stops; Pelican stops Wings first, so it doesn't restart them.
for app_id, label, data_dir, (stops_first, stops_after) in [
    ('t3code-minecraft-server-manager', 'msm.id', '${APP_DATA_DIR}/data', ('shutdown', 'panel')),
    ('t3code-pufferpanel', 'pufferpanel.server', '${APP_DATA_DIR}/data/lib', ('shutdown', 'panel')),
    ('t3code-pelican-panel', 'Service=Pelican', '${APP_DATA_DIR}/data/wings/volumes', ('wings', 'shutdown')),
]:
    services = yaml.safe_load((root / app_id / 'docker-compose.yml').read_text())['services']
    shutdown = services['shutdown']
    assert re.fullmatch(r'docker:[\d.]+-cli@sha256:[0-9a-f]{64}', shutdown['image'])
    assert stops_after in services[stops_first]['depends_on'], app_id
    assert shutdown['environment']['DATA_DIR_HOST'] == data_dir
    assert shutdown['volumes'] == [DOCKER_SOCKET]
    script = shutdown['command'][0]
    assert 'trap stop_servers TERM' in script and 'docker stop' in script
    assert label in script or shutdown['environment'].get('SERVER_LABEL') == label

print(f'Store manifest and {len(app_dirs)} apps (metadata, proxy, persistence, pinned images): valid')
