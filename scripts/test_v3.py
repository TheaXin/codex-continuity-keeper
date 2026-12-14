import concurrent.futures
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import keeper
import coordination
import maintenance

class V3Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)/'project'
        self.root.mkdir()
        keeper.init(self.root)
    def tearDown(self):
        self.tmp.cleanup()
    def test_incremental_and_manual_verification(self):
        for i in range(50):
            (self.root/str(i)).write_text('x'*1024)
        keeper.checkpoint(self.root, 'Stop')
        result = keeper.checkpoint(self.root, 'Stop')
        self.assertEqual(result['metrics']['files_read'], 0)
        self.assertGreaterEqual(result['metrics']['reused'], 50)
        (self.root/'1').write_text('changed')
        result = keeper.checkpoint(self.root, 'Stop')
        self.assertEqual(result['metrics']['files_read'], 1)
        self.assertTrue(result['changed'])
        self.assertGreater(keeper.checkpoint(self.root)['metrics']['files_read'], 0)
    def test_prompts_and_read_only_do_not_scan(self):
        with patch.object(keeper, 'scan', side_effect=AssertionError('scan')):
            for event in [dict(hook_event_name='UserPromptSubmit', prompt='translate hello'),
                          dict(hook_event_name='PostToolUse', tool_name='Bash', tool_input={'command':'git status --short'})]:
                self.assertEqual(keeper.hook(dict(cwd=str(self.root), **event)), {})
    def test_debounce_flush_and_overlap(self):
        p = self.root/'work.txt'
        p.write_text('one')
        keeper.checkpoint(self.root, 'PostToolUse', session='a')
        p.write_text('two')
        result = keeper.checkpoint(self.root, 'PostToolUse', session='b')
        self.assertTrue(result['deferred'])
        self.assertEqual(result['metrics']['candidates'], 0)
        final = keeper.checkpoint(self.root, 'Stop', session='b')
        self.assertIn('work.txt', final['conflicts'])
        self.assertFalse((keeper.state(self.root)/'pending.json').exists())
        self.assertTrue(maintenance.verify_snapshot(self.root, final['id'])['verified'])
    def test_progress_cas_and_session_isolation(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _:coordination.update_progress(self.root,'a','missing',{'next':'x'}),range(2)))
        self.assertEqual(sum(r['saved'] for r in results), 1)
        self.assertTrue(coordination.update_progress(self.root,'b','missing',{'next':'y'})['saved'])
        self.assertIn('Pending', (self.root/'PROGRESS.md').read_text())
    def test_error_dedup_and_retention_preview(self):
        self.assertIn('systemMessage', coordination.failure_notice(self.root,OSError()))
        self.assertEqual(coordination.failure_notice(self.root,OSError()), {})
        before = sorted(str(p) for p in self.root.rglob('*'))
        plan = maintenance.retention_plan(keeper.state(self.root))
        self.assertEqual(before, sorted(str(p) for p in self.root.rglob('*')))
        self.assertFalse(plan['remove_manifests'])
    def test_mutating_read_lookalikes_not_skipped(self):
        for command in ['git diff --output=result.txt', 'rg --pre=script.py text', 'ls; touch x']:
            self.assertTrue(coordination.should_checkpoint({'hook_event_name':'PostToolUse',
                            'tool_name':'Bash', 'tool_input':{'command':command}}))

    def test_rollback_preserves_edits_and_failure(self):
        from install import install
        from manifest import manifest
        import shutil
        home = Path(self.tmp.name)/'home'
        source = Path(keeper.__file__).resolve().parents[1]
        install(home, source)
        skill = home/'skills/codex-continuity-keeper'
        baseline = Path(self.tmp.name)/'baseline.json'
        baseline.write_text(json.dumps(manifest(skill)))
        candidate = Path(self.tmp.name)/'candidate'
        shutil.copytree(source, candidate, ignore=shutil.ignore_patterns('__pycache__','.git','.continuity-keeper'))
        (candidate/'VERSION').write_text('3.0.0')
        result = install(home, candidate, baseline)
        expected = manifest(skill)
        for name in ('AGENTS.md','hooks.json'):
            expected[name] = keeper.digest((home/name).read_bytes())
        self.assertFalse(maintenance.rollback(home,result['backup'],expected)['apply'])
        with patch.object(shutil,'copytree',side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                maintenance.rollback(home,result['backup'],expected,apply=True)
        self.assertEqual((skill/'VERSION').read_text(),'3.0.0')
        maintenance.rollback(home,result['backup'],expected,apply=True)
        self.assertEqual(manifest(skill), json.loads(baseline.read_text()))
        (home/'AGENTS.md').write_text('user edit')
        with self.assertRaises(ValueError):
            maintenance.rollback(home,result['backup'],expected,apply=True)

    def test_progress_refuses_parent_symlink(self):
        outside = Path(self.tmp.name)/'outside'
        outside.mkdir()
        try:
            (keeper.state(self.root)/'sessions').symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest('Symlink creation unavailable')
        with self.assertRaises(ValueError):
            coordination.update_progress(self.root,'a','missing',{'next':'x'})
        self.assertEqual(list(outside.iterdir()), [])

    def test_simple_prompt_stop_no_scan_and_write_flush(self):
        payload = {'cwd':str(self.root),'session_id':'simple'}
        with patch.object(keeper,'scan',side_effect=AssertionError('scan')):
            self.assertEqual(keeper.hook(dict(payload, hook_event_name='UserPromptSubmit',prompt='translate hello')), {})
            self.assertEqual(keeper.hook(dict(payload, hook_event_name='Stop')), {})
        import quota
        with patch.object(quota,'check',return_value={'status':'known','low':False}):
            (self.root/'unit').write_text('one')
            keeper.hook(dict(payload, hook_event_name='PostToolUse',tool_name='Write'))
            (self.root/'unit').write_text('two')
            keeper.hook(dict(payload, hook_event_name='PostToolUse',tool_name='Write'))
            keeper.hook(dict(payload, hook_event_name='Stop'))
        latest = keeper.load(keeper.state(self.root)/'latest.json')
        self.assertEqual(latest['files']['unit']['sha256'],keeper.digest(b'two'))

    def test_matching_manifest_recovers_missing_object(self):
        (self.root/'sample').write_bytes(b'kept')
        ident = keeper.checkpoint(self.root)['id']
        obj = keeper.state(self.root)/'objects'/keeper.digest(b'kept')
        obj.unlink()
        self.assertEqual(keeper.checkpoint(self.root, 'SessionStart')['id'], ident)
        self.assertTrue(maintenance.verify_snapshot(self.root, ident)['verified'])
        obj.write_bytes(b'bad')
        with self.assertRaisesRegex(ValueError, 'corrupt'):
            keeper.checkpoint(self.root)
        self.assertEqual(obj.read_bytes(), b'bad')

    def test_retention_blocks_missing_and_corrupt_references(self):
        p = self.root/'work'
        p.write_text('old readable')
        old = keeper.checkpoint(self.root)['id']
        p.write_text('new')
        keeper.checkpoint(self.root)
        state = keeper.state(self.root)
        current = keeper.load(state/'latest.json')
        obj = state/'objects'/current['files']['work']['sha256']
        original = obj.read_bytes()
        with patch.object(keeper,'KEEP',1):
            obj.write_bytes(b'corrupt')
            self.assertIn('integrity',maintenance.retention_plan(state)['blocked'])
            obj.unlink()
            self.assertIn('missing',maintenance.retention_plan(state)['blocked'])
            self.assertTrue(maintenance.verify_snapshot(self.root,old)['verified'])
            keeper.atomic(obj,original)

    def test_retention_protects_pointer_after_partial_commit(self):
        p = self.root/'work'
        p.write_text('middle')
        middle = keeper.checkpoint(self.root)['id']
        state = keeper.state(self.root)
        pointer = (state/'latest.json').read_bytes()
        p.write_text('newer manifest')
        keeper.checkpoint(self.root)
        keeper.atomic(state/'latest.json',pointer)
        with patch.object(keeper,'KEEP',1):
            plan = maintenance.retention_plan(state)
            self.assertIn(middle+'.json',plan['protected'])
            self.assertNotIn(middle+'.json',plan['remove_manifests'])

    def test_crlf_rules_preserved_byte_for_byte(self):
        from install import install, RULE, PAUSED_QUOTA_RULE
        home = Path(self.tmp.name)/'win-home'
        home.mkdir()
        raw = ('custom\n'+RULE+PAUSED_QUOTA_RULE).replace('\n','\r\n').encode()
        (home/'AGENTS.md').write_bytes(raw)
        install(home,Path(keeper.__file__).resolve().parents[1])
        self.assertEqual((home/'AGENTS.md').read_bytes(), raw)

    def test_paused_rule_survives_install(self):
        from install import install, PAUSED_QUOTA_RULE
        home = Path(self.tmp.name)/'paused-home'
        home.mkdir()
        (home/'AGENTS.md').write_text(PAUSED_QUOTA_RULE)
        marker = home/'continuity-quota-paused'
        marker.touch()
        install(home,Path(keeper.__file__).resolve().parents[1])
        self.assertTrue(marker.exists())
        self.assertIn(PAUSED_QUOTA_RULE.strip(),(home/'AGENTS.md').read_text())
        self.assertEqual((home/'AGENTS.md').read_text().count('<!-- continuity-quota-guard:begin -->'),1)

    def test_global_pause_never_queries(self):
        import quota
        home = Path(self.tmp.name)/'home'
        home.mkdir(); (home/'continuity-quota-paused').touch()
        with patch.dict(os.environ, {'CODEX_HOME': str(home)}), patch.object(quota,'check',side_effect=AssertionError('query')):
            keeper.hook(dict(cwd=str(self.root),hook_event_name='SessionStart'))

if __name__ == '__main__':
    unittest.main()
