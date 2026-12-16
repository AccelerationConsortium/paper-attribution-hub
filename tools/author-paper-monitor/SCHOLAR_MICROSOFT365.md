# Microsoft 365 shared mailbox to PAS and Slack

## Verified state on 2026-10-14

At the user's request, the old OpenAlex polling schedule was disabled in AWS and
replaced by a planned Google Scholar author-mail workflow. Production papers,
subscribers and receipts were preserved. Outlook web access by
`sissi.feng@utoronto.ca` confirmed `comms.acceleration@utoronto.ca` and its
**Google Scholar Alerts** folder. It contained only **Confirm your Scholar alert**
for **Alan Aspuru-Guzik - new articles**. The confirmation link returned **Alert
confirmed**, but this is not a publication alert or parser/ingestion acceptance.

Entra application registration returned 401 / **You do not have access**. Outlook
delegation does not authorize an AWS background application. University IT must
configure application access. Graph read-only connection, delta pagination,
checkpoints, configuration and tests exist. Until authorization and a real paper
alert pass acceptance, schedules stay off and state stays `awaiting_mailbox`.
Pending integration must not be described as a recovered service.

## Workflow and author coverage

```text
Scholar author profile / New articles subscription
  -> comms.acceleration@utoronto.ca
  -> Outlook rule moves original mail to Google Scholar Alerts
  -> AWS reads that folder every 15 minutes after activation
  -> author validation and deduplication -> PAS -> individual Slack DMs
```

The mailbox can retain other uses. Move originals with a rule; do not manually
forward or change sender/body. Use author-page **New articles** alerts, not general
Google keyword alerts or citation-increase notices. Keep unrelated mail outside
the folder. Confirmations are ignored; unknown authors/layouts are retained and
alerted per message while valid messages continue. See [reliability](SCHOLAR_RELIABILITY.md).

An 82-member roster is not 82 confirmed Scholar subscriptions. Only Alán's
subscription had been confirmed. First accept a real publication email, then have
an intern verify each author profile, subscribe the shared mailbox, complete each
confirmation and record name/profile URL/date. Use explicit `author_aliases` for
name differences, never ambiguous-name guesses. Author/subscription maintenance
is coordinated by the operator; personal `/papers pause` remains recipient-only.

Latency is arrival-to-next-scan plus processing, not publication-to-15-minutes.
Google indexing, delivery frequency and profile omissions are outside PAS control.
With OpenAlex polling disabled there is no polling backfill from that source;
an empty folder does not establish that no new papers exist.

## University IT configuration

Create a single-tenant **PAS Scholar Mail Reader** application in tenant
`78aac226-2f03-4b4d-9037-b46d56c55210`, using Microsoft Graph client credentials.
No personal password/refresh token, `Mail.Send` or `Mail.ReadWrite` is needed.
Prefer Exchange **Application RBAC**, granting `Application Mail.Read` only to the
shared mailbox. Administrators must substitute placeholders and check policy:

```powershell
Connect-ExchangeOnline
New-ServicePrincipal -AppId <client-id> -ObjectId <enterprise-service-principal-object-id> -DisplayName "PAS Scholar Mail Reader"
New-ManagementScope -Name "PAS-Scholar-Mailbox" -RecipientRestrictionFilter "PrimarySmtpAddress -eq 'comms.acceleration@utoronto.ca'"
New-ManagementRoleAssignment -App <enterprise-service-principal-object-id> -Role "Application Mail.Read" -CustomResourceScope "PAS-Scholar-Mailbox"
Test-ServicePrincipalAuthorization -Identity <enterprise-service-principal-object-id> -Resource comms.acceleration@utoronto.ca
Test-ServicePrincipalAuthorization -Identity <enterprise-service-principal-object-id> -Resource sissi.feng@utoronto.ca
```

The shared-mailbox check must be InScope=True; the personal mailbox and another
negative-control mailbox must be False. ObjectId is the **Enterprise Application
service principal ID**, not the app-registration object ID. Do not also grant
unscoped tenant-wide Graph `Mail.Read`: additive grants can bypass the restriction.
Authorization tests do not replace inspection of Entra grants. Allow propagation;
inspect IT configuration before interpreting a first 403 as a code failure.

Microsoft's permission boundary is read-only access to the **whole shared mailbox**,
not a folder-only grant. Code restricts calls to a fixed mailbox/folder and does not
read personal mail or other-folder bodies, mark read, move, delete or send mail.
IT supplies the client ID, Graph folder ID, scope-verification results and application
credentials through an approved secure channel, with expiry/rotation ownership.
Expired credentials generate collection-failure alerts. Never place secrets in Git,
chat or email bodies.

References: [Application RBAC](https://learn.microsoft.com/en-us/exchange/permissions-exo/application-rbac),
[client credentials](https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-client-creds-grant-flow),
[message delta](https://learn.microsoft.com/en-us/graph/api/message-delta?view=graph-rest-1.0).
These links preserve the original runbook references; organization policy governs setup.

## Configure and accept before activation

Build/test in Codespaces. The local configuration tool needs only the standard
library and AWS CLI. Sign in through AWS SSO; the secret is entered without echo:

```bash
python3 tools/author-paper-monitor/deploy/configure_scholar_graph.py   --client-id '<client ID from IT>'   --folder-id '<Graph folder ID from IT>'   --secret-expires-at '<ISO expiry including timezone>'
# Inspect the read-only report, then add --save to persist an SSM SecureString.
```

The tool verifies folder name, delta pages and actual message parsing, but writes
no papers/Slack messages, enables no schedule and saves no test cursor. A confirmation
alone yields `publication_sample_verified: false`. Connection settings can be saved,
but deployment activation requires a real paper sample. Inspect the original and
preview; use `--accept-publication-sample --expected-paper-count N` to accept it.
Partial parsing/quarantined mail cannot pass. `notify_after` defaults to verification
time; older messages ingest without notifications. Rotation must retain the original
`--notify-after` and cursor; it must not reset historical delivery scope.

The operator must then:

1. Verify author, title, URL and deduplication for one real new-paper alert.
2. Use a copied checkpoint and separate S3 prefix for ECS `--dry-run`; never dry-run
   against production state. Verify no OpenAlex/arXiv collection and no PAS/Slack writes.
3. Back up the production checkpoint and run Scholar production once manually.
   Verify PAS and per-recipient Slack receipts, no parser errors and no duplicate
   notification when an existing paper is matched.
4. Replay the same batch and verify no duplicate papers/deliveries. Inspect and
   retain `notify_after`. If a delivery test needs an earlier boundary, inspect every
   paper in the expanded scope before selecting a boundary preceding the test sample.
5. Enable the existing CloudFormation Scholar task/15-minute rule and set DynamoDB
   `settings.monitoring.state=active`. `deploy/aws.py --source scholar --enable-schedule
   --apply` validates the sample and synchronizes state. Review narrow live-template
   changes; do not replace backend image/database as part of this operation.
6. Verify the next scheduled execution/watchdog. Archive evidence and acknowledge
   individual resolved failure-queue messages; never purge the queue or invent a
   `last_success_at`. Successful empty-folder scans are healthy.

## Reliability boundaries

Raw alerts are saved privately to S3 and checkpointed before advancing page cursors.
Valid parsed records and processing completion commit together; bad messages retain
originals, reasons and retry paths. MIME is fetched only for Scholar senders in the
dedicated folder; confirmations retain metadata only. Pagination URLs are pinned to
the Graph host/mailbox/folder, redirects rejected, and logs exclude secrets, raw
messages and cursors. 429/503 honor Retry-After on subsequent runs. Expired deltas
rescan while completed ImmutableIds remain deduplicated.

Limits: 20 pages/run, 100 messages/page, 450-second mail budget, 2 MB/response.
Unfinished pages resume; oversized/transiently unreadable messages retain individual
retry state. DOI/arXiv/title-plus-author matching, ingest-before-notify and manual
reconciliation of uncertain Slack sends remain. Changed titles without shared IDs
or abbreviated authors can still produce duplicates; absolute zero duplication is
not guaranteed. Scholar mode neither scans OpenAlex/arXiv nor requires OpenAlex IDs
or keys. Crossref may enrich a new paper; it is not another polling source.

After activation, no successful scan for 45 minutes alerts separately from parsing
quarantine, PAS backlog and Slack delivery failures. Pending authorization does not
create fake failures/recoveries; existing uncertain deliveries/backlogs remain visible.
