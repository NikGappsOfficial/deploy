from pathlib import Path
import shutil
import subprocess
import unittest

import yaml


class OtaStorageWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / '.github/workflows/NikGappsOtaExtraction.yml'
        cls.workflow = yaml.load(path.read_text(encoding='utf-8'), Loader=yaml.BaseLoader)
        cls.job = cls.workflow['jobs']['followups']
        cls.steps = {step['id']: step for step in cls.job['steps'] if 'id' in step}

    def test_storage_maintenance_has_time_and_read_only_artifact_permissions(self):
        self.assertGreaterEqual(int(self.job['timeout-minutes']), 210)
        self.assertEqual(self.job['permissions'], {'contents': 'read', 'actions': 'read'})
        self.assertIn("github.ref == 'refs/heads/main'", self.job['if'])
        self.assertEqual(self.workflow['concurrency']['cancel-in-progress'], 'false')

    def test_device_and_beta_require_durable_backups_before_resets(self):
        steps = self.job['steps']
        for stage in ('device', 'beta'):
            with self.subTest(stage=stage):
                backup = self.steps[stage + '_backup']
                reset = self.steps[stage + '_reset']
                retry = self.steps[stage + '_retry']
                self.assertIn("reset_needed == 'true'", backup['if'])
                self.assertIn("reset_artifact_id == ''", backup['if'])
                self.assertEqual(backup['with']['if-no-files-found'], 'error')
                self.assertIn('storage-backup/*', backup['with']['path'])
                self.assertGreaterEqual(int(backup['with']['retention-days']), 7)
                self.assertLess(steps.index(backup), steps.index(reset))
                self.assertLess(steps.index(reset), steps.index(retry))
                self.assertIn('outputs.artifact-id', reset['env']['BACKUP_ID'])
                self.assertIn('outputs.reset_artifact_id', reset['env']['BACKUP_ID'])
                self.assertIn('--reset-stage ' + stage, reset['run'])
                self.assertIn('outputs.resume_work', retry['env']['WORK'])
                self.assertIn('--no-storage-reset', retry['run'])
                self.assertNotIn('always()', reset['if'])

    def test_interrupted_resets_restore_the_exact_artifact_from_its_original_run(self):
        for stage in ('device', 'beta'):
            step = next(step for step in self.job['steps'] if
                        step.get('uses', '').startswith('actions/download-artifact') and
                        stage + '.outputs' in step['if'])
            with self.subTest(stage=stage):
                self.assertIn("reset_artifact_id != ''", step['if'])
                self.assertIn('reset_artifact_id', step['with']['artifact-ids'])
                self.assertEqual(step['with']['merge-multiple'], 'true')
                self.assertIn('reset_run_id', step['with']['run-id'])
                self.assertEqual(step['with']['github-token'], '${{ github.token }}')
                self.assertEqual(step['with']['path'], '${{ env.WORK }}/storage-backup')

    def test_beta_uses_the_device_retry_result_and_skips_tools_on_no_change(self):
        self.assertIn('device_retry.outputs.beta_needed', self.steps['source']['env']['BETA_NEEDED'])
        self.assertIn('device_retry.outputs.device_revision', self.steps['source']['env']['DEVICE_REVISION'])
        self.assertEqual(self.steps['sdk']['if'], "steps.source.outputs.beta_needed == 'true'")
        self.assertEqual(self.steps['beta']['if'], "steps.source.outputs.beta_needed == 'true'")
        retry = self.steps['device_retry']
        self.assertIn('GITHUB_ENV', retry['run'])

    def test_followup_shell_steps_parse(self):
        git_bash = Path('C:/Program Files/Git/bin/bash.exe')
        bash = str(git_bash) if git_bash.is_file() else shutil.which('bash')
        if not bash:
            self.skipTest('Bash is required for workflow syntax validation')
        for step in self.job['steps']:
            if 'run' in step:
                with self.subTest(step=step.get('name')):
                    result = subprocess.run([bash, '-n'], input=step['run'], text=True, capture_output=True)
                    self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()
