# P1: from paper notifications to shared evidence reading

The [PAS main site](https://d1ai8ldqsh81fz.cloudfront.net/) retains all original
pages, components and routes. Slack **Open in PAS** links target `/papers/<id>`;
legacy `/reading/?paper=...` and DOI links resolve to the same paper, and an empty
`/reading/` returns to the main site. Personal tools live under **My research**.
The five sidebar groups remain visible to everyone. The December 2026 policy
opens analysis pages; personal research and account administration retain their
respective permissions. Older acceptance observations below describe their dates.

`/attribution` retains the original classification table, filters and review drawer.
The public `/papers` catalogue reuses read-only `PaperReviewPage`, `FilterBar`,
`PaperTable`, `EvidencePanel` and `WikiPanel`, including search, year/confidence/label
filters, sorting and detail drawers. Paper details retain Evidence/Wiki tabs and
links to Markdown and personal tools. `npm run check:navigation` checks all 29
original components and routing; `npm run check:paper-view` distinguishes public
catalogue rendering from review controls. New personal tools must not replace the
old workbench; withdraw a failing addition while preserving existing pages.

The catalogue endpoints `/catalog/paper-view`, `/catalog/papers/<id>/view` and
`/catalog/papers/<id>/wiki` return explicit fields. Shared Wiki sections reuse the
paper compiler but GET neither mutates the original Wiki, invokes generation nor
reads private chat archives. Review notes, raw search records and personal notes
are excluded; private manual uploads are not automatically catalogued. Analysis
APIs and paper-Wiki compilation are public under the current policy; configured
write API keys remain separate. Bibliography requires no sign-in; personal source
reading, bookmarks, notes, conversations and projects use the reader's identity.

**Connect with AC Papers** opens a browser-bound pairing flow: send the generated
`/papers login ...` command to the bot's DM, then return to PAS. Opening Slack
alone is insufficient. Commands expire in five minutes. Anonymous pages do not
poll authenticated sessions and interrupt pending pairing. Switching accounts or
papers clears the previous private view. Main/reading assets are published with
`deploy/unified_frontend.py`; verified backend overlays use `deploy/research_aws.py`.
Legacy reports remain prefix-limited through the analysis-file API. Link changes
do not resend notification history.

## Research tools

- **Source location:** citations and comparison extracts open the exact passage,
  highlight it and show section/page information when available. Abstract-only
  evidence is labelled. Markdown, source verification and download remain available.
- **Annotations:** save highlights and notes privately, with exact Unicode character
  offsets and a SHA-256 source version. Edit/delete your own records. Changed source
  text produces a version warning rather than forcing an old quote onto new text.
- **Evidence comparisons:** choose 2–6 papers and up to eight dimensions (defaults:
  material, method, conditions, baseline, results, limitations). Candidate passages
  retain sources/units. Missing evidence is unknown, not a fabricated metric.
  Add separately labelled interpretations or verified saved passages.
- **Projects:** collect papers, comparisons, annotations and discussions around a
  research question. New projects are private; the creator explicitly manages members.
- **Selective sharing:** copy chosen annotations, comparisons or chat messages to a
  project. Only selected messages are copied, without private page context. Original
  records remain private; adding a paper never copies its personal bookmark notes.
- **Model status:** without credentials, return located source passages. Generation
  failures, absent citations or invalid citation numbers fall back to source mode.
  Valid citation numbering does not establish scientific support.

P1 does not add Scholar scraping or change monitoring schedules. Slack remains the
paper-preview and PAS entry channel; no colleague test messages are implied.

## Team trial

1. Open a Slack paper card and complete your own sign-in.
2. Select **My research & projects**, enter a title/question and create a private project.
3. Open papers and use **Add paper to project**.
4. Choose **Annotate abstract / Locate & annotate passage**, select text, enter a note
   and **Save privately**.
5. Compare 2–6 papers; **Locate passage** returns to source, **Add interpretation**
   records a judgment and **Add a saved passage** adds a verified quotation.
6. Copy selected annotations/comparisons to a project containing their papers.
7. The creator uses **Manage project members** to choose registered colleagues.
   New members see existing project content, not anyone's private workspace.
8. Use **Copy selected to project** for chosen chat messages, or start a project
   discussion with selected papers.
9. Share the project URL yourself. Slack membership and possessing a URL confer no
   PAS project permission.
10. Revocation blocks project, comparison, annotation and historical discussion APIs.
    Open views clear on refresh, focus or the next permission poll; saved copies
    cannot be recalled.

Members can add papers, create their own records and discuss. Only the creator
changes membership or removes project papers; only an annotation/comparison's
creator edits it. Removing a paper does not delete saved evidence artifacts.

## Evidence, privacy and models

Every personal/project request checks owner or current membership. Admin status
never bypasses it, including for a project discussion's original creator. Project
chats lack a personal-owner fallback; older P0 code fails closed on them.
Comparison output contains candidate quotations rather than validated metrics or
automatic rankings. Current density, electrolyte, loading, temperature, iR correction
and baselines can make values incomparable. A failed retrieval is not proof of
non-reporting; papers without full text use only available abstracts. Source HTML
is rendered as text. The server verifies exact paper/section quotations and versions.
Private content never enters the shared retrieval index.

Historical AWS acceptance used `evidence_only`. Anthropic/Kimi adapters include
citation checks, timeouts and fallback, but real generation requires credentials.
Without them there are no model API charges; AWS still costs money. Configure with
hidden input or an existing encrypted SSM parameter:

```bash
backend/.venv/bin/python tools/author-paper-monitor/deploy/configure_reading_model.py --provider anthropic
backend/.venv/bin/python tools/author-paper-monitor/deploy/configure_reading_model.py --provider kimi --parameter /your/encrypted/parameter
```

Never send keys to Slack/chat/web forms. The script changes model settings while
preserving the P1 package. Verify ECS stability, then real-paper answer grounding.
Jev credentials do not replace generation-model credentials. Supplier usage is billed.

## Migrations and dated acceptance

Alembic `0025` adds `research_projects`, `research_project_members`,
`research_project_papers`, `research_project_discussions`, `research_annotations`
and `research_comparisons`. Historical overlays created only these six tables,
rejecting partial/incompatible schemas without stamping unrelated migrations.
`deploy/research_aws.py --apply` runs a real-data canary; `--promote` follows success,
using a SHA-256 verified immutable P0-derived package and retaining data/rollback.

The original regression passed 496 tests. Real PostgreSQL verification covered
20 papers, 10 comparisons, 152 exact passage locations and 78 requests, alongside
P0/Markdown checks; temporary records were rolled back. Isolated HTTPS browser
checks used two temporary users and explicitly synthetic papers, including mobile
layout. They are not scientific evidence. Production acceptance recorded backend
revision 12 and institution revision 10, 78 workflows plus six permission checks,
152 exact quotations, verified frontend HTTPS hashes and completed invalidation;
three temporary identities were removed. No colleague messages were sent.
See `tools/author-paper-monitor/review-evidence/p1-verification.json`.

The later shared-page release used backend revision 15: five real-paper Wiki
checks, three identities, 78 P1 workflows, then 25 live read-only checks and hashes
for seven frontend files. Search, drawers, Wiki and links were browser-tested.
The live sample lacked classifications, so field/privacy cases were tested locally.
A candidate missing a Wiki version constant was fixed and regression-tested before
promotion; it never reached the service. Evidence:
`tools/author-paper-monitor/review-evidence/shared-paper-view-verification.json`.

These checks do not transfer PaperQA/Docling benchmark claims to PAS. Scientific
quality, complex PDF tables and real colleague experience still need acceptance.

## Browser regression

`frontend/scripts/reading_browser_check.cjs` and
`backend/tests/browser/research_server.py` use a temporary SQLite database, HTTPS
certificate and two synthetic users, with paid model keys disabled and cleanup on
exit. Use an already-installed Playwright package/browser; no automatic download:

```bash
cd frontend && npm run build:reading
cd ..
backend/.venv/bin/python tools/author-paper-monitor/deploy/check_research_browser.py --playwright-module /path/to/node_modules/playwright --browser-executable /path/to/chrome-headless-shell
```

The original 13 browser checks passed. Screenshots use labelled fixtures; real-paper
acceptance is recorded separately. Mock-SDK adapter tests are not live model calls.
