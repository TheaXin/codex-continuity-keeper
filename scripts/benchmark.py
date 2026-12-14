"""Synthetic-only local performance evidence. Never scans a user's project."""
import concurrent.futures
import json
import tempfile
import time
from pathlib import Path
import keeper


def measure():
    with tempfile.TemporaryDirectory(prefix='ck3-bench-') as temp:
        root = Path(temp)
        keeper.init(root)
        for i in range(1000):
            (root/(str(i)+'.txt')).write_bytes(b'x'*1024)
        results = {}
        for label in ('cold', 'unchanged'):
            started = time.perf_counter()
            result = keeper.checkpoint(root, 'Stop')
            results[label] = {'wall_seconds': round(time.perf_counter()-started, 6), **result}
        (root/'1.txt').write_bytes(b'edited')
        results['one_edit'] = keeper.checkpoint(root, 'Stop')
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            started = time.perf_counter()
            items = list(pool.map(lambda _: keeper.checkpoint(root, 'Stop'), range(4)))
            results['concurrent_unchanged'] = {'wall_seconds': round(time.perf_counter()-started,6),
                                             'items': items}
        started = time.perf_counter()
        for _ in range(100):
            assert keeper.hook({'cwd':str(root), 'hook_event_name':'UserPromptSubmit',
                                'session_id':'synthetic-simple', 'prompt':'translate hello'}) == {}
            assert keeper.hook({'cwd':str(root), 'hook_event_name':'Stop', 'session_id':'synthetic-simple'}) == {}
        results['100_simple_prompts'] = {'wall_seconds':round(time.perf_counter()-started,6),
                                         'project_scans':0}
        return results

if __name__ == '__main__':
    print(json.dumps(measure(), ensure_ascii=False, indent=2))
