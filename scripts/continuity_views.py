#!/usr/bin/env python3
"""Explicit, read-only project views. Never scans roots or changes Git state."""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

LIMIT = 262144
TIMEOUT = 8
DOCS = ('PROGRESS.md', 'CONTINUITY_TASKS.md')

class ViewError(Exception):
    pass

def bounded_command(command):
    env = dict(os.environ, GIT_TERMINAL_PROMPT='0', GIT_OPTIONAL_LOCKS='0')
    p = subprocess.Popen(command, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, env=env)
    chunks = []
    def read():
        size = 0
        while True:
            data = p.stdout.read(4096)
            if not data:
                break
            chunks.append(data); size += len(data)
            if size > LIMIT:
                p.kill(); break
    worker = threading.Thread(target=read, daemon=True); worker.start()
    try:
        p.wait(timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        p.kill(); p.wait(); worker.join(timeout=1)
        p.stdout.close()
        raise ViewError('timeout')
    worker.join(timeout=1)
    p.stdout.close()
    data = b''.join(chunks)
    if len(data) > LIMIT:
        raise ViewError('byte limit exceeded')
    if p.returncode:
        raise ViewError('read command unavailable, inaccessible, or ref/path missing')
    return data.decode('utf-8', errors='replace').strip()

def git(repo, *args):
    return bounded_command(['git', '-c', 'core.fsmonitor=false', '-C', str(repo), *args])


def local_read(path):
    if path.is_symlink():
        raise ViewError('symlink skipped')
    info = path.stat()
    # macOS UF_DATALESS: do not hydrate an iCloud placeholder.
    if getattr(info, 'st_flags', 0) & 0x40000000:
        raise ViewError('cloud placeholder skipped')
    if not path.is_file() or info.st_size > LIMIT:
        raise ViewError('not a bounded regular file')
    with path.open('rb') as handle:
        data = handle.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ViewError('byte limit exceeded')
    return data.decode('utf-8', errors='replace')

def overview(root, stale_seconds=86400):
    root = Path(root).resolve()
    result = {'root': str(root), 'entry': root.as_uri(), 'business_status': 'model-authored/unverified',
              'documents': {}, 'errors': [], 'last_successful_save': None, 'staleness': 'unknown'}
    for name in DOCS:
        try:
            result['documents'][name] = local_read(root / name)
        except (OSError, ViewError) as exc:
            result['errors'].append(f'{name}: {exc}')
    try:
        if (root / '.continuity-keeper').is_symlink():
            raise ViewError('state symlink skipped')
        latest = json.loads(local_read(root / '.continuity-keeper' / 'latest.json'))
        saved = latest.get('time')
        date = dt.datetime.fromisoformat(saved.replace('Z', '+00:00'))
        age = time.time() - date.timestamp()
        result.update(last_successful_save=saved, snapshot_id=latest.get('id'),
                      staleness='stale' if age > stale_seconds else ('unknown' if age < -60 else 'recent'),
                      save_evidence='snapshot metadata only; contents not verified')
    except (OSError, ViewError, ValueError, TypeError, AttributeError) as exc:
        result['errors'].append(f'latest: {exc}')
    try:
        result['commit'] = git(root, 'rev-parse', '--verify', 'HEAD^{commit}')
        result['working_changes'] = git(root, 'diff', '--no-ext-diff', '--no-textconv', '--name-status', 'HEAD', '--')
        result['working_changes_scope'] = 'tracked files only; untracked files not scanned'
    except (OSError, ViewError) as exc:
        result['git_error'] = str(exc)
    result['session_progress'] = []
    sessions = root/'.continuity-keeper'/'sessions'
    if sessions.is_symlink():
        result['errors'].append('sessions: indirect directory skipped')
    elif sessions.is_dir():
        import itertools
        for path in itertools.islice(sessions.glob('*.json'), 32):
            try:
                result['session_progress'].append({'record': path.stem, 'progress': json.loads(local_read(path)),
                                                  'verification': 'model-authored/unverified'})
            except (OSError, ViewError, ValueError) as exc:
                result['errors'].append('session record: '+str(exc))
        result['session_scope'] = 'up to 32 records; shared Markdown remains separate'
    return result

def api(path, authenticated=False):
    if authenticated:
        # Explicit opt-in reuses gh's existing connection. Never read credential files.
        return json.loads(bounded_command(['gh', 'api', '--hostname', 'github.com', '--method', 'GET', 'repos/'+path]))
    request = urllib.request.Request('https://api.github.com/repos/' + path,
                                     headers={'Accept': 'application/vnd.github+json', 'User-Agent': 'Continuity-Keeper-3-readonly'})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        data = response.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ViewError('byte limit exceeded')
    return json.loads(data)

def cloud(repository, ref, allowed, local_repo=None, expected_commit=None, authenticated=False):
    """Repository must be explicitly allowed. Public API never loads credentials."""
    if repository not in allowed or not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repository):
        raise ViewError('repository is not explicitly allowed')
    if not ref or ref.startswith('-') or len(ref) > 256:
        raise ViewError('invalid ref')
    result = {'repository': repository, 'requested_ref': ref, 'status': 'unavailable',
              'business_status': 'model-authored/unverified', 'documents': {}}
    try:
        if local_repo:
            origin = git(local_repo, 'remote', 'get-url', 'origin')
            accepted = ('https://github.com/' + repository, 'git@github.com:' + repository,
                        'ssh://git@github.com/' + repository)
            if origin.removesuffix('.git').lower() not in tuple(x.lower() for x in accepted):
                raise ViewError('local origin does not match allowed repository')
            commit = git(local_repo, 'rev-parse', '--verify', ref + '^{commit}')
            result['source'] = 'existing local Git objects; remote freshness unverified'
        else:
            endpoint = repository + '/commits/' + urllib.parse.quote(ref, safe='')
            commit = (api(endpoint, authenticated=True) if authenticated else api(endpoint))['sha']
            result['source'] = 'authorized gh read-only API' if authenticated else 'public GitHub API; no credentials'
        if not re.fullmatch(r'[0-9a-fA-F]{40,64}', commit):
            raise ViewError('invalid commit provenance')
        result['commit'] = commit
        if expected_commit and commit.lower() != expected_commit.lower():
            result['status'] = 'conflict'; result['error'] = 'expected commit differs'; return result
        for name in DOCS:
            if local_repo:
                result['documents'][name] = git(local_repo, 'show', commit + ':' + name)
            else:
                import base64
                endpoint = repository + '/contents/' + name + '?ref=' + commit
                payload = api(endpoint, authenticated=True) if authenticated else api(endpoint)
                if payload.get('encoding') != 'base64' or payload.get('size', LIMIT + 1) > LIMIT:
                    raise ViewError('unsupported or oversized document')
                result['documents'][name] = base64.b64decode(payload['content'], validate=False).decode('utf-8')
        result['status'] = 'commit-verified'
        if local_repo:
            result['local_working_changes'] = git(local_repo, 'diff', '--no-ext-diff', '--no-textconv', '--name-status', 'HEAD', '--')
            result['local_changes_scope'] = 'tracked only; untracked files not scanned'
    except (OSError, ViewError, ValueError, KeyError, urllib.error.URLError) as exc:
        result['error'] = str(exc)
        result['fallback'] = 'Use explicit local project overview or retry read-only when access returns; no upload or checkout performed.'
    return result

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    view = sub.add_parser('overview'); view.add_argument('--root', action='append', required=True); view.add_argument('--stale-seconds', type=int, default=86400)
    remote = sub.add_parser('cloud'); remote.add_argument('--allow-repository', action='append', required=True)
    remote.add_argument('--repository', required=True); remote.add_argument('--ref', required=True)
    remote.add_argument('--authenticated', action='store_true', help='Explicitly reuse existing gh account with GET-only requests')
    remote.add_argument('--local-repo'); remote.add_argument('--expected-commit')
    args = parser.parse_args()
    try:
        result = ([overview(path, args.stale_seconds) for path in args.root] if args.command == 'overview'
                  else cloud(args.repository, args.ref, args.allow_repository, args.local_repo, args.expected_commit, args.authenticated))
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except ViewError as exc:
        parser.error(str(exc))

if __name__ == '__main__':
    main()
