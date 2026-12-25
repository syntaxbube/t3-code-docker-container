"""Fetch and format upstream GitHub release notes for Umbrel app manifests."""
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

MAX_NOTES_CHARS = 1200
MAX_RELEASES = 5

# Section headings whose entire contents are boilerplate for an Umbrel update notice.
_SKIP_SECTIONS = {
    'assets',
    'artifact attestations',
    'build',
    'checksums',
    'chores',
    'ci',
    'commits',
    'contributors',
    'dependencies',
    'desktop downloads',
    'docker',
    'docker images',
    'documentation',
    'downloads',
    'full changelog',
    'image verification',
    'install',
    'installation',
    'maintenance',
    'new contributors',
    'other contributors',
    'packages',
    'sponsors',
    'updating',
    'verification',
}

# Generic headings whose label adds no information (their body is still kept).
_UNWRAP_SECTIONS = {
    'changelog',
    'changes',
    'everywhere',
    'overview',
    'release notes',
    'summary',
    "what's changed",
    "what's new",
    'whats changed',
    'whats new',
}

_VERSION_TAG_RE = re.compile(r'^v?(\d+(?:\.\d+)+)$')
_HEADING_RE = re.compile(r'^(#{1,6})\s+(.+?)\s*#*$')
_BULLET_RE = re.compile(r'^([ \t]*)(?:[-*•]|\d+\.)\s+(.+)$')
_TABLE_SEP_RE = re.compile(r'^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$')
_DECORATION_PREFIX_RE = re.compile(r'^[^\w(]+')
_DATE_META_RE = re.compile(r'^(?:release\s+date|released)\s*:', re.I)
_PR_BYLINE_RE = re.compile(r'^PR(?:\s+#\d+)?(?:\s+by\s+@[\w-]+)?$', re.I)
_STATS_LINE_RE = re.compile(r'^v?\d+(?:\.\d+)+\s*[·•|-]\s*\d+\s+changes?\b', re.I)
_DEPENDABOT_RE = re.compile(
    r'^(?:(?:chore|build)\(deps(?:-[a-z]+)?\)|deps)\s*:\s*(?:bump|update\s+all\s+non-major\s+dependencies)\b',
    re.I,
)


def github_repo(url):
    """Extract 'owner/repo' from a GitHub repository URL, or None."""
    if not url:
        return None
    match = re.match(r'^https?://github\.com/([^/]+/[^/]+?)(?:\.git)?/?$', url.strip())
    return match.group(1) if match else None


def _version_tuple(version):
    return tuple(int(part) for part in version.split('.'))


def _pad_versions(a, b):
    ta, tb = _version_tuple(a), _version_tuple(b)
    width = max(len(ta), len(tb))
    return ta + (0,) * (width - len(ta)), tb + (0,) * (width - len(tb))


def versions_equal(a, b):
    pa, pb = _pad_versions(a, b)
    return pa == pb


def version_lt(a, b):
    pa, pb = _pad_versions(a, b)
    return pa < pb


def tag_version(tag):
    match = _VERSION_TAG_RE.fullmatch((tag or '').strip())
    return match.group(1) if match else None


def fetch_github_json(url, attempts=3):
    """GET a GitHub API JSON endpoint, returning None on 404."""
    headers = {
        'Accept': 'application/vnd.github+json',
        'User-Agent': 't3-code-umbrel-updater',
    }
    token = os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN')
    if token:
        headers['Authorization'] = 'Bearer ' + token
    request = urllib.request.Request(url, headers=headers)
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            if (error.code != 429 and error.code < 500) or attempt == attempts - 1:
                raise
            delay = error.headers.get('Retry-After', '')
            time.sleep(min(int(delay), 30) if delay.isdigit() else 2 ** attempt)
    return None


def _tag_candidates(version):
    candidates = [f'v{version}', version]
    parts = version.split('.')
    if len(parts) == 4 and parts[-1] == '0':
        short = '.'.join(parts[:-1])
        candidates.extend([f'v{short}', short])
    return candidates


def fetch_releases(repo_slug, new_version, old_version=None, fetch_json=fetch_github_json):
    """Fetch GitHub releases in (old_version, new_version], newest first.

    Returns an empty list on network/API failure so updates never fail due to release notes.
    """
    if not repo_slug or not new_version:
        return []
    matched = []
    seen = []

    def add_release(release):
        if not release or release.get('draft') or release.get('prerelease'):
            return
        ver = tag_version(release.get('tag_name'))
        if not ver:
            return
        if any(versions_equal(ver, existing) for existing in seen):
            return
        seen.append(ver)
        matched.append((ver, release))

    try:
        recent = fetch_json(f'https://api.github.com/repos/{repo_slug}/releases?per_page=30') or []
    except Exception as error:
        print(f'Warning: failed to fetch releases for {repo_slug}: {error}', file=sys.stderr)
        return []

    for release in recent:
        if release.get('draft') or release.get('prerelease'):
            continue
        ver = tag_version(release.get('tag_name'))
        if not ver:
            continue
        if old_version:
            if version_lt(old_version, ver) and not version_lt(new_version, ver):
                add_release(release)
        elif versions_equal(ver, new_version):
            add_release(release)

    if not any(versions_equal(ver, new_version) for ver in seen):
        for tag in _tag_candidates(new_version):
            try:
                release = fetch_json(f'https://api.github.com/repos/{repo_slug}/releases/tags/{tag}')
            except Exception as error:
                print(f'Warning: failed to fetch tag {tag} for {repo_slug}: {error}', file=sys.stderr)
                break
            if release and not release.get('draft'):
                ver = tag_version(release.get('tag_name')) or new_version
                seen.append(ver)
                matched.append((ver, release))
                break

    matched.sort(key=lambda item: _pad_versions(item[0], '0.0.0.0')[0], reverse=True)
    return [release for _, release in matched[:MAX_RELEASES]]


def _extract_commit_table_bullets(lines):
    """Convert a Packagr-style 'Timestamp | SHA | Message | Author' table to bullets."""
    bullets = []
    for line in lines:
        cells = [cell.strip() for cell in line.strip().strip('|').split('|')]
        if len(cells) < 3:
            continue
        msg = cells[2]
        if not msg or 'automated packaging of release' in msg.lower():
            continue
        msg = re.split(r'<li\b|<br\b', msg, maxsplit=1, flags=re.I)[0]
        msg = re.sub(r'\s*(?:Co-[Aa]uthored-[Bb]y|Claude-Session|Signed-off-by)\s*:.*$', '', msg)
        msg = re.sub(r'\s*Thanks to @[\w-]+.*$', '', msg, flags=re.I)
        msg = _clean_inline(msg)
        if msg:
            bullets.append(f'- {msg}')
    return bullets


def _preprocess_tables(text):
    """Strip Markdown tables, except commit-log tables whose messages become bullets."""
    lines = text.split('\n')
    out = []
    i = 0
    while i < len(lines):
        if i + 1 < len(lines) and '|' in lines[i] and _TABLE_SEP_RE.match(lines[i + 1]):
            header = lines[i]
            j = i + 2
            body_rows = []
            while j < len(lines) and '|' in lines[j] and lines[j].strip():
                body_rows.append(lines[j])
                j += 1
            header_cells = [c.strip().lower() for c in header.strip().strip('|').split('|')]
            if len(header_cells) >= 3 and header_cells[0] == 'timestamp' and header_cells[2] == 'message':
                out.extend(_extract_commit_table_bullets(body_rows))
            i = j
            continue
        out.append(lines[i])
        i += 1
    return '\n'.join(out)


def _replace_link(match):
    label = match.group(1).strip()
    if not label:
        return ''
    # Drop pure PR/issue/commit hash links like [#719](...), [e2500ec](...), [commit](...), [(b1987)](...)
    bare = label.strip('()[] ')
    if re.fullmatch(r'(?:#\d+|PR\s*#\d+|commit|[0-9a-f]{6,40})', bare, re.I):
        return ''
    if re.match(r'^https?://', bare):
        return ''
    return label


def _clean_inline(text):
    """Convert inline Markdown/HTML to crisp plain text and strip GitHub PR/commit noise."""
    text = html.unescape(text).replace('\xa0', ' ')
    # Protect inline code spans so literal tags like `<style>` are not stripped as HTML.
    code_spans = []

    def stash_code(match):
        code_spans.append(match.group(1))
        return f'\x00CODE{len(code_spans) - 1}\x00'

    text = re.sub(r'`([^`]+)`', stash_code, text)
    # Remove <samp>...</samp> (typically short commit hashes) and <sup>...</sup>.
    text = re.sub(r'<(?:samp|sup)\b[^>]*>.*?</(?:samp|sup)>', '', text, flags=re.I)
    text = re.sub(r'<br\s*/?>', ' ', text, flags=re.I)
    # Remove remaining HTML tags, keeping their text content.
    text = re.sub(r'</?[a-zA-Z][^>]*>', '', text)
    # Restore inline code content as plain text.
    for idx, code in enumerate(code_spans):
        text = text.replace(f'\x00CODE{idx}\x00', code)
    # Remove inline images ![alt](url).
    text = re.sub(r'!\[[^\]]*\]\([^)]*\)', '', text)
    # Unwrap Markdown links [label](url), allowing one level of brackets like [dependabot[bot]].
    text = re.sub(r'\[((?:[^\[\]]|\[[^\]]*\])*)\]\([^)]*\)', _replace_link, text)
    # Strip bold, italic, strikethrough markers.
    text = re.sub(r'\*\*([^*]+)\*\*', r'\1', text)
    text = re.sub(r'__([^_]+)__', r'\1', text)
    text = re.sub(r'~~([^~]+)~~', r'\1', text)
    text = re.sub(r'(?<!\w)\*([^*\n]+)\*(?!\w)', r'\1', text)
    text = re.sub(r'(?<!\w)_([^_\n]+)_(?!\w)', r'\1', text)
    # Strip GitHub auto-generated PR/commit/author tails.
    text = re.sub(
        r'\s*(?:-\s*)?by\s+@[\w\[\]-]+(?:\s*(?:,|and)\s+[^\n]+?)?\s+in\s+https://github\.com/\S+',
        '',
        text,
        flags=re.I,
    )
    text = re.sub(r'\s+in\s+https://github\.com/\S+/(?:pull|issues|commit)/\S+', '', text)
    text = re.sub(r'\s*Contributed by @[\w-]+.*$', '', text, flags=re.I)
    # Strip trailing parenthetical PR/commit/thanks references and trailing @user / "by @user" credits.
    for _ in range(4):
        updated = re.sub(
            r'\s*\((?:(?:thanks\s+@[\w-]+[^)]*)|(?:#\d+|GHSA-[\w-]+|via\s+#\d+|by\s+@[\w\[\]-]+|commit|[0-9a-f]{7,40}|[,;/\s])+)\)([.]?)\s*$',
            r'\1',
            text,
            flags=re.I,
        )
        updated = re.sub(r'\s*\(\s*[,\s]*\)', '', updated)
        updated = re.sub(r'\s+by\s+@[\w\[\]-]+\s*$', '', updated, flags=re.I)
        updated = re.sub(r'\s+@[\w\[\]-]+\s*$', '', updated)
        if updated == text:
            break
        text = updated
    # Strip trailing "Closes #64, #69 and #113."
    text = re.sub(r'\s*Closes\s+(?:#\d+(?:,\s*|\s+and\s+)?)+[.]?\s*$', '', text, flags=re.I)
    text = re.sub(r'[ \t]{2,}', ' ', text).strip()
    # Clean dangling punctuation left after stripping commit links, like "word  -"
    text = re.sub(r'\s+[-–—]\s*$', '', text).strip()
    return text


def _is_redundant_title_heading(heading_text, app_name=None, version=None):
    low = heading_text.lower()
    if version and re.fullmatch(r'v?' + re.escape(version), low):
        return True
    if app_name:
        name_low = app_name.lower()
        if low.startswith(name_low) and (
            not version or version.lower() in low or re.search(r'\bv?\d+\.\d+', low)
        ):
            return True
    if re.fullmatch(r'.+\b(?:release\s+)?v?\d+\.\d+(?:\.\d+)*(?:\s*[–—-]\s*.+)?', low):
        if len(heading_text) < 80:
            return True
    return False


def _is_noise_line(raw_line, cleaned):
    if not cleaned:
        return True
    if re.fullmatch(r'[-*_]{3,}', raw_line.strip()):
        return True
    if re.match(r'^https?://(?:github\.com/user-attachments/assets/|user-images\.githubusercontent\.com/)', cleaned):
        return True
    if re.match(r'^full\s+changelog\s*:', cleaned, re.I):
        return True
    if _DATE_META_RE.match(cleaned) or _PR_BYLINE_RE.match(cleaned) or _STATS_LINE_RE.match(cleaned):
        return True
    return False


def _trim_sentence(text, limit):
    if len(text) <= limit:
        return text
    snippet = text[: limit - 1]
    # Prefer ending at the last full sentence.
    for match in reversed(list(re.finditer(r'[.!?](?:\s|$)', snippet))):
        if match.start() >= limit // 3:
            return snippet[: match.start() + 1].rstrip()
    cut = snippet.rsplit(' ', 1)[0] if ' ' in snippet else snippet
    return cut.rstrip(' ,;:-') + '…'


def clean_markdown(body, app_name=None, version=None, max_chars=MAX_NOTES_CHARS):
    """Turn raw GitHub release Markdown into concise plain text suitable for Umbrel."""
    if not body or not body.strip():
        return ''
    text = body.replace('\r\n', '\n').replace('\r', '\n')
    text = re.sub(r'<!--.*?-->', '', text, flags=re.S)
    text = re.sub(r'<details\b[^>]*>.*?</details>', '', text, flags=re.S | re.I)
    # GitHub truncates huge release bodies at 125 KB, which can cut off a closing </details>.
    text = re.sub(r'<details\b[^>]*>.*$', '', text, flags=re.S | re.I)
    text = re.sub(r'```.*?```', '', text, flags=re.S)
    text = _preprocess_tables(text)

    # Parse into structured items: ('heading', text), ('bullet', text), ('para', text)
    items = []
    skip_until_level = None
    para_lines = []
    pending_bullet = None  # (indent, text)
    scope_prefix = None    # (indent, label) for '- icons:\n  - Add ...'

    def flush_para():
        nonlocal para_lines
        if para_lines:
            joined = ' '.join(para_lines).strip()
            if joined:
                items.append(('para', joined))
            para_lines = []

    def flush_bullet():
        nonlocal pending_bullet
        if pending_bullet is not None:
            _, btext = pending_bullet
            if btext:
                items.append(('bullet', btext))
            pending_bullet = None

    for raw in text.split('\n'):
        stripped = raw.strip()
        if not stripped:
            flush_para()
            flush_bullet()
            continue

        # Headings
        hmatch = _HEADING_RE.match(stripped)
        if hmatch:
            flush_para()
            flush_bullet()
            scope_prefix = None
            level = len(hmatch.group(1))
            if skip_until_level is not None:
                if level <= skip_until_level:
                    skip_until_level = None
                else:
                    continue
            label = _clean_inline(hmatch.group(2))
            label = _DECORATION_PREFIX_RE.sub('', label).strip().rstrip(':')
            low = label.lower()
            if not label:
                continue
            if low in _SKIP_SECTIONS:
                skip_until_level = level
                continue
            if low in _UNWRAP_SECTIONS or _is_redundant_title_heading(label, app_name, version):
                continue
            if label.endswith(('.', '!', '?')):
                items.append(('para', label))
            else:
                items.append(('heading', label))
            continue

        if skip_until_level is not None:
            continue

        # Standalone raw HTML media or horizontal rule
        if re.match(r'^<(?:img|video|picture|source|hr)\b', stripped, re.I):
            continue
        if re.fullmatch(r'[-*_]{3,}', stripped):
            flush_para()
            flush_bullet()
            continue

        # Unwrap blockquotes
        if stripped.startswith('>'):
            unquoted = stripped.lstrip('>').strip()
            if not unquoted:
                flush_para()
                continue
            raw_for_parse = unquoted
        else:
            raw_for_parse = raw

        # Bullet items
        bmatch = _BULLET_RE.match(raw_for_parse)
        if bmatch:
            flush_para()
            indent = len(bmatch.group(1).expandtabs(2))
            btext = _clean_inline(bmatch.group(2))
            if not btext or _is_noise_line(raw_for_parse, btext):
                continue
            # Check if previous pending bullet was a short scope header (e.g., '- icons:' or '* UI/UX')
            if pending_bullet is not None and indent > pending_bullet[0]:
                prev_indent, prev_text = pending_bullet
                if len(prev_text) <= 40 and not prev_text.endswith('.'):
                    scope_prefix = (prev_indent, prev_text.rstrip(':'))
                    pending_bullet = None
                else:
                    flush_bullet()
            else:
                flush_bullet()
                if scope_prefix is not None and indent <= scope_prefix[0]:
                    scope_prefix = None

            if scope_prefix is not None and indent > scope_prefix[0]:
                btext = f'{scope_prefix[1]}: {btext}'
            pending_bullet = (indent, btext)
            continue

        # Continuation line of a wrapped bullet (indented under bullet)
        if pending_bullet is not None and (raw.startswith('  ') or raw.startswith('\t')):
            cont = _clean_inline(stripped)
            if cont and not _is_noise_line(raw, cont):
                pending_bullet = (pending_bullet[0], pending_bullet[1] + ' ' + cont)
            continue

        flush_bullet()
        scope_prefix = None
        cleaned = _clean_inline(raw_for_parse.strip())
        if _is_noise_line(raw_for_parse, cleaned):
            continue
        # Treat bold-summary intro line like "dusk bot 0.2.48: Fairer free trials · 2 changes" cleanly.
        if app_name and cleaned.lower().startswith(app_name.lower() + ' '):
            cleaned = re.sub(r'\s*[·•]\s*\d+\s+(?:changes?|pull requests?)\b.*$', '', cleaned, flags=re.I)
            cleaned = re.sub(
                r'^' + re.escape(app_name) + r'\s+v?\d+(?:\.\d+)+\s*:\s*',
                '',
                cleaned,
                flags=re.I,
            ).strip()
            if not cleaned:
                continue
        para_lines.append(cleaned)

    flush_para()
    flush_bullet()

    # Deduplicate identical bullets and drop dependabot/deps-bump bullets if real changes exist.
    deduped = []
    seen_bullets = set()
    for kind, val in items:
        if kind == 'bullet':
            key = val.lower()
            if key in seen_bullets:
                continue
            seen_bullets.add(key)
        deduped.append((kind, val))
    items = deduped
    non_deps = [it for it in items if it[0] != 'bullet' or not _DEPENDABOT_RE.match(it[1])]
    if any(kind in ('bullet', 'para') for kind, _ in non_deps):
        items = non_deps

    # Drop headings that have no following content before the next heading or end.
    pruned = []
    for idx, (kind, val) in enumerate(items):
        if kind == 'heading':
            has_content = False
            for next_kind, _ in items[idx + 1 :]:
                if next_kind == 'heading':
                    break
                if next_kind in ('bullet', 'para'):
                    has_content = True
                    break
            if not has_content:
                continue
        pruned.append((kind, val))
    items = pruned

    if not items:
        return ''

    # Assemble within max_chars, never leaving an orphan heading at the end.
    out_lines = []
    total = 0
    prev_kind = None
    i = 0
    while i < len(items):
        kind, val = items[i]
        if kind == 'heading':
            # Look ahead to ensure heading + its first child fit.
            if i + 1 >= len(items) or items[i + 1][0] == 'heading':
                i += 1
                continue
            next_kind, next_val = items[i + 1]
            heading_line = f'{val}:'
            first_line = f'- {next_val}' if next_kind == 'bullet' else next_val
            sep = 1 if out_lines else 0
            needed = sep + len(heading_line) + 1 + len(first_line)
            if total + needed > max_chars:
                if not out_lines:
                    avail = max(80, max_chars - len(heading_line) - 1)
                    out_lines.append(heading_line)
                    out_lines.append(
                        f'- {_trim_sentence(next_val, avail - 2)}'
                        if next_kind == 'bullet'
                        else _trim_sentence(next_val, avail)
                    )
                break
            if out_lines:
                out_lines.append('')
                total += 1
            out_lines.append(heading_line)
            total += len(heading_line) + 1
            prev_kind = 'heading'
            i += 1
            continue

        line = f'- {val}' if kind == 'bullet' else val
        need_blank = bool(out_lines) and not (
            (prev_kind == 'heading') or (prev_kind == 'bullet' and kind == 'bullet')
        )
        added_len = (1 if need_blank else 0) + len(line) + (1 if out_lines else 0)
        if total + added_len > max_chars:
            if not out_lines:
                avail = max(80, max_chars)
                out_lines.append(
                    f'- {_trim_sentence(val, avail - 2)}' if kind == 'bullet' else _trim_sentence(val, avail)
                )
            elif kind == 'para' and max_chars - total >= 160:
                if need_blank:
                    out_lines.append('')
                out_lines.append(_trim_sentence(val, max_chars - total - (2 if need_blank else 1)))
            break

        if need_blank:
            out_lines.append('')
            total += 1
        out_lines.append(line)
        total += len(line) + 1
        prev_kind = kind
        i += 1

    return '\n'.join(out_lines).strip()


def format_release_notes(app_name, new_version, releases, extra_lines=None, max_chars=MAX_NOTES_CHARS):
    """Build final Umbrel releaseNotes text from upstream GitHub release dicts."""
    extra = [line.strip() for line in (extra_lines or []) if line and line.strip()]
    primary_url = next((r.get('html_url') for r in releases if r.get('html_url')), None)

    footer_lines = list(extra)
    if primary_url:
        footer_lines.append(f'Full release notes: {primary_url}')
    footer = '\n'.join(footer_lines)

    body_budget = max(300, max_chars - (len(footer) + 2 if footer else 0))

    sections = []
    if len(releases) == 1:
        ver = tag_version(releases[0].get('tag_name')) or new_version
        cleaned = clean_markdown(releases[0].get('body', ''), app_name=app_name, version=ver, max_chars=body_budget)
        if cleaned:
            sections.append(cleaned)
    elif len(releases) > 1:
        remaining = body_budget
        for release in releases:
            if remaining < 120:
                break
            ver = tag_version(release.get('tag_name')) or release.get('tag_name', '')
            header = f'{ver}:'
            cleaned = clean_markdown(
                release.get('body', ''),
                app_name=app_name,
                version=ver,
                max_chars=max(120, remaining - len(header) - 2),
            )
            if not cleaned:
                continue
            block = f'{header}\n{cleaned}'
            if sections and len(block) + 2 > remaining:
                break
            sections.append(block)
            remaining -= len(block) + 2

    body = '\n\n'.join(sections).strip()
    if not body:
        body = f'Updated {app_name} to {new_version}.'

    if footer:
        return f'{body}\n\n{footer}'
    return body


def yaml_block(notes_text):
    """Render releaseNotes as a YAML literal block scalar (`|-`) with 2-space indent."""
    lines = notes_text.rstrip('\n').split('\n')
    rendered = []
    for line in lines:
        rendered.append(f'  {line}\n' if line else '\n')
    return 'releaseNotes: |-\n' + ''.join(rendered)
