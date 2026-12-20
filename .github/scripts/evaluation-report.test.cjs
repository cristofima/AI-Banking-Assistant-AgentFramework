'use strict';

const assert = require('node:assert/strict');
const test = require('node:test');

const { MARKER, MAX_BODY_LENGTH, buildBody, upsertComment } = require('./evaluation-report.cjs');

const needs = (overrides = {}) => ({
  'evaluation-gate': { result: 'success' },
  'foundry-evaluators': { result: 'success' },
  'judged-replay': { result: 'success' },
  ...overrides,
});
const reader = (files) => (name) => files[name] ?? null;
const build = (files, jobs = needs()) => buildBody({ needs: jobs, read: reader(files), runUrl: 'https://run', sha: 'abc123' });

test('body starts with the marker and carries every available section', () => {
  const body = build({
    'replay-summary.md': '## MCP Replay Smoke\n\nok',
    'foundry-mcp-replay.md': 'smoke judges',
    'foundry-judged-replay.md': 'judged table',
    'foundry-calibration.md': 'calibration table',
  });
  assert.ok(body.startsWith(MARKER));
  for (const text of ['**Evaluation gate:** success', 'smoke judges', 'judged table', '## Foundry calibration', 'calibration table', 'Commit: abc123']) {
    assert.ok(body.includes(text), text);
  }
});

test('a missing replay summary is reported as unverified, never as passed', () => {
  assert.match(build({}), /FAILED: no report; execution is not verified/);
});

test('missing evaluator sections distinguish a skipped job from a job without status', () => {
  const skipped = build({}, needs({ 'foundry-evaluators': { result: 'skipped' }, 'judged-replay': { result: 'skipped' } }));
  assert.equal(skipped.match(/Not run\./g).length, 2);
  const failed = build({}, needs({ 'judged-replay': { result: 'failure' } }));
  assert.match(failed, /No evaluator status was produced\./);
});

test('the calibration section is omitted when no report exists', () => {
  assert.ok(!build({}).includes('## Foundry calibration'));
});

test('an oversized judged section is replaced by a pointer to the artifacts', () => {
  const body = build({ 'foundry-judged-replay.md': 'x'.repeat(MAX_BODY_LENGTH) });
  assert.ok(body.length < MAX_BODY_LENGTH);
  assert.match(body, /too long for this comment/);
});

function fakeGithub(comments) {
  const calls = [];
  return {
    calls,
    paginate: async () => comments,
    rest: {
      issues: {
        listComments: Symbol('listComments'),
        updateComment: async (arguments_) => calls.push(['update', arguments_]),
        createComment: async (arguments_) => calls.push(['create', arguments_]),
      },
    },
  };
}
const context = { repo: { owner: 'o', repo: 'r' }, issue: { number: 7 } };

test('an existing bot comment with the marker is updated', async () => {
  const github = fakeGithub([
    { id: 1, user: { type: 'User' }, body: `${MARKER} impostor` },
    { id: 2, user: { type: 'Bot' }, body: `${MARKER} old` },
  ]);
  await upsertComment({ github, context, body: `${MARKER} new` });
  assert.deepEqual(github.calls.map(([kind, arguments_]) => [kind, arguments_.comment_id]), [['update', 2]]);
});

test('a comment is created when none carries the marker', async () => {
  const github = fakeGithub([{ id: 1, user: { type: 'Bot' }, body: 'other' }]);
  await upsertComment({ github, context, body: `${MARKER} new` });
  assert.deepEqual(github.calls.map(([kind, arguments_]) => [kind, arguments_.issue_number]), [['create', 7]]);
});
