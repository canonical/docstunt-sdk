"""Interactive review contracts with a fake terminal and executable OpenCode stub."""

import fnmatch
import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import test_runner


OPENCODE_REVIEW = r'''#!/usr/bin/env python3
import json, os, pathlib, sys
if sys.argv[1:] == ['--version']:
    print('opencode v2.5.1')
    sys.exit(0)
config = json.loads(pathlib.Path(os.environ['OPENCODE_CONFIG']).read_text())
agent_text = pathlib.Path('.opencode/agents/docstunt-review.md').read_text()
header, _, agent_prompt = agent_text[4:].partition('\n---\n')
agent = json.loads(header)
edits = [rule for rule in config['permissions'] if rule['action'] == 'edit']
destination = pathlib.Path(next(rule['resource'] for rule in edits if rule['effect'] == 'ask'))
record_path = pathlib.Path(next(rule['resource'] for rule in edits if rule['effect'] == 'allow'))
record = json.loads(record_path.read_text())
pathlib.Path(os.environ['REVIEW_CALL']).write_text(json.dumps({
    'args': sys.argv[1:], 'cwd': os.getcwd(), 'config': config,
    'agent': agent, 'agent_prompt': agent_prompt,
    'gh': os.getenv('GH_TOKEN'), 'github': os.getenv('GITHUB_TOKEN'),
    'record': record, 'db': os.getenv('OPENCODE_DB'),
}))
if os.environ.get('REVIEW_CONFIRMED'):
    with destination.open('a') as stream:
        stream.write('\nSearch timings are observational; matching results must still agree.\n')
    record['findings'][0]['decision'] = 'variation'
    record['findings'][0]['note'] = 'User confirmed timing variation is acceptable.'
    record_path.write_text(json.dumps(record))
if os.environ.get('REVIEW_DEFECT'):
    record['findings'][0]['decision'] = 'defect'
    record['findings'][0]['note'] = 'User confirmed this is a genuine tutorial defect.'
    record_path.write_text(json.dumps(record))
sys.exit(int(os.environ.get('REVIEW_EXIT', '0')))
'''


class ReviewTests(unittest.TestCase):
    def setUp(self):
        test_runner.RunnerTests.setUp(self)
        response = test_runner.RunnerTests.invoke(
            self, 'run', 'tutorial.md', '--instructions', 'instructions.md',
            '--results-dir', 'results', STUB_KIND='multi',
        )
        self.assertEqual(response.returncode, 0, response.stderr)
        self.results = self.project / 'results'
        self.originals = {path: path.read_bytes() for path in self.results.rglob('*') if path.is_file()}
        (self.bin / 'opencode').write_text(OPENCODE_REVIEW)
        self.environment['REVIEW_CALL'] = str(self.root / 'review-call.json')

    def review(self, *args, interactive=True, **environment):
        stdin, stdout, stderr = io.StringIO(), io.StringIO(), io.StringIO()
        stdin.isatty = lambda: interactive
        stdout.isatty = lambda: interactive
        with patch.dict(os.environ, {**self.environment, **environment}), \
                patch.object(sys, 'stdin', stdin), patch.object(sys, 'stdout', stdout), \
                patch.object(sys, 'stderr', stderr):
            try:
                status = test_runner.tester.main(['review-findings', 'results', *args])
            except SystemExit as exc:
                status = exc.code
        return status, stdout.getvalue(), stderr.getvalue()

    def call(self):
        return json.loads((self.root / 'review-call.json').read_text())

    def test_opens_interactive_session_with_ordered_findings_and_separate_instructions(self):
        status, _, error = self.review('--instructions', 'notes/next-run.md', '--model', 'provider/model')
        self.assertEqual(status, 0, error)
        call = self.call()
        self.assertEqual(call['args'][:2], ['--standalone', '--prompt'])
        self.assertNotIn('--auto', call['args'])
        self.assertNotIn('run', call['args'])
        self.assertIsNone(call['gh'])
        self.assertIsNone(call['github'])
        self.assertFalse(Path(call['cwd']).is_relative_to(self.project))
        self.assertTrue(call['db'].startswith(call['cwd']))
        config = call['config']
        self.assertEqual(config['model'], 'provider/model')
        self.assertNotIn('instructions', config)
        self.assertNotIn('agents', config)
        self.assertEqual(config['default_agent'], 'docstunt-review')
        self.assertEqual(call['agent']['mode'], 'primary')
        self.assertIn('Review one finding at a time', call['agent_prompt'])
        prompt = call['args'][-1]
        self.assertLess(prompt.index('findings/001.md'), prompt.index('findings/002.md'))
        self.assertIn('instructions.md', prompt)
        self.assertFalse((self.project / 'notes/next-run.md').exists())

    def test_permissions_only_allow_editing_destination_and_review_record(self):
        status, _, error = self.review('--instructions', 'next-run.md')
        self.assertEqual(status, 0, error)
        config = self.call()['config']
        rules = config['permissions']
        self.assertEqual(rules[0], {'action': '*', 'resource': '*', 'effect': 'deny'})
        self.assertEqual([rule for rule in rules if rule['action'] == 'edit'], [
            {'action': 'edit', 'resource': str(self.project / 'next-run.md'), 'effect': 'ask'},
            {'action': 'edit', 'resource': str(self.results / 'review.json'), 'effect': 'allow'},
        ])
        self.assertEqual(self.call()['agent']['permissions'], rules)
        self.assertFalse(any(rule['action'] in ('shell', 'subagent', 'webfetch', 'websearch')
                             and rule['effect'] == 'allow' for rule in rules))

    def test_reference_fetches_require_approval_without_broadening_other_tools(self):
        status, _, error = self.review('--instructions', 'next-run.md')
        self.assertEqual(status, 0, error)
        call = self.call()
        for source in ('config', 'agent'):
            rules = call[source]['permissions']

            def effect(action, resource):
                return [rule['effect'] for rule in rules
                        if fnmatch.fnmatchcase(action, rule['action'])
                        and fnmatch.fnmatchcase(resource, rule['resource'])][-1]

            with self.subTest(source=source):
                self.assertEqual(effect('webfetch', 'https://example.com/reference'), 'ask')
                self.assertEqual(effect('webfetch', 'http://example.com/reference'), 'ask')
                self.assertEqual(effect('webfetch', 'file:///etc/passwd'), 'deny')
                self.assertEqual(effect('shell', 'curl https://example.com'), 'deny')
                self.assertEqual(effect('websearch', 'tutorial reference'), 'deny')
                self.assertEqual(effect('subagent', 'general'), 'deny')
                self.assertEqual(effect('read', str(self.project / 'unrelated.md')), 'deny')
                self.assertEqual(effect('edit', str(self.results / 'report.md')), 'deny')
        self.assertIn('## Consult online references', call['agent_prompt'])
        self.assertIn('You may fetch relevant HTTP(S) reference pages with approval', call['args'][-1])

    def test_confirmed_edits_are_host_visible_and_original_test_is_unchanged(self):
        destination = self.project / 'instructions.md'
        before = destination.read_text()
        status, _, error = self.review('--instructions', 'instructions.md', REVIEW_CONFIRMED='1')
        self.assertEqual(status, 0, error)
        self.assertTrue(destination.read_text().startswith(before))
        self.assertIn('Search timings are observational', destination.read_text())
        record = json.loads((self.results / 'review.json').read_text())
        self.assertEqual(record['findings'][0]['decision'], 'variation')
        self.assertEqual(record['findings'][1]['decision'], 'pending')
        for path, content in self.originals.items():
            self.assertEqual(path.read_bytes(), content, str(path))

    def test_real_defect_does_not_create_instructions(self):
        status, _, error = self.review('--instructions', 'next-run.md', REVIEW_DEFECT='1')
        self.assertEqual(status, 0, error)
        self.assertFalse((self.project / 'next-run.md').exists())
        self.assertEqual(json.loads((self.results / 'review.json').read_text())['findings'][0]['decision'], 'defect')

    def test_interrupted_session_keeps_confirmed_edits_and_can_continue(self):
        status, _, _ = self.review('--instructions', 'next-run.md', REVIEW_CONFIRMED='1', REVIEW_EXIT='130')
        self.assertEqual(status, 130)
        self.assertTrue((self.project / 'next-run.md').is_file())
        status, _, error = self.review('--instructions', 'next-run.md')
        self.assertEqual(status, 0, error)
        self.assertEqual(self.call()['record']['findings'][0]['decision'], 'variation')

    def test_rejects_noninteractive_review_before_starting_a_session(self):
        status, _, error = self.review('--instructions', 'next-run.md', interactive=False)
        self.assertEqual(status, 2)
        self.assertIn('interactive terminal', error)
        self.assertFalse((self.root / 'review-call.json').exists())
        self.assertFalse((self.results / 'review.json').exists())

    def test_destination_must_be_local_and_not_overwrite_evidence(self):
        (self.project / 'outside').symlink_to(self.root, target_is_directory=True)
        for destination in ('../escape.md', str(self.root / 'escape.md'), 'outside/escape.md',
                            'results/report.md', 'results/findings/001.md', 'tutorial.md',
                            'https://example.com/notes.md', 'notes*.md'):
            with self.subTest(destination=destination):
                status, _, _ = self.review('--instructions', destination)
                self.assertEqual(status, 2)
                self.assertFalse((self.root / 'review-call.json').exists())

    def test_review_record_cannot_be_reused_for_another_destination(self):
        self.assertEqual(self.review('--instructions', 'next-run.md')[0], 0)
        (self.root / 'review-call.json').unlink()
        self.assertEqual(self.review('--instructions', 'different.md')[0], 2)
        self.assertFalse((self.root / 'review-call.json').exists())

    def test_changed_finding_blocks_silent_reuse_of_review_decisions(self):
        self.assertEqual(self.review('--instructions', 'next-run.md')[0], 0)
        (self.root / 'review-call.json').unlink()
        finding = self.results / 'findings/001.md'
        finding.write_text(finding.read_text().replace('Update the output.', 'Different proposal.'))
        status, _, error = self.review('--instructions', 'next-run.md')
        self.assertEqual(status, 2)
        self.assertIn('changed finding', error)
        self.assertFalse((self.root / 'review-call.json').exists())

    def test_no_findings_does_not_start_a_model_session(self):
        (self.results / 'report.md').write_text('## Result: PASS\n\n## Steps performed\n1. Test — ok.\n\n## Issues\nNone.\n')
        info = json.loads((self.results / 'result.json').read_text())
        info['result'] = 'pass'
        (self.results / 'result.json').write_text(json.dumps(info))
        status, output, error = self.review('--instructions', 'next-run.md', interactive=False)
        self.assertEqual(status, 0, error)
        self.assertIn('No findings to review', output)
        self.assertFalse((self.root / 'review-call.json').exists())

    def test_review_cli_requires_destination(self):
        status, _, error = self.review()
        self.assertEqual(status, 2)
        self.assertIn('--instructions', error)


if __name__ == '__main__':
    unittest.main()
