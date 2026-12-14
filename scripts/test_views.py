import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import continuity_views as views

class ViewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.run_git('init'); self.run_git('config', 'user.email', 'test@example.invalid'); self.run_git('config', 'user.name', 'Fixture')
        self.run_git('remote', 'add', 'origin', 'https://github.com/example/fixture.git')
        for name in views.DOCS: (self.root / name).write_text('model authored progress\n')
        self.run_git('add', '.'); self.run_git('commit', '-m', 'fixture')
    def tearDown(self): self.tmp.cleanup()
    def run_git(self, *args):
        return subprocess.run(['git', '-C', str(self.root), *args], check=True, capture_output=True)
    def test_local_provenance_conflict_and_no_mutation(self):
        before = self.run_git('status', '--porcelain').stdout
        result = views.cloud('example/fixture', 'HEAD', ['example/fixture'], self.root)
        self.assertEqual(result['status'], 'commit-verified')
        self.assertEqual(len(result['commit']), 40)
        self.assertEqual(before, self.run_git('status', '--porcelain').stdout)
        self.assertEqual(views.cloud('example/fixture', 'HEAD', ['example/fixture'], self.root, '0' * 40)['status'], 'conflict')
    def test_reject_wrong_origin_and_allowlist(self):
        with self.assertRaises(views.ViewError): views.cloud('other/repo', 'main', [])
        result = views.cloud('other/repo', 'main', ['other/repo'], self.root)
        self.assertEqual(result['status'], 'unavailable')
    def test_offline_degrades(self):
        with patch.object(views, 'api', side_effect=OSError('offline')):
            result = views.cloud('example/fixture', 'main', ['example/fixture'])
        self.assertEqual(result['status'], 'unavailable'); self.assertIn('retry', result['fallback'])
    def test_overview_stale_unverified_and_tracked_diff(self):
        state = self.root / '.continuity-keeper'; state.mkdir()
        (state / 'latest.json').write_text(json.dumps({'time': '2000-01-01T00:00:00Z', 'id': 'old'}))
        (self.root / 'PROGRESS.md').write_text('changed')
        result = views.overview(self.root)
        self.assertEqual(result['staleness'], 'stale')
        self.assertIn('unverified', result['business_status'])
        self.assertIn('PROGRESS.md', result['working_changes'])
    def test_limits_and_symlink(self):
        path = self.root / 'large'; path.write_bytes(b'x' * (views.LIMIT + 1))
        with self.assertRaises(views.ViewError): views.local_read(path)
        with patch.object(views, 'LIMIT', 10):
            with self.assertRaises(views.ViewError): views.git(self.root, 'show', 'HEAD:PROGRESS.md')
    def test_placeholder_and_permission_degrade(self):
        path = self.root / 'PROGRESS.md'
        from types import SimpleNamespace
        with patch.object(Path, 'stat', return_value=SimpleNamespace(st_flags=0x40000000, st_mode=0o100644)):
            with self.assertRaisesRegex(views.ViewError, 'placeholder'):
                views.local_read(path)
        import urllib.error
        with patch.object(views, 'api', side_effect=urllib.error.HTTPError('https://api.github.com', 403, 'forbidden', {}, None)):
            self.assertEqual(views.cloud('example/fixture', 'main', ['example/fixture'])['status'], 'unavailable')

    def test_api_is_commit_pinned(self):
        sha = 'a' * 40
        import base64
        with patch.object(views, 'api', side_effect=[{'sha': sha}] + [{'encoding': 'base64', 'size': 2, 'content': base64.b64encode(b'ok').decode()}] * 2) as api:
            result = views.cloud('example/fixture', 'main', ['example/fixture'])
        self.assertEqual(result['status'], 'commit-verified')
        self.assertTrue(all('?ref=' + sha in call.args[0] for call in api.call_args_list[1:]))

    def test_authenticated_reads_use_only_get(self):
        with patch.object(views,'bounded_command',return_value='{"sha":"abc"}') as run:
            self.assertEqual(views.api('example/fixture/commits/main',authenticated=True)['sha'],'abc')
        self.assertEqual(run.call_args.args[0], ['gh','api','--hostname','github.com','--method','GET','repos/example/fixture/commits/main'])

    def test_session_progress_is_separate_and_unverified(self):
        path = self.root/'.continuity-keeper'/'sessions'
        path.mkdir(parents=True)
        (path/'a.json').write_text('{"next_action":"synthetic next step"}')
        result = views.overview(self.root)
        self.assertEqual(result['session_progress'][0]['progress']['next_action'],'synthetic next step')
        self.assertIn('unverified',result['session_progress'][0]['verification'])

if __name__ == '__main__': unittest.main()
