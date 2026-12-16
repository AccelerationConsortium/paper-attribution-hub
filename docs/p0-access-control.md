# PAS P0: account administration and personal-data isolation

Initial implementation: 2026-10-06. AWS: `pas-sdl0-dev`, `ca-central-1`.

## Access policy updated on 2026-12-16

Analysis pages and data APIs are public, without sign-in or an admin role. This
includes institution comparison, attribution analysis, exports and legacy reports;
the navigation no longer shows admin locks for these destinations. Personal notes,
conversations and projects still require sign-in and ownership/membership checks.
Account-role changes, disabling accounts and access audits remain administrative.
Historical Wiki synthesis drafts can contain private chat content and retain
restricted access. Existing write API keys and Jev service keys remain enforced.
These page locks use PAS/Slack sessions, not Cognito. Historical deployment
records below do not establish that this new policy has been released.

## Entry points and sign-in

- Public papers and Evidence/Wiki: <https://d1ai8ldqsh81fz.cloudfront.net/papers>.
- Public attribution workspace: <https://d1ai8ldqsh81fz.cloudfront.net/attribution>.
- Personal bookmarks, Markdown, Q&A and group discussions: sign in from a paper.
- Account administration: `/reading/?manage=members`.

Click **Connect with AC Papers**, send the generated `/papers login ...` command
in the bot's private Slack conversation, and keep the PAS tab open. Identity is
bound to the browser; no bot token is copied. Slack installation or a monitoring
subscription does not confer an administrative role. The original administrator
was verified workspace owner `U07K96PT5CL` in `T012M3T3U01`; new accounts are
members. Administrators can grant/revoke roles or disable accounts. Disabling
revokes sessions; re-enabling requires a new sign-in. At least one active admin
must remain, with initialization and subsequent changes audited.

## Data boundaries

| Content | Access |
|---|---|
| Bibliography and analysis pages/APIs | Public |
| Personal bookmarks, notes and conversations | Owner only |
| Shared project/discussion content | Explicitly invited members |
| Someone else's private records | Unavailable, including to admins |
| Account changes and access audits | Admin only |

Authorization is checked server-side. Forged user headers or API/service keys do
not confer an account identity. Personal functions use `reading`/`research` APIs;
public catalog views retain their explicit field restrictions. Admin status does
not bypass owner or project-membership checks.

New reading discussions retrieve paper source text and public bibliography, not
institution rankings, private annotations, internal review records, Wiki-management
content or arbitrary SQL. An empty selected-paper set does not widen to the corpus.
Identity and membership are rechecked after generation and before streaming.
Sharing creates a separate group discussion containing only selected messages;
the original remains private. Revoked members lose subsequent access. Pre-P0 chats
lack reliable content-policy markers: only already-authorized admins can read
their own eligible history; it cannot receive new AI answers or broader sharing.
There is no admin backdoor to other users' conversations.

## Gateway, assets and deployment

Analysis routes are public; personal routes retain identity checks and account
administration retains admin checks. Swagger/OpenAPI remain disabled publicly.
The standalone institution service no longer probes PAS for admin authorization.
Legacy reports and data remain under S3 `protected-legacy/`, read through the
public analysis-file API, which restricts keys to that prefix. CloudFront routes
old static files to that API; its direct S3 grant does not expose arbitrary data.
Identity-bearing API responses use `no-store`; cookies are forwarded and API TTL
is zero. Previously downloaded copies cannot be recalled by revoking access.

P0 added `pas_admin_grants` and `pas_access_audit` through Alembic `0024`.
Historical production overlays created only validated additive tables without
falsely stamping unrelated migrations. Bootstrap runs once; revocation is not
undone at restart. Immutable SHA-256 overlays were verified before promotion.
Full-image releases must remove obsolete overlay startup commands so old code
cannot override a new image. Temporary test identities are removed by transaction
rollback or `finally` cleanup.

Deployment tools under `tools/author-paper-monitor/`:

- `deploy/access_aws.py`: build an overlay, run isolated tasks, verify and promote.
- `deploy/access_frontend.py`: public entry, reading UI and CloudFront routing.
- `deploy/run_access_live.py`: three-identity CloudFront/ALB/S3 verification and cleanup.
- `aws/scripts/publish_frontend.sh` at repository root: publish both frontend builds.

Historical snapshots, task ARNs, hashes and logs are ignored under
`deploy/build/p0-*`. Task snapshots use mode 0600 and may contain configuration;
never post or commit them. A rollback must preserve personal-data authorization,
including when restoring an older image.

## Historical acceptance and Slack previews

P0's combined regression passed 483 tests, not every repository test. Coverage
included cross-user/workspace isolation, CSRF, expired/disabled sessions, last-admin
and concurrent revocation, legacy sharing, retrieval boundaries, in-flight
revocation, migrations and management API contracts. Reading type checks and
production builds passed. A real PostgreSQL three-identity task and 53 HTTPS,
ALB and S3 checks passed, with temporary identities removed. At that time the
institution page redirected anonymous users; that historical expectation is
superseded by the December public-analysis policy. This was not manual acceptance
of every browser interaction.

Slack cards no longer repeat the entire author roster. `Tracked` retains matched
monitored authors. Preview text uses an existing one-sentence summary, up to three
source keywords, title-derived phrases, then the first abstract sentence; omit it
when evidence is insufficient. It never invents a finding or repeats a full title.
OpenAlex keyword selection was verified against the real API. The example lacking
keywords used **Geometric Representation Learning · Novel View Synthesis** from
its title. Full authors remain in paper data. Keyword previews add no LLM calls;
optional summaries keep their existing configuration. Changes affect future
notifications/tests, not previously sent Slack messages.
