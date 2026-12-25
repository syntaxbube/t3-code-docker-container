"""Find and apply upstream image updates for the store's apps (T3 Code has its own updater).

  update_apps.py check [--json]                 list apps with newer stable images
  update_apps.py apply APP [--summary FILE]     re-pin APP's images and bump its manifest
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import registry  # noqa: E402
import release_notes  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CONFIG = Path(__file__).resolve().parent / 'app-updates.yml'


def load_config():
    return yaml.safe_load(CONFIG.read_text())


def image_name(ref):
    """'repo:tag@sha256:...' -> 'repo' as written in the compose file."""
    name = ref.split('@', 1)[0]
    return name.rsplit(':', 1)[0] if ':' in name.rsplit('/', 1)[-1] else name


def image_tag(ref):
    name = ref.split('@', 1)[0]
    return name.rsplit(':', 1)[1] if ':' in name.rsplit('/', 1)[-1] else None


def version_key(version):
    return tuple(int(part) for part in version.split('.'))


def tag_version(rule, tag):
    match = re.fullmatch(rule['tags'], tag or '')
    return match['version'] if match else None


def newest_tag(rule, current_tag, tags):
    """The highest stable tag above the current one, or None. Never downgrades."""
    current = tag_version(rule, current_tag)
    if current is None:
        raise ValueError(f'current tag {current_tag!r} does not match {rule["tags"]!r}')
    best_tag, best_key = None, version_key(current)
    for tag in tags:
        version = tag_version(rule, tag)
        if version is None:
            continue
        key = version_key(version)
        if rule.get('same_major') and key[0] != version_key(current)[0]:
            continue
        if key > best_key:
            best_tag, best_key = tag, key
    return best_tag


def services(app, root=ROOT):
    compose = yaml.safe_load((root / app / 'docker-compose.yml').read_text())['services']
    return {name: svc['image'] for name, svc in compose.items() if 'image' in svc}


def bump_version(current, primary_version):
    """New primary release -> '<version>-umbrel.1'; only other images changed -> next revision."""
    if primary_version is not None:
        return f'{primary_version}-umbrel.1'
    match = re.fullmatch(r'(.+)-umbrel\.(\d+)', current)
    if not match:
        raise ValueError(f'unexpected package version {current!r}')
    return f'{match[1]}-umbrel.{int(match[2]) + 1}'


def find_updates(app, config, list_tags=registry.list_tags, root=ROOT):
    """[(service, old_ref, new_tag)] for every image in the app with a newer stable tag."""
    found = []
    for service, ref in services(app, root).items():
        rule = config['images'].get(image_name(ref))
        if rule is None:
            raise ValueError(f'{app}/{service}: no update rule for {image_name(ref)}')
        reg, repo, tag, _ = registry.parse_ref(ref)
        new_tag = newest_tag(rule, tag, list_tags(reg, repo))
        if new_tag:
            found.append((service, ref, new_tag))
    return found


def check(config):
    results = []
    for app, settings in sorted(config['apps'].items()):
        if settings.get('skip'):
            print(f'{app}: skipped ({settings["skip"]})', file=sys.stderr)
            continue
        updates = find_updates(app, config)
        if updates:
            results.append({'app': app, 'updates': [{'service': s, 'from': image_tag(r), 'to': t} for s, r, t in updates]})
            print(f'{app}: ' + ', '.join(f'{s} {image_tag(r)} -> {t}' for s, r, t in updates), file=sys.stderr)
    return results


def replace_manifest(text, version, notes):
    text, count = re.subn(r'^version: "[^"]+"$', f'version: "{version}"', text, flags=re.M)
    if count != 1:
        raise ValueError('expected exactly one version line')
    notes_text = '\n'.join(notes) if isinstance(notes, list) else notes
    block = release_notes.yaml_block(notes_text)
    text, count = re.subn(r'^releaseNotes:.*?(?=^\S)', lambda _: block, text, flags=re.M | re.S)
    if count != 1:
        raise ValueError('expected exactly one releaseNotes block')
    return text


def apply(
    app,
    config,
    list_tags=registry.list_tags,
    resolve=registry.manifest,
    fetch_releases=release_notes.fetch_releases,
    root=ROOT,
):
    """Re-pin the app's images to their newest tags by digest; returns a markdown summary."""
    settings = config['apps'][app]
    updates = find_updates(app, config, list_tags, root)
    if not updates:
        return None
    compose_path, manifest_path = root / app / 'docker-compose.yml', root / app / 'umbrel-app.yml'
    compose, manifest_text = compose_path.read_text(), manifest_path.read_text()
    counts = Counter(old_ref for _, old_ref, _ in updates)
    for old_ref, expected in counts.items():
        if compose.count(f'image: {old_ref}\n') != expected:
            service = next(s for s, ref, _ in updates if ref == old_ref)
            raise ValueError(f'{app}/{service}: image line not found {expected} time(s)')
    manifest = yaml.safe_load(manifest_text)
    resolved = {}
    old_primary_version, primary_version, lines = None, None, []
    for service, old_ref, new_tag in updates:
        if old_ref not in resolved:
            reg, repo, _, _ = registry.parse_ref(old_ref)
            digest, _ = resolve(reg, repo, new_tag)
            resolved[old_ref] = f'{image_name(old_ref)}:{new_tag}@{digest}'
        rule = config['images'][image_name(old_ref)]
        if service == settings['primary']:
            old_primary_version = tag_version(rule, image_tag(old_ref))
            primary_version = tag_version(rule, new_tag)
        lines.append((service, image_name(old_ref), image_tag(old_ref), new_tag))
    for old_ref, new_ref in resolved.items():
        compose = compose.replace(f'image: {old_ref}\n', f'image: {new_ref}\n')
    version = bump_version(str(manifest['version']), primary_version)
    primary_image = next((name for service, name, _, _ in lines if service == settings['primary']), None)
    seen_notes = {primary_image}
    bundled_updates = []
    for _, name, old, new in lines:
        if name not in seen_notes:
            seen_notes.add(name)
            bundled_updates.append((name, old, new))
    if primary_version:
        repo_slug = release_notes.github_repo(manifest.get('repo'))
        releases = fetch_releases(repo_slug, primary_version, old_primary_version) if repo_slug else []
        extra = [f'Also updated {name} from {old} to {new}.' for name, old, new in bundled_updates]
        notes_text = release_notes.format_release_notes(
            manifest['name'], primary_version, releases, extra_lines=extra
        )
    else:
        note_lines = [f'Updated the bundled images of {manifest["name"]}.']
        note_lines.extend(f'- {name}: {old} to {new}' for name, old, new in bundled_updates)
        notes_text = '\n'.join(note_lines)
    compose_path.write_text(compose)
    manifest_path.write_text(replace_manifest(manifest_text, version, notes_text))
    table = '\n'.join(f'| `{service}` | `{name}` | `{old}` | `{new}` |' for service, name, old, new in lines)
    return {
        # Identifies this exact update; a declined pull request is matched by it, not by the title,
        # which stays the same when only a database or sidecar moves on to another release.
        'key': ' '.join(sorted({f'{name}:{new}' for _, name, _, new in lines})),
        'app': app, 'name': manifest['name'], 'version': version,
        'title': f'Update {manifest["name"]} to {version}',
        'body': (
            f'| Service | Image | From | To |\n| --- | --- | --- | --- |\n{table}\n\n'
            f'## Release notes\n\n{notes_text}\n'
        ),
    }


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='command', required=True)
    check_cmd = sub.add_parser('check')
    check_cmd.add_argument('--json', action='store_true')
    apply_cmd = sub.add_parser('apply')
    apply_cmd.add_argument('app')
    apply_cmd.add_argument('--summary', type=Path)
    args = parser.parse_args()
    config = load_config()
    if args.command == 'check':
        results = check(config)
        print(json.dumps([r['app'] for r in results]) if args.json else json.dumps(results, indent=2))
    else:
        result = apply(args.app, config)
        if result is None:
            print(f'{args.app}: already up to date')
            return
        if args.summary:
            args.summary.write_text(json.dumps(result))
        print(result['title'])


if __name__ == '__main__':
    main()
