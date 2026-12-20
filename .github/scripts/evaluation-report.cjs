'use strict';

const fs = require('node:fs');
const path = require('node:path');

const MARKER = '<!-- banking-evaluation-report -->';
const MAX_BODY_LENGTH = 60000;
const TOO_LONG = 'The judged-case report is too long for this comment; see the run summary and artifacts.';

function readReport(directory, name) {
  const file = path.join(directory, name);
  return fs.existsSync(file) ? fs.readFileSync(file, 'utf8') : null;
}

function sectionOrStatus(content, result) {
  if (content) return content;
  return result === 'skipped' ? 'Not run.' : 'No evaluator status was produced.';
}

function buildBody({ needs, read, runUrl, sha }) {
  const replay = read('replay-summary.md')
    ?? '## MCP Replay Smoke\n\nFAILED: no report; execution is not verified.';
  const judges = sectionOrStatus(read('foundry-mcp-replay.md'), needs['foundry-evaluators'].result);
  const judged = sectionOrStatus(read('foundry-judged-replay.md'), needs['judged-replay'].result);
  const calibration = read('foundry-calibration.md');

  const compose = (judgedSection) => [
    MARKER,
    `**Evaluation gate:** ${needs['evaluation-gate'].result}`,
    replay,
    `## Foundry evaluators\n\n${judges}`,
    `## Foundry evaluators (judged cases)\n\n${judgedSection}`,
    ...(calibration ? [`## Foundry calibration\n\n${calibration}`] : []),
    `[Run and evidence artifacts](${runUrl})\n\nCommit: ${sha}`,
  ].join('\n\n');

  const body = compose(judged);
  return body.length > MAX_BODY_LENGTH ? compose(TOO_LONG) : body;
}

async function upsertComment({ github, context, body }) {
  const comments = await github.paginate(github.rest.issues.listComments, {
    ...context.repo, issue_number: context.issue.number, per_page: 100,
  });
  const existing = comments.find((comment) => comment.user.type === 'Bot' && comment.body.startsWith(MARKER));
  if (existing) {
    await github.rest.issues.updateComment({ ...context.repo, comment_id: existing.id, body });
  } else {
    await github.rest.issues.createComment({ ...context.repo, issue_number: context.issue.number, body });
  }
}

async function run({ github, context, needs, reportDirectory = 'report' }) {
  const body = buildBody({
    needs,
    read: (name) => readReport(reportDirectory, name),
    runUrl: `${context.serverUrl}/${context.repo.owner}/${context.repo.repo}/actions/runs/${context.runId}`,
    sha: context.payload.pull_request.head.sha,
  });
  await upsertComment({ github, context, body });
}

module.exports = { MARKER, MAX_BODY_LENGTH, buildBody, upsertComment, run };
