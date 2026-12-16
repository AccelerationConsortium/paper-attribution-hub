# PAS cloud development

Use GitHub Codespaces for routine Python, React, database and terminal work.
The Codex VS Code extension is included; sign in with your own Codex account.
GitHub stores tracked source and research artifacts. AWS hosts production PAS,
paper monitoring, Slack integration and production data. Stopping a Codespace
does not stop production notifications.

## Start development

1. Discover and reuse the existing Codespace with `gh codespace list` for
   `AccelerationConsortium/paper-attribution-hub` (formerly
   `SissiFeng/paper-attribution-hub`). The historically verified workspace was
   [PAS research development](https://pas-research-development-x9qp6vv9r7qf69p7.github.dev).
   Resume it when available. If recreation is necessary, use the development
   branch and `.devcontainer/devcontainer.json`. Initialization installs Python
   3.12, Node 22 and dependencies, builds both frontends and runs tests. Wait for
   `PAS setup complete`. The checkout is `/workspaces/paper-attribution-hub`.
2. Run `bash scripts/cloud/preview.sh`; open port 8877 at `/fixture`. Keep the port
   **Private**. Synthetic member/admin identities and two explicitly synthetic
   papers support page checks in a separate SQLite database.
3. Run `bash scripts/cloud/check.sh` before committing and pushing. Rebuild after
   frontend edits because the preview serves build output.
4. Stop the Codespace when finished. Keep the existing 15-minute idle stop.
   Stopped instances still consume storage; consult GitHub Billing for allowances.

## Production and credential boundaries

- Never commit `.env`, databases, temporary sessions, virtual environments or
  `node_modules`. Preview data under `.local/cloud-preview` is disposable and
  contains no production user notes.
- Production Slack/API credentials stay in AWS SSM. Devcontainers do not receive
  production credentials. Use your own AWS SSO login when required; never copy
  credential caches into another host, image or repository.
- `cloud/**` acceptance workflows do not deploy. A merge to `main` can deploy to
  AWS. Do not overwrite production task definitions or databases as part of
  moving a development workspace.
- Codex Cloud can reuse `scripts/cloud/setup.sh`; Codespaces is the default.
- Commit and push important source. Uncommitted files and local databases are not
  reliable backups. Verify the independent backup manifest before deleting data.
- Analysis pages are public under the December 2026 access policy. Personal notes,
  conversations and projects still require identity and ownership checks.

Acceptance covers both frontends, navigation and paper-view contracts, author
monitoring, public catalogue access and personal research permissions. It is not
an exhaustive scientific algorithm regression.

## Historical migration: 2026-10-07

The migration branch was `cloud/pas-workspace-2026-10-07`. Commit `21d6276`
preserved the original workspace and `2c5b1c8` enabled remote terminals. These
were not merged to auto-deploying `main` during the migration. Acceptance runs
`37644889130` and `37645456851` passed 165 monitor and 45 permission tests plus
both frontend builds and navigation contracts. Container commit `3735146`
passed [acceptance](https://github.com/SissiFeng/paper-attribution-hub/actions/runs/37647427147).
The workspace also passed 210 tests with Python 3.12.11 and Node 22.23.3; member
paper/Wiki pages were opened, port 8877 was Private, and anonymous administrative
requests returned 401 under the access policy at that time. All 29 original
page components were retained. An obsolete Yarn apt source was removed without
disabling signature checks.

Independent archive, excluding credentials, dependencies and caches:

```text
s3://paper-attribution-artifacts-dev-247893369214/workspace-backups/20261007T153551Z/workspace.tar.gz
SHA-256 e4cf353e7cc30331ac9d973120a5be486a5bfc51f6f4774d5e295506e6cab5f0
3,387 files; 659,201,259 bytes
```

The manifest uses the same path with `.manifest.json` appended. Download with an
authorized SSO identity, verify the hash, and extract into a separate directory.
Do not overwrite active work or restore a local database into production.
Only `backend/.venv`, `frontend/node_modules` and `remotion/node_modules` were
removed locally, reclaiming 2,708,893,696 bytes. Source, papers, databases,
reports and Git history were retained. Reinstall through `setup.sh`; Remotion
separately uses `npm ci --prefix remotion`.

For first-time AWS use, run `aws configure sso --profile pas-sdl0-dev`, using
`https://d-9d67418437.awsapps.com/start` and region `ca-central-1` as appropriate
for the existing organization. Sign in rather than copying cached credentials.
Remote Git commands through `gh codespace ssh` must run in `bash -lc` so
Codespaces supplies its short-lived Git credentials.

## Continuing work

Read the [technical handover](HANDOVER.md), [access policy](p0-access-control.md),
[P1 research workspace](p1-research-workspace.md), [P2 exploration](p2-research-exploration.md),
and the monitor's [Microsoft 365 guide](../tools/author-paper-monitor/SCHOLAR_MICROSOFT365.md)
and [reliability runbook](../tools/author-paper-monitor/SCHOLAR_RELIABILITY.md).
Preserve existing PAS analysis pages, public Evidence/Wiki components and user
ownership boundaries. Admin status never grants access to another user's notes.

Microsoft 365 application access and real publication-alert acceptance remained
pending in the migration records. Outlook web delegation does not authorize the
AWS application. OpenAlex polling was subsequently paused. Jev configuration
exists but no model key was configured in those records. Do not describe either
integration as active without new evidence. The October 7 monitor snapshot showed
zero new papers and no errors/backlog; it is historical, not proof of current health.
