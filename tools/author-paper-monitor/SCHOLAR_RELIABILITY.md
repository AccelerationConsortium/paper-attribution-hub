# Scholar mail monitoring: reliability and operations

This runbook records the 2026-10-16 repair. Live Microsoft 365 still required IT
application authorization, credentials and real-publication-mail acceptance.
Code/tests/deployment do not replace that acceptance; collection stays disabled
until it passes. See [Microsoft 365 setup](SCHOLAR_MICROSOFT365.md).

## Dated release evidence

- Verified source: `ac288486e6d695e0a197d892e2046a7d1a9f1543`.
  [CI](https://github.com/SissiFeng/paper-attribution-hub/actions/runs/38897972329)
  passed 218 monitor and 49 backend tests, both frontend builds and all 29 original
  page-preservation checks.
- Monitor task revision 21; monitor, Slack and watchdog stacks were UPDATE_COMPLETE,
  with running package SHA-256 values matched individually.
- A real AWS **synthetic** canary exercised S3 raw-mail/checkpoint restoration,
  quarantine/replay and stable RDS IDs. Database transactions rolled back. It was
  not acceptance of live Microsoft email.
- Two TEST alert/recovery DMs went only to the verified operator, with receipts and
  no duplicates on repeat. Production remained `awaiting_mailbox` without false recovery.
- Old OpenAlex 401 events were checked against later success, archived privately and
  individually acknowledged; the failure queue emptied and its alarm recovered.
  There was no queue purge or invented success timestamp.
- S3 retention policies were read back and the checkpoint backed up. Lifecycle
  deletion is asynchronous, not proof of immediate version reclamation. Verification
  prefix artifacts retain seven days.
- A separate SNS alert topic existed; no email recipient/subscription was selected.
  IT credentials and real-mail acceptance remained pending; 15-minute rule DISABLED.

Evidence: [verification JSON](review-evidence/scholar-reliability-verification.json)
and [82-member coverage CSV](review-evidence/scholar-alert-coverage.csv).

## Processing and recovery

1. Read Graph delta for the fixed shared mailbox/folder without modifying mail.
2. Identify each alert by mailbox identity plus ImmutableId. Encrypt raw MIME in
   private S3 under a SHA-256 name; persist that state before advancing a page cursor.
3. Parse independently. Every candidate title needs valid metadata. Incomplete
   layout, unmatched authors or unreadable originals retain errors/retry state;
   other messages continue.
4. Commit parsed papers and the processing-complete marker together. Restart replays
   unfinished originals with saved identifiers; Graph need not return old messages.
5. PAS uses permanent IDs. Later DOIs update existing papers; conflicting candidates
   require review, without merging Wiki, notes or user data. One failed ingest does
   not block the rest.
6. Each Slack user has an independent queue/receipt. Persist `sending` before API
   calls and `posted` after receipts. Honor 429 Retry-After; timeouts/5xx remain
   uncertain for reconciliation rather than blind resend.

Mail states: `captured -> ready -> processed`; exceptions `fetch_retry` or
`quarantined`; non-publication alerts `ignored`. Raw mail is never public or part
of the ordinary paper API. Code reads only the dedicated folder; the IT grant
still covers the whole shared mailbox. Keep SQLite+S3 checkpoints/PostgreSQL locks;
this repair does not migrate the state store. Cards require two checkpoints
(before/after send), down from four. A future high-concurrency design may move
state/outbox to PostgreSQL and split delivery tasks, but that is not implemented here.

## First activation and historical mail

Configuration previews show titles, authors, URLs, arrival times and delivery scope.
`notify_after` defaults to verification time. Earlier mail ingests to PAS without
Slack backfill. Use real Graph arrival time; missing timestamps quarantine the
message rather than guessing.

```bash
python3 tools/author-paper-monitor/deploy/configure_scholar_graph.py   --client-id '<from IT>' --folder-id '<from IT>'   --secret-expires-at '2027-04-01T00:00:00Z'
```

After checking originals, retain the same `--notify-after` and add
`--accept-publication-sample --expected-paper-count N --save`. Empty folders,
confirmations, partial parsing, author quarantine and incomplete pagination cannot
pass. Rotate credentials without changing delivery scope or author mappings;
expiry enters operational warnings 30 days in advance. Before scheduling, dry-run
in a separate prefix, then verify actual PAS IDs/links, Slack receipts and replay
for an explicitly inspected test scope. A synthetic canary cannot replace real mail.

## Quarantine, retries and author coverage

Read or request retry without sending notifications:

```bash
python -m paper_monitor mail --db state.db
python -m paper_monitor mail --db state.db --retry-id '<reported ID>'
```

AWS equivalents are `--mail-report` and `--retry-mail ID`; neither collects/sends
or updates the last-success time. Repair mappings/parsing before requesting retry;
never mark a bad message processed. Unknown authors/layouts retry hourly; fetch
failures honor their retry delay on the next run. Invalid deltas rescan but completed
ImmutableIds remain skipped.

```bash
python3 tools/author-paper-monitor/deploy/scholar_coverage.py --export /tmp/scholar-coverage.csv
python3 tools/author-paper-monitor/deploy/scholar_coverage.py --import-csv /tmp/scholar-coverage.csv
# Inspect validation, then add --apply.
```

`profile_url` must be a Scholar author profile. `alert_created` and
`subscription_confirmed` are true/false; names/person_id must match the roster.
Import neither creates Google subscriptions nor changes personal Slack subscriptions
or unresolved identity status. `last_received_at` and `publication_messages` derive
from real processing, not CSV claims. Home distinguishes unverified creation,
created/unconfirmed, confirmed and actual publication mail received.

## Alerts and retention

- `/papers status` separates mailbox success, PAS sync and Slack delivery checks.
  An empty successful scan is healthy; collection staleness starts after 45 minutes.
- Report quarantines, ingest backlog, uncertain sends and expiring credentials
  separately. Quarantine does not crash ECS or create repeated failed-task messages.
  Independent SNS email alerts cover Slack outages.
- SNS requires recipient confirmation; PendingConfirmation is not delivery readiness.
  Do not test failures in a broadcast channel.
- Current S3 state has no expiration/cold archive. Old versions expire only after
  seven days and beyond the ten newest noncurrent versions. Code packages stay
  directly downloadable; Terraform and deployment scripts agree.
- Processed/ignored originals retain 90 days, and only expire after all references
  have been processed for over 90 days. Old S3 original versions retain seven more
  days. Pending, quarantined and fetch-failure records never auto-expire.
- Inspect tasks/logs, preserve evidence and individually acknowledge resolved queue
  messages. Never purge the queue or fabricate success/recovery.

## Cloud verification and deployment

Build/test in Codespaces; AWS operations use an authenticated SSO environment.

```bash
backend/.venv/bin/python -m pytest tools/author-paper-monitor/tests -q
```

Deploy the monitor with `--source scholar --slack-app paper-attribution-dev-slack`,
retaining Jev shadow settings and omitting `--enable-schedule` until accepted.
`deploy/slack_aws.py --code-only --apply` preserves live settings and permissions.
`deploy/health_aws.py --alert-email '<operator email>' --apply` creates independent
SNS alerts; omitting the address preserves existing subscriptions and creates none
on a new installation. `deploy/storage_policy.py` previews policy; inspect before
`--apply`. It does not synchronously clear old versions.

`--verify-reliability` requires `author-monitor/verification/<unique ID>`. It tests
real S3 readback/restoration, quarantine/replay, stable RDS IDs and Slack `auth.test`;
SQL rolls back, no test papers persist and no messages are sent. Output explicitly
states `synthetic: true`, `graph_live_test: false`, `slack_messages_sent: 0`.

Original references: [Graph delta](https://learn.microsoft.com/en-us/graph/delta-query-messages),
[Slack limits](https://docs.slack.dev/apis/web-api/rate-limits/),
[S3 lifecycle](https://docs.aws.amazon.com/AmazonS3/latest/userguide/intro-lifecycle-rules.html).
