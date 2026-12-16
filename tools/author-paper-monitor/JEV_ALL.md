# Jev: eight advisory workflows, costs and acceptance

All eight integrations use **shadow mode**. Existing collection, ingestion,
deduplication, Q&A and Slack delivery remain authoritative. Jev outputs are saved
separately for inspection, annotation and evaluation; they cannot delete papers,
merge authors, replace human decisions or approve graph edges. The historical
rollout had no TypeSafe key. Missing-key paths make no paid inference and do not
invent probabilities. Real response quality, latency and costs require a key and
separate acceptance on AC data.

## Workflows

| Workflow | Entry | Output and boundary |
|---|---|---|
| Author identity | `resolve`, `/papers add` candidate selection | Compare name, institution, ORCID and representative work for at most five candidates. Preserve candidates/order; operator confirms. Conflicting ORCIDs cannot be overridden. |
| Paper versions | Monitor and PAS operator API | At most 20 shared-author/similar-title candidate pairs from the latest 200 records. Store suggestions only; no merge or receipt changes. Not full-corpus deduplication. |
| Recap reading priority | Monitor, `/papers review` DM | 0–4 score, full probabilities and next-reading advice; preview top three scored records. Formal recaps and unscored papers keep existing behavior. |
| Full text/supplements/strong-model triage | Monitor and paper-analysis API | Recommend metadata, full text, supplements, stronger model or human review; do not download or buy extra inference automatically. |
| Retrieval route | Modular RAG routing | Recommend SQL, full text, graph, hybrid or clarification; record advice/original route in trace without changing execution. |
| Answer evidence | After modular RAG generation | Check at most three cited claim/source pairs for support, contradiction or insufficiency, bound to paper/chunk IDs. No answer rewriting or claim of checking uncited/full-answer content. |
| Human-review priority | Queue and paper operator API | Separate advice for the first three queue items; preserve ordering and protect confirmed/train/holdout records. Missing/invalid label-boundary files yield `protected_record`. |
| Graph evidence | After entity extraction and operator API | At most two method/instrument/software candidates, with same-paper source chunks. Distinguish relationship, mention, contradiction and insufficiency. Store independent metadata without approving/deleting edges. |

`POST /api/jev/evaluate` exposes each task for later real-key acceptance. Identity
and routing take explicit context; paper/version/evidence tasks use stored papers
and chunks. Forged request text cannot replace database source evidence.

## Slack and configuration

Use the bot's DM:

- `/papers decisions`: latest workflow suggestions; unevaluated state has no sample probabilities.
- `/papers review`: existing reading-order experiment or missing-key explanation.
- `/papers authors`: Home, including **Eight Jev workflows**, while retaining authors,
  test messages and recap start/pause controls.
- **Review suggestion** records a human label without automatic training or relabelling.

Only the bound operator receives these workflow overviews, advice and feedback.
Even channel commands respond privately. No new Slack OAuth scopes are needed.
Historical DM: <https://app.slack.com/client/T012M3T3U01/D0C6GC4H04F>.

From repository root:

```bash
backend/.venv/bin/python tools/author-paper-monitor/deploy/configure_jev.py
backend/.venv/bin/python tools/author-paper-monitor/deploy/configure_jev.py --status
backend/.venv/bin/python tools/author-paper-monitor/deploy/configure_jev.py --check
backend/.venv/bin/python tools/author-paper-monitor/deploy/jev_admin.py status
backend/.venv/bin/python tools/author-paper-monitor/deploy/jev_admin.py decisions
```

Hidden input accepts a TypeSafe key, makes one real call using an existing public
paper and saves encrypted SSM `/paper-attribution-dev-author-monitor/jev` only on
success. This call is not an accuracy evaluation. Keys never enter chat or shell
arguments. The connection is direct TypeSafe, not OpenRouter. `--status` makes no
model call; `--check` tests the existing key.

Monitor, PAS backend and Slack author worker can read only that exact SSM parameter.
Backend/Slack cache up to 60 seconds; the monitor reads each run. The separate
operator credential `/paper-attribution-dev-author-monitor/jev-admin-key` is read
and sent privately by `jev_admin.py`; it is not a TypeSafe billing key.

Example request:

```json
{"task":"retrieval_route","context":{"query":"How many papers did the monitored authors publish this month?"}}
```

```bash
backend/.venv/bin/python tools/author-paper-monitor/deploy/jev_admin.py evaluate --input /absolute/path/request.json
```

See `EvaluationIn` in `backend/app/api/jev.py`: paper tasks use `paper_id`, version
tasks add `other_paper_id`, and evidence adds `chunk_id`/`context.quote`. Quotes must
be real substrings of the specified chunk. Shared daily limits/protections apply.

## Dated pricing and limits

The 2026-10-05 [TypeSafe price reference](https://docs.typesafe.ai/models) recorded
pinned `jev-1.13.0` at US$0.042 per million input tokens, output free. This is a
historical rate, not a current quote. The key authenticates an account; usage spends
its credit/balance. No free allowance was established. For example, 10,000 monthly
calls at 3,000 input tokens would cost US$1.26 for this model alone, not an actual
PAS bill; AWS, other models and later rates are separate.

All AWS Jev workflows share an atomic DynamoDB limit of **20 attempts per UTC day**.
Errors/interruption consume attempts; retries do not bypass the limit. This is not
a dollar cap because input length matters. Original reading scoring permits eight
calls/45 seconds per run; newer version/analysis advice shares eight calls/30 seconds.
HTTP timeouts are four seconds for new workflows and eight for original scoring,
without automatic retry or redirects. Standalone configuration checks are outside
the worker allowance.

Successful results cache by complete input, question version, research direction
and model version. Errors cool down at least 24 hours for the same input; exhausted
allowance waits until the next UTC day. Cost reports estimate only successful
responses with usage; missing usage stays unknown, and failed/configuration costs
are excluded. Supplier billing remains authoritative. With no key, the historical
rollout made zero Jev inference calls; AWS still incurred baseline costs.

## Independent human evaluation

Each success records input, task/model versions, fingerprint, complete probability
distribution, API confidence, token usage, latency and estimated input cost. API
confidence is not measured AC accuracy or calibration.

Export predictions-hidden CSV, label independently, then compute per-task accuracy,
MAE and multiclass Brier:

```bash
cd tools/author-paper-monitor
AWS_PROFILE=pas-sdl0-dev AWS_DEFAULT_REGION=ca-central-1 SLACK_TABLE=paper-attribution-dev-slack ../../backend/.venv/bin/python -m paper_monitor.jev_evaluation --out /absolute/path/jev-review

AWS_PROFILE=pas-sdl0-dev AWS_DEFAULT_REGION=ca-central-1 SLACK_TABLE=paper-attribution-dev-slack ../../backend/.venv/bin/python -m paper_monitor.jev_evaluation --out /absolute/path/jev-review   --labels /absolute/path/jev-review/jev-workflow-labels.csv --reviewer YOUR_NAME
```

Cloud reads need SSO; without `SLACK_TABLE`, use local `JEV_STATE_DB`. Validate the
whole CSV before storing labels. Export is limited to the latest 50 decisions and
is neither whole-corpus statistics nor an independent holdout study. Existing CSVs
are not overwritten: use a new directory. Unlabelled reports show counts, not
invented accuracy. The original reading-ranking evaluator also supports ranking
metrics such as NDCG; consult the evaluator code/README for that separate workflow.

## Historical deployment acceptance

No database migration was required. A SHA-256 overlay added only Jev files and five
narrow hooks to the running immutable backend image; unrelated local code was not
bundled. An isolated Fargate task preceded promotion, with the previous revision
retained by `deploy/jev_backend.py`.

- 132 monitor/Jev tests and 43 Q&A/entity/review/retrieval/chat/full-text regressions
  passed, along with Ruff.
- Real PAS papers/chunks exercised all eight APIs in missing-key mode without
  changing RAG routing. Review protection handled missing evaluation lists; three
  omitted boundary CSVs were restored with contents matching Git. Existing train,
  validation and frozen-test assignments remained protected after opening the corpus.
- Synthetic responses stayed in local contract tests, not production decisions.
  Real inference, benefit, calibration and billing were not accepted without a key.
- Backend revision `paper-attribution-pas-dev-backend:6` was stable; monitor revision
  `paper-attribution-dev-author-monitor:9` exited 0. Eight public operator endpoints
  returned 200 with authorization, unauthorized calls 401 and forged quotations 422.
  Two stacks updated; the then-current daily schedule stayed enabled.
- That collection read 177 OpenAlex records and retained 163 unique papers/PAS
  receipts, zero new. Slack accepted the operator overview and Home update. The
  82-member roster retained 81 enabled identities and one unresolved identity.
- Evidence: [workflow verification](review-evidence/jev-eight-workflows-verification.json).

The later Scholar transition disables the old polling schedule; consult the
Microsoft 365 runbook before any activation. These revision/test counts describe
the historical release, not current production acceptance.
