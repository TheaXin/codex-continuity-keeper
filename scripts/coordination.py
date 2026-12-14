"""Local Hook scheduling and session-scoped, optimistic progress updates."""
import argparse
import json
import time
from pathlib import Path
import keeper


def should_checkpoint(payload):
    """Lifecycle boundaries flush writes; prompts and proven read-only tools do not scan."""
    event = payload.get('hook_event_name')
    if event == 'UserPromptSubmit':
        return str(payload.get('prompt', '')).strip() in {'继续', '恢复任务', '保存断点', 'checkpoint', '忽略额度继续做', '恢复额度护栏'}
    if event == 'SessionStart':
        return True  # Cache-backed metadata reconciliation after a crash/restart.
    if event != 'PostToolUse':
        return True
    name = payload.get('tool_name', '')
    if name in {'Read', 'Glob', 'Grep', 'Search', 'read_file'}:
        return False
    tool_input = payload.get('tool_input', {})
    command = tool_input.get('command', '') if isinstance(tool_input, dict) else ''
    import re
    if not isinstance(command, str):
        return True
    # Deliberately narrow. git --output and rg --pre can write or execute commands.
    read_command = r'\s*(?:pwd|ls(?:\s+-[alh]+)?|(?:cat|head|tail)(?:\s+[A-Za-z0-9_./=+ -]+)+|git\s+status\s+--short)\s*'
    return not bool(re.fullmatch(read_command, command))



def schedule(root, payload):
    session = payload.get('session_id')
    if not isinstance(session, str) or not session:
        return should_checkpoint(payload), None
    s = keeper.state(root)
    path = s/'activity'/(keeper.digest(session.encode())+'.json')
    event = payload.get('hook_event_name')
    with keeper.locked(s/'scheduling'):
        activity = keeper.load(path, {})
        if event == 'PostToolUse' and should_checkpoint(payload):
            activity = {'generation': time.time_ns()}
            keeper.atomic(path, keeper.encoded(activity))
        if event == 'Stop':
            return bool(activity), activity.get('generation')
    return should_checkpoint(payload), activity.get('generation')


def completed(root, payload, generation):
    if payload.get('hook_event_name') != 'Stop' or generation is None:
        return
    session = payload.get('session_id')
    s = keeper.state(root)
    path = s/'activity'/(keeper.digest(session.encode())+'.json')
    with keeper.locked(s/'scheduling'):
        if keeper.load(path, {}).get('generation') == generation:
            path.unlink(missing_ok=True)


def record_changes(root, session, previous, current):
    """Called with the project lock held. Overlap is an observation, not authorship proof."""
    if not isinstance(session, str) or not session:
        return []
    path = keeper.state(root)/'writers.json'
    writers = keeper.load(path, {})
    now = time.time()
    writers = {p: v for p, v in writers.items() if now - v['time'] < 600}
    changed = [p for p in set(previous.get('files', {})) | set(current['files'])
               if previous.get('files', {}).get(p) != current['files'].get(p)]
    conflicts = [p for p in changed if p in writers and writers[p]['session'] != keeper.digest(session.encode())]
    for p in changed:
        writers[p] = {'session': keeper.digest(session.encode()), 'time': now}
    keeper.atomic(path, keeper.encoded(writers))
    if conflicts:
        keeper.atomic(keeper.state(root)/'overlap.json', keeper.encoded({
            'time': keeper.stamp(), 'paths': sorted(conflicts),
            'meaning': 'Different sessions observed changes within ten minutes. Review actual diffs before editing shared progress.'}))
    return sorted(conflicts)


def update_progress(root, session, expected, document):
    """Save one session's semantic record using compare-and-swap; never rewrite shared Markdown."""
    if not isinstance(document, dict) or not isinstance(session, str) or not session:
        raise ValueError('A session and JSON object are required')
    data = keeper.encoded(document)
    if len(data) > 24000 or keeper.SECRET.search(data):
        raise ValueError('Progress too large or sensitive')
    path = keeper.state(root)/'sessions'/(keeper.digest(session.encode())+'.json')
    with keeper.locked(keeper.state(root)):
        if not (keeper.state(root)/'project.json').is_file():
            raise ValueError('Initialize project first')
        actual = keeper.digest(path.read_bytes()) if path.exists() else 'missing'
        if expected != actual:
            return {'saved': False, 'conflict': True, 'actual_sha256': actual}
        keeper.atomic(path, data)
        return {'saved': True, 'sha256': keeper.digest(data), 'path': str(path)}


def failure_notice(root, error):
    """Deduplicate errors but persist the last failed event for read-only inspection."""
    message = {'systemMessage': 'Continuity Keeper save failed in '+str(root)+': '+type(error).__name__+
               '. Last successful snapshot remains in .continuity-keeper/latest.json. Save files normally and retry keeper.py checkpoint.'}
    try:
        s = keeper.state(root)
        with keeper.locked(s/'notices'):
            prior = keeper.load(s/'save-error.json', {})
            now = time.time()
            kind = type(error).__name__
            keeper.atomic(s/'save-error.json', keeper.encoded({'type': kind, 'time': now, 'scope': str(root)}))
            if kind == prior.get('type') and 0 <= now-prior.get('time', 0) < 600:
                return {}
    except (OSError, ValueError, TimeoutError):
        pass  # If persistence itself fails, visibility takes priority over deduplication.
    return message


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', required=True)
    parser.add_argument('--session', required=True)
    parser.add_argument('--expected', required=True, help='Previous record SHA-256 or missing')
    args = parser.parse_args()
    import sys
    print(json.dumps(update_progress(Path(args.root), args.session, args.expected, json.load(sys.stdin)), ensure_ascii=False))
