# P2: finding and screening papers around a research question

Open [PAS My research](https://d1ai8ldqsh81fz.cloudfront.net/research), choose
**My research & projects**, and create/open a project. Existing paper details,
Evidence, Wiki, Markdown, P1 annotations/comparisons/discussions and analysis pages
remain available. Analysis pages follow the public-access policy; projects remain
private to explicitly authorized members.

## Four tools

| Tool | Behavior | Evidence and limits |
|---|---|---|
| Related work | Literal keyword/phrase matching in public PAS titles/abstracts; show reasons, add to project or screening | Not web search or semantic similarity. Rank at most the newest 500 matches by matched phrase count; display 50 and request narrower queries when truncated. |
| Method map | Connect project papers to source-verified method phrases, recorded citations and researcher hypotheses | Exact source text, version and offsets are required. Mention is not use; citation is not support. Manual links are labelled Researcher hypothesis. |
| Screening | Separate Include/Exclude/Undecided decisions and reasons for each member | Does not alter project membership. Include/Exclude require reasons; versions reject stale overwrites. Saved candidate decisions remain in the queue even if the paper is not yet in the project. |
| Project updates | The creator enables phrases; scan new arrivals every 15 minutes and record per-person read status | Arrival in PAS, not publication time. One alert per project/paper; changing phrases or re-enabling starts a new baseline without historical backfill. |

Method maps inspect up to 100 project papers, their abstracts and first 80 source
sections. Common phrases and existing `uses_method` extraction are verified against
the original. The preview shows at most eight papers/eight methods; the evidence
list includes discovered links. No detected edge does not prove no scientific link.

Alerts search titles/abstracts, so missing metadata, full-text-only mentions and
not-yet-ingested papers may be delayed or missed. Arrivals before activation are
not replayed. Each scan processes 1,000 matches and continues later; show the latest
200 alerts/1,000 screening records with truncation notices. Disabling the project
creator's account stops automatic scans.

## Team trial

1. Sign in from a Slack card, then open **My research & projects**.
2. Create a private project and research question.
3. Search **Related work**, for example `Bayesian optimization, catalyst`, inspect
   reasons and choose **Add to project**.
4. In **Method map**, select a method to highlight papers and **Locate connection
   evidence** to inspect text. Propose a manual link between two project papers
   with a rationale and up to two source annotations already shared to the project.
5. Save individual screening decisions/reasons; disagreements appear together.
6. Configure **Project updates**, enable and save. Criteria are human guidance, not
   claimed semantic rules. **Check now** runs immediately; the server schedules scans.
7. Explicitly choose colleagues in **Manage project members**, then share the URL
   yourself. A Slack group or shared URL does not grant access.

All P2 APIs verify project membership, including workspace and revocation. Admins
cannot bypass it. Personal notes/bookmarks/chats and institution analytics are not
used for related-work retrieval or method extraction. Hypotheses, reasons, terms and
alerts are visible to current and future project members; read markers are personal.
Only the creator configures alerts; only a hypothesis author removes it. Revocation
blocks requests and clears open views on polling/focus/refresh, but cannot recall
screenshots or saved copies. Project alerts stay in PAS and do not reveal research
interests to Slack. Author-monitor notifications continue independently.

P2 needs no new model key, does not call Jev/generation models and sends no project
questions/private data to a model. Existing AWS costs remain. Scholar/Outlook is a
separate ingestion integration.

## Operations, migration and rollback

Alembic `0026` owns five new tables. Historical AWS overlays created only those
tables after validating columns, primary/foreign keys; partial schemas stop the
upgrade without stamping unrelated migrations. `PAS_EXPLORATION_WORKER=1` starts a
lifecycle worker: once at startup, then every 900 seconds. Database project-row
locks serialize scans/rule changes and the project/paper primary key deduplicates
across replicas. The UI warns after 45 minutes without a successful scan, including
never-successful watches. Logs record exception types, not private phrases, titles
or SQL parameters.

`deploy/exploration_aws.py --apply` builds a SHA-256 immutable package and isolated
canary; after success `--promote` updates the service. The original release overlaid
only P2 files on saved backend package 15. `deploy/unified_frontend.py` publishes
both UIs. Existing dated asset-access settings describe that release; the current
public-analysis policy supersedes admin-only analysis gates.
Rollback restores saved backend/frontend versions without dropping P2 tables.
Never run a destructive downgrade over user data. Promotion refuses changed
service/candidate baselines; a later release must re-establish its baseline.

## Acceptance recorded on 2026-10-06

- 51 related backend tests: P0/P1 regression, P2 isolation, sources, deduplication,
  version conflicts, migrations and worker lifecycle.
- Both builds, 29 original routes and public read-only Papers/Wiki checks passed.
- Isolated AWS canary: 20 real papers, 83 P2 requests, 37 exact method locations;
  existing 78 P1 requests and 152 source quotations also passed; records rolled back.
- Local browser: labelled papers/two synthetic users, search, project addition,
  source location, hypotheses, independent decisions/conflicts, deduplicated alerts,
  personal read markers, links/revocation and 390px layout; screening survived reopen.
- Production CloudFront: 83 P2 checks plus 25 page/API/file checks, hashes for seven
  files matched, backend revision 16 stable, institution revision 10 retained and
  invalidation completed.
- Scheduled acceptance did not invoke manual checking. A synthetic arrival was
  discovered by the production worker after 737 seconds; exit 0. Three temporary
  identities, two synthetic papers and all project records were removed. Evidence:
  `tools/author-paper-monitor/review-evidence/p2-verification.json`.

`deploy/run_exploration_live.py` creates temporary identities/projects, performs
HTTPS workflows, inserts a clearly synthetic arrival and only polls until the real
service scanner alerts. Its own scanner is disabled. Cleanup removes all test data;
real papers are unchanged. These tests establish source locations, permissions and
workflow behavior, not scientific relevance, transferability or truth.
