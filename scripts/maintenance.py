"""Read-only retention preview and explicitly requested isolated installation rollback."""
import argparse
import json
import os
import shutil
import time
from pathlib import Path
import keeper


def retention_plan(s):
    paths = keeper.manifests(s)
    empty = {'remove_manifests': [], 'remove_objects': [], 'protected': [], 'blocked': None}
    if not paths:
        return empty
    if any(keeper.cloud_only(p) for p in paths):
        return {**empty, 'blocked': 'A manifest is cloud-only; retention deferred'}
    records = {p: keeper.load(p) for p in paths}
    protected = {paths[0], paths[-1]}
    latest = keeper.load(s/'latest.json', {})
    pointer = s/'snapshots'/(str(latest.get('id', ''))+'.json')
    if pointer not in records or records[pointer].get('signature') != latest.get('signature'):
        return {**empty, 'blocked': 'Latest pointer is inconsistent; preserve history'}
    protected.add(pointer)
    missing = {k for k, v in records[paths[-1]].get('skipped', {}).items()
               if v == 'cloud-only; not captured'}
    for p in reversed(paths[:-1]):
        found = missing.intersection(records[p]['files'])
        if found:
            protected.add(p)
            missing.difference_update(found)
    referenced = {entry['sha256'] for record in records.values() for entry in record['files'].values()}
    import re
    if any(not re.fullmatch(r'[0-9a-f]{64}', h) for h in referenced):
        return {**empty, 'blocked': 'Invalid object reference; preserve history for repair'}
    if any(not (s/'objects'/h).is_file() for h in referenced):
        return {**empty, 'blocked': 'A referenced object is missing; preserve all recovery versions'}
    objects = list((s/'objects').glob('*'))
    if any(p.is_symlink() or keeper.cloud_only(p) for p in objects):
        return {**empty, 'blocked': 'An object is unavailable; retention deferred'}
    keep = set(paths[-keeper.KEEP:]) | protected
    sizes = {p.name: p.stat().st_size for p in objects}
    def refs():
        return {e['sha256'] for p in keep for e in records[p]['files'].values()}
    for p in paths:
        if sum(sizes.get(h, 0) for h in refs()) <= keeper.BUDGET:
            break
        if p not in protected:
            keep.discard(p)
    if set(paths) - keep:
        # Verify recoverability before deleting any history. Avoid hashing the store on no-prune events.
        for h in referenced:
            data = keeper.read_safe(s/'objects'/h)
            if data is None or keeper.digest(data) != h:
                return {**empty, 'blocked': 'An object failed integrity; preserve all recovery versions'}
    return {'remove_manifests': [p.name for p in paths if p not in keep],
            'remove_objects': [p.name for p in objects if p.name not in refs()],
            'protected': sorted(p.name for p in protected), 'blocked': None,
            'retained_bytes': sum(sizes.get(h, 0) for h in refs()),
            'budget_soft': True}


def verify_snapshot(root, ident):
    s = keeper.state(root)
    import re
    if not re.fullmatch(r'[0-9]+-[0-9a-f]{10}', ident):
        raise ValueError('Invalid snapshot ID')
    p = s/'snapshots'/(ident+'.json')
    if keeper.cloud_only(p):
        return {'verified': False, 'unavailable': ['manifest']}
    record = keeper.load(p)
    unavailable = []
    for rel, entry in record['files'].items():
        obj = s/'objects'/entry['sha256']
        try:
            if obj.is_symlink() or keeper.cloud_only(obj):
                raise ValueError('Unavailable')
            data = keeper.read_safe(obj)
            if data is None or keeper.digest(data) != entry['sha256']:
                raise ValueError('Integrity mismatch')
        except (OSError, ValueError):
            unavailable.append(rel)
    return {'verified': not unavailable, 'unavailable': unavailable, 'files': len(record['files'])}


def rollback(home, backup, expected_manifest, apply=False):
    """Refuse rollback after any configuration or installed-file changes since acceptance."""
    from manifest import manifest
    home = Path(home).resolve()
    backup = Path(backup).resolve()
    owned = home/'continuity-keeper-install'
    if owned not in backup.parents or backup.is_symlink():
        raise ValueError('Backup must be inside this installation home')
    dest = home/'skills/codex-continuity-keeper'
    for path in (dest, home/'skills', home/'AGENTS.md', home/'hooks.json'):
        if path.exists() and keeper.indirect_file(path.lstat()):
            raise ValueError('Indirect installation path; preserve and review')
    current = manifest(dest)
    for name in ('AGENTS.md', 'hooks.json'):
        p = home/name
        current[name] = keeper.digest(p.read_bytes()) if p.exists() else None
    if current != expected_manifest:
        raise ValueError('Installation changed since review; preserve and reconcile edits')
    old_skill = backup/'skill'
    if not old_skill.is_dir() or old_skill.is_symlink():
        raise ValueError('Backup has no previous skill')
    # Resolve all prerequisites before mutation. Preserve the newer install as a recoverable archive.
    metadata = keeper.load(backup/'manifest.json')
    previous = {}
    for name in ('AGENTS.md', 'hooks.json'):
        if (backup/name).is_file():
            previous[name] = (backup/name).read_bytes()
        elif name not in metadata.get('absent_before', []):
            raise ValueError('Incomplete backup')
        else:
            previous[name] = None
    result = {'apply': apply, 'backup': str(backup), 'restore': ['skill', *previous]}
    if not apply:
        return result
    with keeper.locked(owned):
        # Recheck the baseline inside the same installer lock.
        rollback(home, backup, expected_manifest, apply=False)
        archived = owned/('rollback-newer-'+str(time.time_ns()))
        archived.mkdir()
        stage = archived/'restored-skill'
        shutil.copytree(old_skill, stage)
        # Copy configurations before any changes, including their prior absence.
        configs = {}
        for name in previous:
            path = home/name
            configs[name] = path.read_bytes() if path.exists() else None
            if configs[name] is not None:
                keeper.atomic(archived/name, configs[name])
        os.rename(dest, archived/'skill')
        try:
            os.rename(stage, dest)
            for name, data in previous.items():
                if data is None:
                    (home/name).unlink(missing_ok=True)
                else:
                    keeper.atomic(home/name, data)
        except BaseException:
            # A recoverable process error restores the installation present at entry.
            # Power loss leaves both versions and configuration bytes in the archive.
            if dest.exists():
                os.rename(dest, archived/'rollback-attempt')
            os.rename(archived/'skill', dest)
            for name, data in configs.items():
                if data is None:
                    (home/name).unlink(missing_ok=True)
                else:
                    keeper.atomic(home/name, data)
            raise
        result['newer_archive'] = str(archived)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root')
    parser.add_argument('--verify-snapshot')
    parser.add_argument('--installation-baseline-home')
    parser.add_argument('--rollback-home')
    parser.add_argument('--backup')
    parser.add_argument('--baseline')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    if args.installation_baseline_home:
        from manifest import manifest
        home = Path(args.installation_baseline_home)
        result = manifest(home/'skills/codex-continuity-keeper')
        for name in ('AGENTS.md', 'hooks.json'):
            p = home/name
            result[name] = keeper.digest(p.read_bytes()) if p.exists() else None
    elif args.rollback_home:
        if not args.backup or not args.baseline:
            parser.error('Rollback requires --backup and --baseline')
        result = rollback(args.rollback_home, args.backup, keeper.load(Path(args.baseline)), args.apply)
    elif args.root:
        result = (verify_snapshot(args.root, args.verify_snapshot) if args.verify_snapshot
                  else retention_plan(keeper.state(args.root)))
    else:
        parser.error('Select --root, --installation-baseline-home or --rollback-home')
    print(json.dumps(result, ensure_ascii=False, indent=2))
