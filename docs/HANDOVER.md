# Paper Attribution System (PAS) — Technical Handover

| | |
|---|---|
| Date | 2026-12-16 |
| Repository | `SissiFeng/paper-attribution-hub` (private) |
| Baseline | Branch `cloud/pas-workspace-2026-10-07`, commit `9139da5` (2026-10-20) |
| Production | AWS `ca-central-1`, account `247893369214`, SSO profile `pas-sdl0-dev` |
| Audience | Engineers taking ownership of PAS who are familiar with Python, FastAPI, SQLAlchemy and React |

Thresholds, weights and formulas in this document were verified against the code at the baseline commit. Where an older design document disagrees with the code, the discrepancy is noted and the code is authoritative.

---

## Contents

1. Repository state at handover
2. Scope and design constraints
3. Repository layout and reference documents
4. System architecture
5. Algorithms
6. Author publication monitor
7. Multi-user access model
8. Deployment and operations
9. Open items and known risks
10. Onboarding plan
- Appendix A: Code location index
- Appendix B: Curated data files

---

## 1. Repository state at handover

| Item | State |
|---|---|
| Active development branch | `cloud/pas-workspace-2026-10-07`; 32 commits ahead of `main` |
| Latest code commit | `9139da5` — adjudication boundary and publication-status monitor (includes Alembic migration `0027`); pushed to the development branch, not yet merged to `main` |
| `main` | Fast-forwarded locally to `origin/main` (`e5871ae`, retirement of the Vercel/Render deployments). This commit has not been merged into the development branch. |
| Unmerged feature branches | Six branches with 1–3 unmerged commits each; see §9.3 |
| Local artefacts | Two renamed lock files `.git/stale-maintenance-lock*` remain from a fetch performed without delete permission; they are safe to remove |

Merging to `main` triggers an automatic production deployment (`.github/workflows/deploy.yml`). `cloud/**` branches run an isolated acceptance workflow and never deploy.

---

## 2. Scope and design constraints

PAS determines how a scientific paper relates to the Acceleration Consortium (AC) and to self-driving laboratory (SDL) research. For every paper it produces a label, a confidence value and evidence that resolves to specific database rows or full-text chunks. Around this core it provides proactive discovery of missed papers, a human review loop with gated model retraining, research-intelligence analytics, retrieval-augmented question answering, a cross-SDL knowledge base, a domain-adaptation research track, and a standalone author publication monitor with Slack delivery.

The codebase enforces four constraints. Changes that weaken them should be treated as design changes, not implementation details.

1. **Language models narrate; they do not originate facts.** Papers, graph edges, numbers and citations come from the database, SQL aggregation, NetworkX computation or stored chunks. Report generation and transfer design validate every `[src:...]` reference and fall back to deterministic templates when an LLM introduces an unknown source.
2. **Models cannot remove papers from human review.** The rule engine produces the first label. Any later automatic override that crosses the positive / uncertain / negative boundary keeps the paper in the review queue (§5.8).
3. **Evaluation data is isolated from training data.** `eval_labels.csv` (frozen holdout) is release-only; `validation_labels.csv` is used only by the promotion gate. Both ID sets are rejected at the training boundary.
4. **Results are auditable and reproducible.** Analytics responses carry a filter fingerprint, a paper-set SHA-256, coverage counts and an algorithm version. Model runs record dataset and artefact hashes. The monitor persists a per-message state machine. These fields are deliberate and should be maintained when the underlying logic changes.

Development conventions (`AGENTS.md`, `CLAUDE.md`):

- GitHub Codespaces is the default build and test environment (`docs/cloud-development.md`). Local checkouts are for reading and light edits.
- AWS is the only production target. Production credentials live in SSM Parameter Store and are never copied into images, repositories or developer machines.
- Changes should be minimal and traceable to a stated requirement, with explicit success criteria (normally a test).

---

## 3. Repository layout and reference documents

```
paper-attribution-system/
├── backend/                       FastAPI + SQLAlchemy (~82k lines of Python)
│   ├── app/
│   │   ├── main.py                API entry point
│   │   ├── config.py              PAS_* settings and default weights
│   │   ├── models/                ORM models (~30 tables)
│   │   ├── api/                   REST routers (~30 modules)
│   │   ├── services/              Algorithms (§5)
│   │   │   ├── multi_graph/       Typed multi-graph construction
│   │   │   ├── external/          OpenAlex, Semantic Scholar, Crossref, ROR clients and cache
│   │   │   ├── eval_harness/      Selective-classification metrics, section ablation, tier reports
│   │   │   └── weak_supervision/  Label model
│   │   ├── domain_adaptation/     Domain-adaptation subsystem, isolated from attribution
│   │   └── scripts/               ~75 CLIs (python -m app.scripts.<name>)
│   ├── docs/                      Backend design notes
│   └── tests/                     ~160 test modules (1,047 passing at the last full run)
├── frontend/                      React + Vite + TypeScript + ECharts (35 pages)
├── tools/author-paper-monitor/    Author publication monitor and Slack app
├── aws/                           Terraform, deployment scripts, institution service
├── data/                          Curated rosters, aliases, taxonomies, label sets
├── docs/                          Design and algorithm documents
├── llm-wiki/                      Generated knowledge vault (autosearch, transfers)
└── .github/workflows/             ci.yml, cloud-development.yml, deploy.yml
```

Reference documents, in recommended reading order:

| Document | Content |
|---|---|
| `docs/ac_related_classification_algorithm.md` | Attribution classifier |
| `docs/node_importance_algorithm.md` | Graph signals and node importance |
| `docs/rag_build_and_search_algorithms.md` | RAG construction and retrieval. §7 is outdated: NL-to-SQL no longer uses an LLM planner (§5.15.7) |
| `docs/staged_screening.md`, `docs/model_evolution.md`, `docs/filter_spec.md` | Screening, retraining and filter contracts |
| `backend/docs/development_progress.md` | Module completion status |
| `backend/docs/zotero_cutover.md` | Zotero Tier 1 Stage 1 cutover runbook |
| `backend/docs/domain_adapter_packages.md`, `backend/docs/evidence_following_mpu.md` | Domain-adaptation research |
| `tools/author-paper-monitor/README.md`, `SCHOLAR_RELIABILITY.md`, `SCHOLAR_MICROSOFT365.md` | Monitor operation |
| `docs/p0-access-control.md`, `p1-research-workspace.md`, `p2-research-exploration.md` | Access control and research workspace |

---

## 4. System architecture

### 4.1 Layers

```
Visualisation (React, ECharts)
  ↓
Analytics (SQL aggregation, NetworkX)        — sole source of reported numbers
  ↓
Graph (graph_service, multi_graph)
  ↓
Persistence (SQLite locally; RDS PostgreSQL 16 + pgvector in AWS)
  ↓
External enrichment (OpenAlex, Semantic Scholar, Crossref, ROR; SQLite-backed cache)
  ↓
Reporting (MetricTriple → template → optional LLM rewrite)

Parallel: RAG / LLM layer, which narrates structured results only
```

### 4.2 Paper lifecycle

```
Sources: Zotero Tier 1 · Scopus batch · AC Publications CSV · external discovery · author monitor · manual upload
  → Normalisation (Unicode folding, alias expansion, DOI deduplication, fuzzy joins)
  → Matching (authors, institutions, topics)
  → Full-text processing when available: parse → sections → chunks → evidence → references → propositions → entities
  → Graph signals
  → Classification: rules → [AET] → rerank → LLM judge → learned override → adjudication boundary
  → Staged screening route (seed / review / screened out / resolved)
  → Review queue → human confirmation or correction → feedback events → retraining every 20 reviews → gated promotion
  → Analytics, reports, retrieval, knowledge-base export
  → Publication-status monitoring (retractions, corrections, expressions of concern)
```

The scheduled pipeline (`services/scheduled_pipeline.py`, CLI `run_daily_pipeline`) executes `zotero_sync → discovery → fulltext_evidence → model_evolution → classify_new → staged_screening → publication_status (optional)` and records each step in `pipeline_runs`.

### 4.3 Data model

| Group | Tables |
|---|---|
| Papers and entities | `papers` (including `corpus_sources`, `provenance`, `ac_known_publication`, `ac_members_matched`, `funding_text`), `authors`, `institutions`, `paper_authors`, `topics` |
| Classification and review | `paper_classifications` (label, confidence, component scores, `graph_signals`, `reasons`, `screening_*`, `model_override`, `review_priority`, `human_confirmed`); `human_reviews` (independent SDL, AC-relevance and AI-for-science judgements, evidence level, review status) |
| Full text and retrieval | `paper_sections`, `paper_chunks` (`chunk_text`, `indexed_text`, embedding), `paper_evidence`, `paper_propositions`, `paper_references`, `ac_core_papers`, `rag_feedback` |
| Knowledge base | `sdl_labs`, `paper_lab_links`, `paper_entities`, TKU tables, `wiki_pages`, scientific-knowledge records |
| Discovery and operations | `discovery_candidates`, `external_cache`, `pipeline_runs`, `author_dedup_decisions`, `paper_publication_status` |
| Model evolution | `model_training_runs`, `model_training_state`, training-feedback events |
| Access | `pas_admin_grants`, `pas_access_audit`, reading and research workspace tables |

Schema migrations use Alembic. The latest revision is `0027`.

### 4.4 Label taxonomy

| Label | Definition | Adjudication tier |
|---|---|---|
| `CORE_RELEVANT` | Strong AC attribution and core SDL subject matter | Positive |
| `RELATED_RELEVANT` | Clear AC relationship; topical evidence may be weaker | Positive |
| `SDL_FIELD_RELEVANT` | SDL research without strong AC attribution | Positive |
| `UNCERTAIN` | Requires reranking, LLM adjudication or human review | Uncertain |
| `ADJACENT` | Weak or adjacent-field signal | Negative |
| `EXCLUDE` | No meaningful signal | Negative |

AC attribution (people, institutions, funding, citation of AC core papers) and SDL relevance (whether the work is autonomous, closed-loop or automated experimentation) are separate dimensions, and human reviews record them separately.

---

## 5. Algorithms

Each subsection follows the same structure where applicable: problem, method, rationale, implementation and caveats. File paths are relative to `backend/app/services/` unless stated otherwise.

| Area | Algorithms | Section |
|---|---|---|
| Entity resolution | Tiered author matching with contextual verification; gold-set injection; institution matching; author deduplication; external disambiguation; document identity | 5.1 |
| Topic | Boundary-aware keyword matching with negation, blacklists, paragraph density and core/adjacent combination | 5.2 |
| Full-text evidence | Section-scoped extraction with funding-context checks and per-type caps | 5.3 |
| Graph | Normalised co-authorship weights, AC-personalised PageRank, Evans–Chen excess centrality, diversity, bridge score, paper-level signals | 5.4 |
| Classification | Confidence blend and conservative rule tree; entity signal | 5.5 |
| Attribution evidence paths | AET path scoring and override rules | 5.6 |
| Post-rule stages | Cross-encoder rerank, LLM judge, learned classifier | 5.7 |
| Adjudication | Three-tier override boundary | 5.8 |
| Classifier variants | SDL Stage 1 rules; Scopus batch classifier | 5.9 |
| Screening and review | Staged screening routes; review priority | 5.10–5.11 |
| Model evolution | Batch-triggered full retraining with OOF and fixed-validation promotion gate | 5.12 |
| Discovery | Noisy-OR confidence and AND-tower auto-ingestion | 5.13 |
| Publication status | Monotonic severity tracking | 5.14 |
| Retrieval | Parsing, semantic adaptive chunking, contextual prefixes, BM25, RRF, graph boost, propositions, deterministic NL-to-SQL, modular RAG, controlled multi-hop search, evaluation | 5.15 |
| Importance | Six-dimension author profiles; institution hub score; multi-graph | 5.16 |
| Analytics | Filter fingerprinting, impact, topic drift, report validation | 5.17 |
| Cross-SDL knowledge | Entity extraction, TKUs, lab flows, evolutionary transfer search, knowledge export | 5.18 |
| Domain adaptation | Evidence alignment, multi-teacher consensus, perturbation tests, evidence-following MPU | 5.19 |
| Supporting components | Weak supervision, selective metrics, ablation, full-text candidate ranking | 5.20 |

### 5.1 Entity resolution

#### 5.1.1 Author matching (`author_matcher.py`)

**Problem.** Author strings ("A. Aspuru-Guzik", "Alán Aspuru Guzik", "Wang Jian") must be matched to the AC roster without missing members or attributing common names to them.

**Method.** Four tiers; the first hit wins.

| Tier | `match_type` | Raw score |
|---|---|---|
| 1 | `exact_author_match` — normalised canonical name equal | 1.00 |
| 2 | `alias_match` — normalised alias equal | 0.95 |
| 3 | `initials_match` — surname equal and first initial consistent | 0.85 |
| 4 | `fuzzy_match` — rapidfuzz `token_sort_ratio / 100 ≥ 0.85` (`PAS_FUZZY_AUTHOR_THRESHOLD`) | similarity |

Tiers 3 and 4 require corroboration within the same paper: (a) an ORCID match in the raw payload, (b) another verified AC co-author, or (c) the member's home institution among the paper's affiliations. Uncorroborated matches receive an `_unverified` suffix, `is_ac_member = False` and a score multiplied by 0.6. They remain visible to reviewers but do not contribute to `author_score = max(score over AC-member matches)`.

**Rationale.** Pure fuzzy matching produced systematic false positives for high-frequency names. Initial-form aliases were demoted to the initials tier for the same reason.

#### 5.1.2 AC Publications gold-set injection (`relevance_classifier._classify_paper`)

Ingestion of the AC Publications CSV populates `paper.ac_members_matched`. For each listed member not found by the matcher, the classifier injects a synthetic match (`match_type = "ac_publication_confirmed"`, `score = 0.95`, `person_id = "acpub:<normalised name>"`) and recomputes `author_score`. Together with Tier-0 of the rule tree (§5.5), this guarantees that AC-reported papers are not downgraded by name-format issues. The injection is disabled in Stage 1 mode (§5.9.1).

#### 5.1.3 Institution matching (`institution_matcher.py`, `institution_resolution_service.py`)

Affiliation strings are matched against `data/institution_aliases.csv` (fuzzy threshold 0.85). `institution_score = max(score over partner-institution matches)`. The institution signal is supporting evidence only and never sufficient for `CORE_RELEVANT`. PDF-derived affiliation candidates can additionally be resolved against ROR records. Before persistence, people are deduplicated by `person_id` and institutions by `institution_id`, keeping the highest score.

#### 5.1.4 Author deduplication (`dedup_service.py`)

1. **Blocking** by (normalised surname, first initial); by default only AC members are compared.
2. **Scoring.** An exact ORCID match scores 1.0. Otherwise
   `score = 0.5 · name_similarity + 0.3 · co-authorship_overlap + 0.2 · [same institution]`,
   where co-authorship counts only with at least two shared papers and overlap = shared / min(papers_a, papers_b).
3. **Decision.** `≥ 0.90` → auto-merge candidate; `[0.72, 0.90)` → human review; below 0.72 → distinct. Pairs previously marked "separate" are skipped.
4. **Merge.** Reassign `paper_authors`, merge aliases, remove the duplicate. Endpoints: `/admin/dedup-*`.

#### 5.1.5 External disambiguation and source precedence (`external/`)

Confidence ladder for discovered authors: ORCID 1.0 → OpenAlex author ID 0.95 → name + institution 0.85 → name + co-author overlap 0.75. When sources disagree on a field, `source_reliability.py` selects the value from the most trusted non-empty source: internal/CSV 100, manual upload 95, approved discovery 90, Crossref 80, GROBID 75, OpenAlex 70, Semantic Scholar 60, auto-discovered 50, PDF 40, LLM 20.

#### 5.1.6 Document identity and full-text candidate ranking (`document_identity.py`, `fetch_ranking.py`)

DOI equality is decisive when both sides have one. Otherwise
`score = 0.6 · title token Jaccard + 0.3 · author surname overlap + 0.1 · [year match]`.
Title similarity below 0.3 is a mismatch; at or above 0.9 it is a match unless author overlap is zero, which yields `UNCERTAIN` (the wrong-version trap); at or above 0.55 with author or year agreement it is a match. Open-access candidates are tried in order of parseability (JATS/XML and HTML before publisher PDF), then licence, version and provenance.

### 5.2 Topic classification (`topic_classifier.py`)

**Input:** title, abstract, keywords. **Output:** `combined_score`, per-topic matches, `topic_density`, negated-hit count.

1. Load the taxonomy from `topics` (seeded from `data/topic_taxonomy.yaml`; core and adjacent topics).
2. A blacklist hit (e.g. *self-driving car*) sets that topic's score to zero.
3. Phrases are matched on token boundaries to prevent substring hits (e.g. *polymer* in *polymerization*).
4. Hits preceded by negation cues (*not, without, unlike, non*) are recorded as negated; if negated hits make up ≥ 50 % of a topic's hits, the topic is discarded.
5. `keyword_score = min(Σ weights of retained hits / 2, 1)`.
6. Optional embedding fusion when `PAS_HYBRID_TOPIC=1`.
7. Non-core topic scores are halved.
8. `topic_density` counts paragraphs that contain at least two keywords of the same core topic.
9. Combination: with core topics, `top core score + 0.2 · Σ other core scores` (capped at 1); adjacent-only results use `first · 0.5 + Σ rest · 0.4 · 0.5` and remain strictly below 0.5.

**Caveat.** Density is sensitive to paragraph segmentation; a long single-paragraph abstract can inflate it, and `topic_density ≥ 2` with an AC author is sufficient for `CORE_RELEVANT`.

### 5.3 Full-text evidence (`evidence_extractor.py`)

| `evidence_type` | Section | Score per hit | Cap |
|---|---|---:|---:|
| `funding_acknowledgement` | acknowledgements | 0.6 | 1.0 |
| `partner_institution_acknowledgement` | acknowledgements | 0.3 | 0.6 |
| `sdl_methodology` | methods | 0.2 | 0.7 |
| `figure_caption_sdl` | figure captions | 0.2 | 0.5 |
| `disqualifying` | LLM judge / active learning | −0.4 | subtractive |

```
fulltext_evidence_score = clamp( Σ_type min(Σ hit scores, cap) / 1.5, 0, 1 )
```

Funding and partner hits require a nearby funding-context cue (*funded, supported, grant, acknowledge*). Negated SDL terms and autonomous-vehicle senses are excluded. Without full text, funding evidence falls back to `paper.ac_acknowledged` or regular-expression matches in `funding_text` (`attribution_evidence_scoring.has_ac_funding_in_text`: Acceleration Consortium, CFREF with acceleration, AC PDF / Core Development / Research Moonshot / Translation grants).

### 5.4 Graph signals (`graph_service.py`)

#### 5.4.1 Co-authorship graph and normalised weights

Nodes are authors; edges join co-authors; the raw weight is the number of shared papers. To avoid equating productivity with tie strength:

```
normalized_weight(u, v) = shared(u, v) / min(papers(u), papers(v))
```

#### 5.4.2 AC-personalised PageRank (`ppr_toward_ac`)

PageRank with the AC members as the personalisation set, `alpha = 0.85`, weighted by `normalized_weight`, then divided by the maximum to map into [0, 1]. It measures structural proximity to AC as a continuous quantity, including third- and fourth-order relationships.

#### 5.4.3 Evans–Chen excess centrality (`evans_chen_c_norm`)

Distances are `1 / normalized_weight`. Weighted harmonic centrality is compared with the centrality expected from node degree under the Evans–Chen relationship:

```
c_norm = observed harmonic centrality / degree-predicted centrality
```

`c_norm > 1` indicates more centrality than degree explains (a likely connector). For graphs above 5,000 nodes (`_EXACT_C_NORM_NODE_LIMIT`) the function returns 1.0, disabling the bonus to avoid all-pairs computation.

#### 5.4.4 Cross-SDL diversity

`diversity = min(1, log1p(n_contexts) / log1p(5))`, where contexts are SDL/topic tags and institutions within the filtered paper set. It is not a career-wide measure.

#### 5.4.5 Bridge score (legacy)

```
bridge_score = min(1, PPR_AC · max(c_norm, 0) · diversity)
```

The product is intentionally conservative: any zero component yields zero. A paper's bridge score is the maximum over its authors.

#### 5.4.6 Paper-level signals (`compute_graph_signals`)

| Signal | Definition |
|---|---|
| `network_score` | 1.0 with a direct AC author; otherwise `max_author PPR_AC · (1 + 0.25 · max(0, c_norm − 1))` |
| `citation_score` | `min(1, 0.5 · cited AC core papers)` |
| `second_degree_paths` | Author A has co-authored with AC member B; strength `min(1, normalized_weight + 0.1 · (shared − 1))` |
| `citation_signals` | Cited AC core papers (`data/ac_core_papers.csv`) |

Duplicate authors, shared papers and repeated references to the same AC core paper are counted once. These signals serve two roles: discriminative inputs to the rule tree and explanatory context for Graph-RAG and the evidence panel. Retrieval never feeds back into labels.

### 5.5 Classification core (`relevance_classifier.py`)

Entry point `_classify_paper()`; rules in `_apply_rules()`; weights in `config.py`.

#### 5.5.1 Confidence blend

```
Without full text:  base = 0.40·author + 0.20·institution + 0.30·topic
With full text:     base = 0.35·author + 0.15·institution + 0.25·topic + 0.20·fulltext
Graph signals:      base += 0.10·network + 0.10·citation
Entity signal:      base += 0.05·entity
Disqualifying:      base = max(0, base − 0.15·n_disqualifying)
confidence = round(base, 3)
```

The label is determined by the rule tree, not by the blend. Each rule applies a confidence floor via `max(confidence, floor)`.

#### 5.5.2 Rule tree (first match returns)

| # | Condition | Label | Floor |
|---|---|---|---|
| T0 | `ac_known_publication` and core topic and (topic ≥ 0.3 or fulltext ≥ 0.3 or density ≥ 1) | CORE | 0.85 |
| T0 | `ac_known_publication` otherwise | RELATED | 0.72 |
| 1 | author ≥ 0.9 and core topic and (topic ≥ 0.5 or fulltext ≥ 0.5) | CORE | 0.85 |
| 2 | funding evidence and core topic and topic ≥ 0.45 | CORE | 0.85 |
| 3 | author ≥ 0.9 and density ≥ 2 | CORE | 0.82 |
| 4 | author ≥ 0.9 | RELATED | 0.70 |
| 5 | funding evidence | RELATED | 0.70 (funding floor 0.5 + 0.2) |
| 6 | topic ≥ 0.7 and institution ≥ 0.5 and density ≥ 1 | RELATED | 0.68 |
| 7 | cites AC core and topic ≥ 0.4 | RELATED | 0.65 |
| 8 | topic ≥ 0.7 or fulltext ≥ 0.5 | ADJACENT | 0.55 |
| 9 | second-degree path and topic ≥ 0.15 | ADJACENT | 0.55 |
| 10 | entity ≥ 0.5 | ADJACENT | 0.50 |
| 11 | cites AC core | UNCERTAIN | max(0.2, 0.5 − 0.15·dq) |
| 12 | max(author, institution, topic, fulltext, network) ∈ [0.4, 0.7) | UNCERTAIN | max(0.2, 0.45 − 0.15·dq) |
| — | otherwise | EXCLUDE | — |

"Core topic" means any core-topic match with a positive score; `dq` is the disqualifying-evidence count. Since v0.7, `CORE_RELEVANT` requires conjunctive evidence (AC signal and topical evidence); borderline cases are pushed to `UNCERTAIN` for downstream resolution.

#### 5.5.3 Entity signal (`_entity_signal`)

Over distinct normalised names in `paper_entities`:
`entity_score = min(1, 0.25·n_methods + 0.20·n_instruments_or_software + 0.10·n_materials)`.
It contributes at most 0.05 to the blend and can reach `ADJACENT` on its own, never higher.

Each result stores component scores, matches, evidence snapshots, graph signals and natural-language `reasons`. Rule identifiers are not yet persisted (§9.2).

### 5.6 Attribution evidence paths (AET) (`attribution_evidence_scoring.py`)

Disabled by default (`PAS_ATTRIBUTION_EVIDENCE_TREE_ENABLED`, `PAS_ATTRIBUTION_EVIDENCE_CLASSIFIER_ENABLED`).

Evidence is normalised into paths (Paper → source → evidence type), each with polarity, centrality (core contribution, supporting method, unrelated) and weight. A content hash of the inputs yields a reproducible `generation_id`.

| Path | Weight |
|---|---:|
| Signal: AC author (author ≥ 0.9) | 0.25 |
| Signal: AC affiliation (institution ≥ 0.5) | 0.30 |
| Signal: core topic (topic ≥ 0.7) | 0.12 |
| Signal: collaboration link | 0.10 |
| Signal: citation link | 0.08 |
| Evidence: funding acknowledgement (or metadata funding when no row exists) | 0.35 |
| Evidence: SDL methodology (core / supporting) | 0.30 / 0.18 |
| Evidence: SDL figure caption, partner acknowledgement | 0.18 |
| Negative evidence | min(\|score\|, 0.25) |

Only the first row of each evidence type is weighted. `score = clamp(positive − negative, 0, 1)`.

Override rules (`_apply_attribution_evidence_decision`):

1. Negative ≥ 0.25: with strong AC evidence, keep the label and cap confidence at 0.75 (`AET_CONFLICTING_EVIDENCE`); otherwise demote CORE/RELATED to ADJACENT and ADJACENT/UNCERTAIN to EXCLUDE (`AET_STRONG_NEGATIVE`).
2. Not CORE, score ≥ 0.5, core topic, partner affiliation and collaboration → CORE (`AET_CORROBORATED_CORE`).
3. EXCLUDE/UNCERTAIN with partner affiliation and collaboration but no core topic or SDL method → ADJACENT (`AET_COLLABORATION_ONLY`).

`attribution_evidence_tree.py` assembles the paths into a read-only tree for the UI.

### 5.7 Post-rule stages

Order: rules → AET → rerank → LLM judge → learned classifier. Since `9139da5`, `classify_all` persists the results of all three post-rule stages; previously they were discarded on full re-runs.

**Cross-encoder rerank** (`_apply_rerank_to_borderline`). Applies to `UNCERTAIN`, `ADJACENT` and `RELATED_RELEVANT` below 0.7. The query is a fixed AC mission statement; the candidate is title and abstract. A sigmoid-normalised score below 0.3 demotes to `EXCLUDE` (except CORE); above 0.7 promotes `UNCERTAIN` to `RELATED_RELEVANT`. The default `NullReranker` makes this a no-op.

**LLM judge** (`llm_judge.py`). Enabled with `PAS_LLM_JUDGE=1`; applies only to papers still `UNCERTAIN`. It returns one of four labels and verbatim disqualifying phrases, which are persisted as negative evidence and reduce confidence on the next pass. The default `StubJudge` is deterministic and offline; `PAS_LLM_JUDGE_BACKEND=anthropic` enables the model.

**Learned classifier** (`learned_classifier.py`). `StandardScaler + LogisticRegression` with `CalibratedClassifierCV` (LightGBM optional), trained on 14 features already computed by the rule engine: component scores, topic density, negated hits, disqualifying count, AC author count, partner count, funding flag, year and provenance prior. It overrides the rule label only when

```
predicted label ≠ rule label
predicted confidence ≥ 0.75
predicted confidence − rule confidence ≥ 0.15
```

A missing model file means rules-only behaviour.

### 5.8 Adjudication boundary (`adjudication_boundary.py`)

Labels are grouped into tiers: positive (CORE, RELATED, SDL_FIELD), uncertain (UNCERTAIN and any unrecognised label) and negative (ADJACENT, EXCLUDE). Each automatic override calls `record_override`, which accumulates in `paper_classifications.model_override`:

- comparison is always against the original rule label; if a later stage restores it, the record is cleared;
- `boundary ∈ {same_tier, promotion, demotion}`; cross-tier changes set `requires_human = True`;
- cross-tier overrides are applied but force the `UNCERTAIN_REVIEW` route; same-tier overrides are accepted and receive a small spot-check priority.

### 5.9 Classifier variants

#### 5.9.1 SDL Stage 1 (`_apply_sdl_stage1_rules`, `PAS_SDL_STAGE1_ONLY=1`)

Stage 1 is the strict, AC-independent Zotero Tier 1 pilot. Author, institution, graph, funding and partner signals are zeroed; only SDL methodology, figure-caption and disqualifying evidence remain.

```
sdl = max(topic, fulltext, entity)
disqualifying and sdl < 0.8                                → EXCLUDE (≥ 0.6)
sdl ≥ 0.65 or fulltext ≥ 0.5 or (density ≥ 2, topic ≥ 0.45) → SDL_FIELD_RELEVANT (≥ 0.65)
sdl ≥ 0.3                                                   → ADJACENT (≥ 0.5)
sdl ≥ 0.15                                                  → UNCERTAIN (0.4)
otherwise                                                   → EXCLUDE
```

Review batches come from a frozen split manifest (`sdl_stage1_service.py`; roles train, validation, frozen_test, pool).

#### 5.9.2 Scopus batch classifier (`scopus_classifier.py`)

```
ac_score  = 0.35·acknowledgement + 0.30·funding + 0.20·has_AC_member + 0.10·AC_highly_relevant + 0.05·retrieval_tier
sdl_score = 0.45·architecture + 0.30·retrieval_tier + 0.25·SDL_keywords
architecture = (AI decision + automation + closed loop hits) / 3
```

Only `ac_known_publication = True` authorises CORE/RELATED (CORE when highly relevant, acknowledged, in an AC programme or `sdl ≥ 0.6`). Non-gold papers reach at most `SDL_FIELD_RELEVANT` (sdl ≥ 0.4), `ADJACENT` (sdl ≥ 0.2 or ac ≥ 0.1) or `UNCERTAIN` (retrieval tier without signal); those with sdl ≥ 0.5 or ac ≥ 0.2 are flagged as high-priority review candidates. Which classifier's output is canonical in the product has not been decided (§9.2).

### 5.10 Staged screening (`staged_screening.py`)

The full corpus is scored, but only defined subsets reach reviewers. Each classification persists `screening_stage`, `screening_route` and `screening_reason`. Routes are decided in this order:

| # | Condition | Stage / route |
|---|---|---|
| 1 | First-pass review recorded `NEEDS_FULLTEXT` | HUMAN_REVIEW / `FULLTEXT_REVIEW` |
| 2 | In `training_labels.csv`, or a human classifier label outside the reserved evaluation sets | SEED_REFERENCE / `SEED` |
| 3 | Human-confirmed, review completed, or human label on a reserved paper | HUMAN_RESOLVED / `RESOLVED` |
| 4 | Stage 1 only: per frozen manifest (pool → screened out; batch members → review) | — |
| 5 | Unrecognised label or confidence outside [0, 1] | HUMAN_REVIEW / `UNCERTAIN_REVIEW` |
| 6 | Positive label | HUMAN_REVIEW / `POSITIVE_REVIEW` |
| 7 | `UNCERTAIN`, or non-positive below 0.75 | HUMAN_REVIEW / `UNCERTAIN_REVIEW` |
| 8 | High-confidence non-positive with a cross-tier override | HUMAN_REVIEW / `UNCERTAIN_REVIEW` |
| 9 | Otherwise | BROAD_SCORED / `SCREENED_OUT` |

The 0.75 threshold is a queue-management policy, not an accuracy claim; changing it requires a versioned evaluation. Overlap between training seeds and reserved IDs raises an error.

### 5.11 Review priority (`review_queue.py`)

Computed only for the three review routes; additive and capped at 1.0.

| Trigger | Weight |
|---|---:|
| Publication status retracted / withdrawn / expression of concern | 0.50 |
| First-pass review requires full text | 0.45 |
| Label is `UNCERTAIN` | 0.45 |
| Disqualifying evidence on a CORE/RELATED label | 0.40 |
| Cross-tier model override | 0.40 |
| Auto-discovered CORE/RELATED below 0.75 confidence | 0.30 |
| Auto-discovered without any review | 0.25 |
| Same-tier model override | 0.20 |
| No human review yet | 0.05 |
| Classification age | 0.01 per day, max 0.10 |
| Human-confirmed | priority 0 |

The result is raised to a route floor (positive 0.25; uncertain and full-text 0.45) and `needs_review = priority ≥ 0.20`. Each item lists its triggers and up to six classifier reasons. Endpoints: `GET /reviews/queue`, `/reviews/queue/next`, `POST /reviews/{id}/confirm` (locks the label), `/skip` (7-day cooldown), `POST /reviews/{id}` (correction). `evidence_gap_service.py` provides a complementary view of confident labels with missing or contradictory evidence.

### 5.12 Review-driven model evolution (`active_learning.py`, `model_evolution.py`)

**Problem.** Reviewer decisions should improve the learned classifier without allowing a poor batch or an overfitted candidate to replace production.

**Trigger.** A review is eligible when it carries an explicit classifier label and its status is `COMPLETED` (or unset in legacy rows); `PENDING`, `PARTIAL` and `NEEDS_FULLTEXT` are excluded. Reserved evaluation IDs are rejected when the feedback event is created and again when the training set is materialised. Each eligible review creates an immutable feedback event; resubmitting the same label is idempotent and a later correction creates a new event. The twentieth distinct pending paper (`PAS_ACTIVE_RETRAIN_EVERY=20`) schedules a background run after the review response commits.

**Concurrency and recovery.** Workers claim the oldest 20 pending papers through a database compare-and-swap lease, carry a monotonically increasing fencing generation and an independent heartbeat, and cannot overwrite a successor. Interrupted runs are marked failed and their events become retryable. The scheduled pipeline drains every complete batch.

**Training.** Each run retrains from scratch on `training_labels.csv` plus all eligible human labels. Feature rows, dataset and artefact are SHA-256 hashed; feature order, hyperparameters, calibration, fold policy, override thresholds, library versions and build revision are snapshotted.

**Promotion gate.** All conditions must hold:

1. deterministic out-of-fold evaluation on the trigger batch, with the incumbent scored on the same cohort;
2. a training-disjoint fixed validation set with at least 20 examples covering at least two labels (otherwise the candidate is stored but promotion is blocked);
3. no regression in accuracy, macro-F1, or recall for any supported incumbent label;
4. a strict improvement in accuracy or macro-F1 on at least one protected scope.

Ties and regressions are stored as `REJECTED`. The frozen holdout is not consulted.

**Artefact authority.** Promotion commits the run and `model_training_state.production_run_id` in one transaction; the database artefact is authoritative and `PAS_LEARNED_MODEL_PATH` is a verified, rebuildable cache. A missing or corrupt artefact causes inference and retraining to fail closed. Reported states: `VERIFIED`, `UNHEALTHY`, `LEGACY_CACHE`, `RULES_ONLY`. A promoted version marks unlocked classifications stale for the next incremental run; human-confirmed classifications remain locked. Endpoints: `GET /model-evolution/status`, `/model-evolution/runs`. Automatic keyword harvesting (`PAS_ACTIVE_KEYWORD_HARVEST`) is off by default because it bypasses the promotion gate.

### 5.13 External discovery (`discovery_service.py`)

Three strategies generate candidates: `cite_of_core` (OpenAlex works citing AC core papers), `ac_coauthor` (OpenAlex works by AC author IDs) and `s2_recommend` (Semantic Scholar recommendations). Duplicate triggers with the same strategy and detail count once.

**Confidence (noisy-OR).**

| Trigger | p |
|---|---:|
| Author ORCID matches an AC member | 0.95 |
| `ac_coauthor` with ORCID match / without | 0.90 / 0.70 |
| `cite_of_core` ≥ N (default 2) / below N | 0.80 / 0.45 |
| `s2_recommend` | 0.25 |

`confidence = 1 − Π(1 − p_i)`. Weak triggers add a small increment but cannot substitute for a strong one, and the result stays within [0, 1].

**Auto-ingestion (AND-tower).** A candidate is ingested with `provenance = discovered_auto` when any of the following holds: ORCID match; `ac_coauthor` and `cite_of_core`; or `cite_of_core ≥ N` with `ac_coauthor` or ORCID. All other candidates enter `discovery_candidates` for approval. External calls go through `cached_get` (`external_cache`; one-week TTL for 2xx). Scheduled discovery is currently disabled in production (§8.2).

### 5.14 Publication-status monitor (`publication_status_service.py`)

DOI-bearing papers are checked against Crossref `updated-by` (publisher notices and redistributed Retraction Watch data), Crossref `update-to` (the DOI is itself a notice) and OpenAlex `is_retracted`. Severity order: `unknown < ok < is_notice < corrected < expression_of_concern < withdrawn < retracted`; the stored status is the most severe notice observed.

The monitor never changes labels, confirmations or routes. Failed lookups never downgrade a status; new serious statuses reopen prior acknowledgements. Retractions, withdrawals and expressions of concern add 0.50 review priority and appear at `GET /publication-status/alerts` until `POST /publication-status/{id}/acknowledge`. Corrections are recorded without alerting. Enable with `PAS_PIPELINE_STATUS_CHECK=1` or `"do_status_check": true` on `POST /pipeline/run`; the default batch is 200 (`PAS_PIPELINE_STATUS_LIMIT`), and failures do not abort the pipeline.

### 5.15 Retrieval-augmented generation

#### 5.15.1 Parsing (`pdf_parser.py`, `fulltext_service.py`)

MarkItDown converts PDF, DOCX, PPTX, XLSX, HTML, EPUB and similar formats to Markdown; PDFs fall back to GROBID (`PAS_GROBID_URL`) or PyMuPDF. In the Zotero path, PDFs are downloaded to Fargate ephemeral storage and converted with `pdf-inspector` (Docling/RapidOCR only when OCR is required); only `document.md` and a checksum manifest are stored in S3. Text is split into `ParsedSection` objects by headings and caption rules; GROBID authors and references are preferred, with `reference_parser` as fallback. `ingest_fulltext_file()` replaces existing sections, chunks, evidence and references, resolves references by DOI to corpus papers or AC core papers, and extracts evidence; embeddings are built separately by `build_chunk_embeddings()`.

#### 5.15.2 Semantic adaptive parent–child chunking (`chunking_service.py`)

| Section | Max tokens | Overlap | Split |
|---|---:|---:|---|
| abstract, acknowledgements, figure_caption, references | — | — | No |
| methods | 600 | 100 | Yes |
| introduction, results, discussion | 500 | 80 | Yes |
| supplementary | 800 | 100 | Yes |
| unknown (default) | 600 | 80 | Yes |

Short, evidence-dense sections are kept whole to preserve attribution context. For long sections: if the section has fewer than `2 · max` tokens, `max = max(220, 0.75 · max)`; `min = max(80, 0.45 · max)`. Paragraph and sentence segments are accumulated into parent windows; a window closes when adding the next segment would exceed `max`, or when the word-set Jaccard similarity between adjacent segments falls below 0.12 and the window already holds `min` tokens. Oversized parents are split into child chunks with a sliding window (step `max − overlap`). Only child chunks are stored, each carrying its parent metadata.

#### 5.15.3 Contextual prefixes (`PAS_CONTEXTUAL_CHUNKING`, default on)

Each chunk stores `chunk_text` (verbatim, for display and citation) and `indexed_text` (`Context: From "<title>" (<year>), <section type>: <section title>.` plus parent context, for BM25 and embeddings). This improves recall for statements that are uninformative in isolation without altering displayed evidence.

#### 5.15.4 Domain tokenisation (`domain_tokenizer.py`)

Protected phrases are emitted as single tokens (`self-driving lab → self_driving_lab`), surface variants map to canonical forms (`autonomous lab → self_driving_laboratory`), and negative phrases are handled. Vocabularies: `data/domain_vocabulary.yaml`, `data/retrieval_operationalization_terms.yaml`. Retrieval tokenisation is distinct from model tokenizer adaptation; `tokenizer_fragmentation.py` measures fragmentation without modifying any tokenizer (`CONTEXT.md`).

#### 5.15.5 Hybrid retrieval (`retrieval_service.HybridIndex`)

```
query → metadata pre-filter (paper_ids, section_types, year_range)
      → BM25 (k1 = 1.5, b = 0.75, idf = log((N − df + 0.5)/(df + 0.5) + 1))
      → cosine similarity (TF-IDF by default; SBERT via PAS_EMBEDDING_BACKEND)
      → reciprocal rank fusion
      → graph-importance boost
      → top_k
```

Reciprocal rank fusion (default whenever `alpha ≠ 1.0`):
`RRF(d) = 1/(60 + rank_bm25(d)) + 1/(60 + rank_cosine(d))`. It is insensitive to the scale mismatch between BM25 and cosine scores. `alpha = 1.0` selects the legacy linear blend (effectively BM25 only).

Graph boost, computed at index construction:

```
raw(p)            = network_score + 0.5 · citation_score + 0.3 · bridge_score
graph_importance  = raw(p) / max_p raw(p)
final_score       = text_score · (1 + 0.3 · graph_importance)
```

The multiplicative form prevents textually irrelevant chunks from being retrieved on graph centrality alone. `graph_score` in responses is the normalised importance; `/retrieval` displays BM25, cosine and graph components separately. `HybridIndex.from_session()` refits the embedder on the current corpus for every query to keep query and chunk vectors in the same space; this is a scaling limitation (§9.4). `POST /retrieve` retrieves `3 · top_k`, reranks and truncates.

#### 5.15.6 Proposition retrieval

`proposition_extractor.py` stores `(paper_id, predicate, object_value, claim_text, confidence)` with predicates such as `uses_method`, `funded_by`, `cites`, `belongs_to_topic`.

`score = |query tokens ∩ (predicate + object + claim tokens)| / |query tokens| · confidence`

`is_structured_query()` detects cue words (use, method, funded, grant, mechanism, based on, …) and attaches `proposition_hints` to `/retrieve/answer`. Propositions do not feed the rule tree.

#### 5.15.7 Deterministic NL-to-SQL (`nl_to_sql_service.py`)

`docs/rag_build_and_search_algorithms.md` §7 describes an optional LLM planner; this is obsolete. The planner is `deterministic-template.v2`, and `use_llm=True` raises an error. A deterministic grammar produces a constrained plan, compiled to an allow-listed, read-only, parameter-bound SQLAlchemy query. The response includes the SQL, bound parameters, rows, and filter, paper-set and statement hashes. Intents: `count_papers`, `list_papers`, `top_authors`, `top_institutions`, `top_propositions`, `review_queue`; filters include labels, year range and text. Unmappable questions fail closed.

The global chat calls `/retrieve/sql-chat` first and falls back to bounded iterative retrieval via `/retrieve/answer` only when the question is outside the grammar or returns no rows. `paper_count = 0` is a valid answer and does not trigger fallback; raw SQL and write requests never fall back.

#### 5.15.8 Modular RAG (`modular_rag_service.py`, `POST /retrieve/answer`)

```
Routing → Memory → Search → Agentic Search → Fusion → Predict → (adaptive retry → Search) → Demonstrate
```

| Module | Behaviour |
|---|---|
| Routing | Classifies the query type. In `adaptive` mode: comparison/gap → `recursive`; structured/citation → `adaptive`; otherwise `iterative` |
| Memory | Loads low-rating counts and failure types from the five most recent RAG feedback records |
| Search | Hybrid retrieval. `recursive` generates sub-queries (comparison: methods/platform and funding/institution variants; gap: limitations/future-work and methods/results variants) |
| Agentic Search | Controlled multi-hop expansion (below) |
| Fusion | Deduplication, reranking, per-paper diversification, graph context, proposition and SQL hints, exploration links |
| Predict | Evidence assessment; in `adaptive` mode, retries with a domain-term suffix while under `max_iterations` |
| Demonstrate | Builds grounded context and calls Kimi or Claude, or returns retrieval-only passages |

Evidence assessment (`rag_evaluator.evaluate_retrieval`):

```
coverage         = min(n_sources / 5, 1)
source_precision = share of sources with a positive score
evidence_score   = min(1, 0.65·coverage + 0.2·source_precision + 0.15·[propositions] + min(0.05·n_graph_context, 0.15))
should_retry     = evidence_score < 0.55 or missing evidence types
```

**Controlled multi-hop search.** This is not an open-ended agent. It runs when `agentic_search` is enabled and the mode is `recursive`/`adaptive` or the query type is exploratory. Seed papers are taken from the first eight candidates; follow-up queries are generated only from stored propositions, references and `graph_signals`, re-run through the hybrid index, and recorded as `agentic_links` in the sources. When disabled, the trace records the module as skipped to support A/B comparison. A LangGraph adapter exists (`build_langgraph_app`); the default runner is local.

**Answer generation** (`api/retrieval.py::_llm_answer`). `PAS_LLM_PROVIDER = kimi | anthropic | auto` (auto selects Kimi, then Claude, then retrieval-only). The system prompt restricts answers to supplied passages with `[N]` citations and requires an explicit statement when evidence is insufficient.

#### 5.15.9 Evaluation

1. Retrieval quality: proxy metrics (source count, unique papers, section diversity, proposition coverage, graph context, precision and recall proxies). True recall@k and nDCG require gold evidence chunks, which do not yet exist.
2. Answer grounding: citation coverage, source binding and a `requires_judge` flag for faithfulness.
3. Human feedback: rating and failure type; absent feedback yields `requires_human = true` rather than an imputed score.

Module-level metrics are reported for each stage. `autoresearch_service.py` defines fixed tasks, metrics and accept/reject gates for evaluating changes to classification or retrieval; it does not modify either.

### 5.16 Node importance (`node_importance_service.py`, `network_service.py`)

#### 5.16.1 Author importance profiles (`/network/coauthors`)

All dimensions lie in [0, 1] and are computed on the complete filtered network; name search, minimum-paper thresholds and top-N are post-computation projections.

| Dimension | Definition |
|---|---|
| `ac_proximity` | AC-personalised PageRank (§5.4.2) |
| `relationship_strength` | Strongest normalised tie; AC-incident edges at full weight, others at half |
| `excess_centrality` | `clamp(c_norm − 1, 0, 1)` |
| `cross_sdl_diversity` | §5.4.4 |
| `citation_affinity` | Share of the author's filtered papers with at least one reference resolved to an AC core paper (per-paper deduplicated); reported with `citation_reference_coverage`, since missing reference rows indicate absent evidence rather than absent citation |
| `recency` | `exp(−age / 4)`, age = current year − latest filtered publication year |

`importance_score = Σ_d w_d · value_d` with normalised weights; raw values, effective weights and contributions are returned so the score can be recomputed. Ordering: `importance_score DESC, filtered_paper_count DESC, author_id ASC`.

| Profile | Weights |
|---|---|
| `ac_attribution` | 0.55 proximity, 0.20 relationship, 0.15 citation affinity, 0.10 recency |
| `bridge_builders` (default) | 0.35 proximity, 0.30 excess centrality, 0.25 diversity, 0.10 relationship |
| `institution_hubs` | 0.30 relationship, 0.25 excess centrality, 0.20 diversity, 0.15 proximity, 0.10 citation affinity |
| `emerging_connectors` | 0.30 recency, 0.25 excess centrality, 0.20 diversity, 0.15 proximity, 0.10 relationship |
| `topic_diffusion` | 0.35 diversity, 0.20 relationship, 0.20 excess centrality, 0.15 proximity, 0.10 recency |

Custom weights are accepted via the API and the UI weight editor. The page reports both filtered paper counts (used for computation) and total PAS corpus counts (explanatory only).

#### 5.16.2 Institution hub score (`/analytics/hub-score`)

Per year, on the institution collaboration graph:
`hub = 0.4·degree_centrality + 0.4·betweenness + 0.1·min(partner_neighbours/10, 1) + 0.1·min(international_neighbours/10, 1)`.
Betweenness is currently unweighted.

#### 5.16.3 Multi-graph (`multi_graph/`)

A view builder rather than a ranking algorithm: select papers by `PaperFilter`; run node providers (paper, author, institution, country, topic, method, funder, AC core); emit edges only between present nodes; apply `min_edge_weight`, `min_papers`, iterative `min_degree` and deterministic per-type top-N; optionally extract an ego graph (`center_id`, `hop_limit`); group. Presets map author/institution/country selections to collaboration projections and entity-plus-paper selections to bipartite graphs. Collaboration counts are never presented as influence.

### 5.17 Analytics and reporting

#### 5.17.1 Unified filter and audit (`filter_spec.py`)

All list and analytics endpoints share `PaperFilter` (year range, labels, topics, fields, institutions, countries, corpus sources, the three human judgement dimensions, review status, partner-only, AC-author-only, full text, review presence, confidence range, search). Values within a field are ORed; fields are ANDed. Invalid enums and inverted ranges return 422. Human SDL/AC judgements take precedence over mapped legacy labels.

```
filter_fingerprint = SHA-256(canonical filter JSON, sorted keys, compact separators)
paper_set_sha256   = SHA-256({"encoding": <version>, "paper_ids": sorted unique IDs})
```

These are returned with coverage counts, source breakdown, algorithm identifier and metric definitions; `GET /analytics/scope` replays the scope independently. `/eval/metrics` ignores the filter so that results remain comparable.

#### 5.17.2 Impact report (`analytics_service.build_impact_report`, `research_impact.v4`)

- Year-over-year distinct CORE/RELATED papers, overall and by label.
- Citation impact from persisted citation edges by citing year; normalised impact divides each paper's external citation index by its field-year corpus baseline (not a proprietary FWCI). External counts come from timestamped snapshots (`citation_snapshot_service.py`).
- Emerging institutions and authors use first appearance under the same filter with the year bounds removed.
- Theme growth splits the window at its midpoint and compares papers containing each core topic (match score ≥ 0.3): `delta = (after − before)/before · 100`, with zero baselines ranked first as infinite growth.

#### 5.17.3 Topic drift (`drift_service.py`)

Yearly topic-share vectors (topics with match score ≥ 0.3) are compared for adjacent years by cosine similarity; values below 0.7 are drift events. Vocabulary suggestions rank distinctive bigrams by `later_frequency − 0.5 · earlier_frequency`.

#### 5.17.4 Report generation (`reporting_service.py`)

1. SQL aggregation produces `MetricTriple(key, label, value, source_link)`, the only source of numbers.
2. Templates render sentences in which every number carries `[src:<metric_key>]`.
3. An optional LLM rewrite is constrained to the supplied metrics and tags.
4. `_validate_prose` rejects any tag outside the allowed set and the system falls back to the template.

The frontend renders tags as links to the underlying analytics query. Evidence policy: `report_evidence_policy.py`.

#### 5.17.5 Other views

Timeline, institution network and geographic views count distinct papers; multi-membership timelines are not stacked. Geographic centre growth defaults to the University of Toronto and accepts any persisted institution or country as the centre, returning yearly centre papers, collaboration papers, active and cumulative partners, and evidence-subset hashes.

### 5.18 Cross-SDL knowledge

#### 5.18.1 Lab registry

`build_lab_registry` generates `data/sdl_labs.yaml` (77 AC PI groups) from `data/ac_members.csv`; `seed_sdl_labs` loads it. Paper–lab links come from the explicit `AC Members` column (confidence 1.0) or, failing that, roster matching.

#### 5.18.2 Typed entity extraction (`entity_extractor.py`)

Vocabulary terms from `data/sdl_entities.yaml` (method, material, instrument, software) are matched case-insensitively on word boundaries in titles, abstracts and chunks; short aliases are skipped. Entity confidence is the maximum over locations: chunk 0.9, abstract 0.7, title only 0.6. Method entities retain the containing sentence (≤ 250 characters) and are assigned a pipeline `stage` from `data/method_stages.yaml` (earlier stages take precedence; hits with a stage are preferred, then higher confidence). Re-running replaces a paper's entities.

`scientific_knowledge_service.py` is a separate, classification-neutral pipeline that compiles only evidence-linked method, material, instrument and software assertions; it excludes institutions and does not read classifications or reviews.

#### 5.18.3 Transfer analytics (`transfer_service.py`)

- Lab × lab citation-flow matrix: cell (i, j) counts references from lab i's papers to lab j's papers, with intra-lab flows reported separately and an optional citing-year window.
- Entity adoption lag: first appearance of each normalised entity across labs.

#### 5.18.4 Transferable Knowledge Units (`tku_extractor.py`, `transfer_designer.py`)

An LLM (Kimi, falling back to Anthropic) compresses each paper into strict JSON: problem signature (task type ∈ {optimisation, prediction, generation, characterisation, automation}, search space, objectives, evaluation cost), domain-agnostic method core, assumptions, polarised lessons and domain bindings. Out-of-vocabulary enum values are coerced to null; failed parses are retried once; commits are per paper. `transfer_designer.py` matches TKUs to target profiles in `data/sdl_targets.yaml` and drafts an experiment proposal. Template mode tags every transferred claim with `[src:<paper_id>]`; LLM mode is rejected and replaced by the template if it introduces any source outside the input set.

#### 5.18.5 Evolutionary transfer search (`evolutionary_transfer_service.py`)

Selecting a combination of source papers is treated as a small genetic search.

Source scoring against a target:

```
task_type match +3, search_space +2, objectives +2, evaluation_cost +1
keyword overlap +min(n, 3)
knowledge quality +min(3 · validation.score, 3)
cross-domain +1
```

The top 24 sources (database TKUs plus 483 AC-focused `knowledge_json` files) form the gene pool. Defaults: population 12, generations 6, genome size 3, mutation rate 0.35, seed 7 (deterministic). Each generation keeps the top third as elites (minimum two), crosses an elite with a top-half genome (two papers from each), mutates by adding a random pool paper with probability 0.35, normalises to the genome size and deduplicates.

Candidate fitness:

```
score = match_strength (mean source score)
      + novelty         = min(n_domains, 3) + min(n_workflows, 3)
      + transferability = min(n_components overlapping target keywords, 4) + min(n_positive_lessons, 3)
      + evidence        = min(n_papers, 3) + min(n_assumptions, 3)
      − risk_penalty    = 0.6 · min(n_negative_lessons, 4)
```

The best candidate's hypothesis, transfer plan, assumptions to test, risks and `[src:]` citations are written as a run card under `llm-wiki/autosearch/`. API `/transfer/evolve`; CLI `run_evolutionary_transfer_search --target sdl4`.

#### 5.18.6 Knowledge export

- `export_kb_md`: OKF-compatible Markdown with YAML front matter; entity pages include a SAG-lite event trail derived from existing rows (no persistent event tables yet).
- `export_llm_wiki`, `llm_wiki_lifecycle.py`: content-addressed incremental ingest with a manifest; queries use reviewed syntheses only to plan retrieval, and final claims still require paper or chunk evidence; lint covers the full vault. Chat answers can be saved as synthesis drafts (`POST /wiki/syntheses`) and promoted only if citation-grounded or verified.
- `wiki_compiler.py`: deterministic per-paper wiki with source and content hashes for freshness.
- `export_graph_ml_dataset`: heterogeneous graph JSONL (`nodes`, `edges`, `labels`, `manifest`). `graph_feature_baseline.py` evaluates a balanced logistic regression on structural features with leave-one-out validation, excluding all classifier-derived inputs; it saves no model and does not affect production.

### 5.19 Domain adaptation (`app/domain_adaptation/`)

This subsystem reads the same S3 Markdown but its projection excludes labels, propositions, reviews, authors and affiliations. Its aims are an auditable domain data package and a study of whether models follow supplied evidence.

#### 5.19.1 Domain adapter package

The OER electrocatalysis pilot fixes 20 papers in three tiers: primary research, workflow case studies, and reviews used as abstention and false-positive controls.

```
manifest.json
source/selection_manifest.json
corpus/continued_pretraining.jsonl     deduplicated, boilerplate-free text
knowledge/paper_records.jsonl, protocols.jsonl
                                        Protocol Units: materials, instruments, software, ordered steps,
                                        characterisation, results, caveats, relations, exact evidence spans
tasks/sft/, tasks/evaluation/          extractive tasks from primary reports only, with embedded evidence
                                        and a value-free JSON output shape
reports/                               exclusions, duplicates, teacher field audit, token usage
gold/                                  human annotation workspace
```

**Evidence alignment.** Teacher models (Kimi K2.5, Claude and others via Amazon Bedrock) must attach a quote to every field that aligns deterministically to a supplied chunk. Exact matches are preferred; whitespace, hyphenated line breaks, Unicode dashes, superscripts, temperature symbols and unit spacing are repaired while retaining the original substring and offsets. Unalignable fields fail closed with a stable reason (over-generalisation, quote not found, value elsewhere, schema-invalid) in `teacher_field_audit.jsonl`. Paraphrased step actions are rejected; when the citation aligns, the original quote becomes the canonical step.

Package `0.2.1-pre-review`: 992 proposed fields, 315 accepted, 677 rejected; 45 Protocol Units; 481 candidate claims pending review. Gold precision and recall are `null` by design until human annotation is complete.

#### 5.19.2 Multi-teacher source-grounded consensus (`consensus.py`)

Proposals are grouped by slot (paper × entity × field). Values are compared after presentation-only normalisation (NFKC, case folding, dash unification, whitespace collapse).

| Tier | Decision | Condition |
|---|---|---|
| A | `accepted_silver` | Single candidate value, supported by ≥ 2 independent model families, overlapping evidence spans, and all proposals passed perturbation tests |
| B | `disputed` | Conflicting values, insufficient independent families, non-overlapping spans, or failed/untested perturbation |
| C | `abstained` | No proposal with deterministically valid evidence |

Perturbation tests: `evidence_deletion` (expected: omit or abstain) and `numeric_replacement` (expected: extract the replacement), applied only to values that occur exactly once in the source.

#### 5.19.3 Evidence-following minimum publishable unit (`evidence_following_mpu.py`)

Hypothesis: evidence-following is a measurable model property, stable across domains and separable from closed-book knowledge. The design targets 100 primary papers and ≥ 100 counterfactual tasks in each of OER electrocatalysis and organic synthesis. Each task is run under five conditions: closed-book anonymous; closed-book identified; fact-injected probe; counterfactual; counterfactual with fact injection. The exposure probe is identified minus anonymous accuracy. Confirmatory outputs are the cross-domain rank correlation, knowledge dissociation (both clustered-bootstrap intervals within a preregistered equivalence bound; non-significance is not accepted) and the fact-injection trade-off (reported only when intervals are entirely positive and negative respectively). Resampling is by paper within domain.

Current cohort: seven OER papers, no organic-synthesis papers, 14 usable tasks. The readiness report fails closed and must not be presented as a cross-domain result.

#### 5.19.4 Post-training experiments

On Kimi-derived tasks with SmolLM2-360M (three seeds): static SFT field F1 0.205, equal-compute continued SFT 0.200, on-policy hard-example training 0.191, promoted in zero of three seeds. These figures measure agreement with teacher targets, not independent scientific accuracy. The documented escalation order is: fix cleaning, segmentation and retrieval; improve the teacher; SFT; on-policy distillation; token-level distillation only when teacher logits are available.

### 5.20 Supporting components

| Component | Method | Status |
|---|---|---|
| `weak_supervision/label_model.py` | Labelling functions vote positive/negative/abstain; correlated sources are deduplicated by `provenance_key`; iterative agreement-based estimation sets each function's accuracy (clamped to [0.55, 0.99]) and weight `log(acc / (1 − acc))` for up to 20 iterations; confidence = 2·\|P(positive) − 0.5\| | Implemented, not integrated; inter-function correlation beyond source deduplication is not modelled |
| `eval_harness/selective_metrics.py` | Wilson lower bound, risk–coverage curve, AURC, coverage at maximum risk | Library |
| `eval_harness/tier_report.py` | Results by content-availability tier to expose selection bias | Library |
| `eval_harness/section_ablation.py` | Information gain of each section over an abstract-only baseline, with an injected scorer | Library |
| `attribution_skill_service.py` | Deterministic, read-only attribution skill dispatch with replay records | Exposed via API |
| `research_exploration.py` | P2 related work (literal matching), method map (verbatim method phrases), multi-reviewer screening, project updates | Production |
| `jev_advisory_service.py` | Eight shadow-mode advisory functions; never alters outcomes; falls back without an API key | Integrated, no key configured |

---

## 6. Author publication monitor (`tools/author-paper-monitor/`)

Deployed independently of the PAS backend (ECS scheduled task, API Gateway and Lambda, SQS, DynamoDB, S3) and writes discovered papers into PAS.

### 6.1 Data flow (Google Scholar alerts via a Microsoft 365 shared mailbox)

1. Read-only Microsoft Graph delta queries on a fixed folder of the shared mailbox.
2. Each alert is registered by mailbox identity and ImmutableId; the raw MIME is stored encrypted in private S3 under its SHA-256. The cursor advances only after storage succeeds.
3. Each message is parsed independently; failures are recorded for retry without blocking others.
4. Parse results and the monitor-ingestion marker commit together; restarts replay incomplete messages.
5. PAS writes use permanent IDs; late DOIs update the existing paper; conflicts go to manual review.
6. Per-recipient Slack queues: `sending` is persisted before delivery and `posted` after acknowledgement; HTTP 429 honours `Retry-After`; timeouts and 5xx responses are held for reconciliation rather than resent.

Message states: `captured → ready → processed`, with `fetch_retry`, `quarantined` and `ignored`.

Deduplication uses strong identifiers first (all DOI aliases, arXiv ID, OpenAlex work ID). Title fallback requires a shared author and excludes generic headings; distinct DOIs or arXiv IDs are never merged on title alone.

The Slack app delivers private cards per subscriber (`/papers start | pause | status | authors | add | review | test`): up to 20 new cards per member per run and 200 overall, with a separate Monday recap. Relevance and incorrect-author feedback is stored for review and not used as a scientific label.

### 6.2 Status

- OpenAlex polling was disabled on 2026-10-14 (82 members tracked; the initial 90-day collection ingested 163 papers).
- The Scholar/Microsoft 365 pipeline is deployed (task revision 21) and passed a synthetic canary. University IT authorisation of the shared mailbox application, credentials and an end-to-end test with a real alert are outstanding. The 15-minute schedule remains disabled and the service reports `awaiting_mailbox`.
- An SNS alert topic is deployed without a subscribed recipient.
- Jev integration points exist without an API key.

Runbooks: `SCHOLAR_RELIABILITY.md`, `SCHOLAR_MICROSOFT365.md`, `MULTIUSER.md`, and the monitor `README.md`.

---

## 7. Multi-user access model (P0–P2)

- **Authentication.** Users bind a browser session by sending `/papers login …` to the AC Papers Slack app. The initial administrator is the workspace owner `U07K96PT5CL`; new users are members.
- **Authorisation (December 2026 policy).** Analysis pages and APIs, exports and legacy reports are public without sign-in or an admin role. Account administration and private chat-derived synthesis archives remain protected. Bibliographic metadata is public. Full text, Markdown, bookmarks, notes, Q&A and projects require sign-in. Institution comparison, attribution analysis, reports and analysis exports no longer require admin. Administrators cannot read other users' private notes or conversations. All checks are server-side.
- Shared pages use field-restricted `/catalog/*` endpoints and reuse the original components in read-only mode; the public attribution review interface is at `/attribution`. Legacy static reports are stored under S3 `protected-legacy/` and served through the public, prefix-restricted analysis-file API.
- P1 adds source location and highlighting, annotations, evidence comparison tables (2–6 papers), project folders and selective sharing. P2 adds related-work search, method maps, multi-reviewer screening and 15-minute project update alerts.
- Regression checks: `cd frontend && npm run check:navigation` (29 legacy pages) and `npm run check:paper-view`.

Production entry point: <https://d1ai8ldqsh81fz.cloudfront.net>.

---

## 8. Deployment and operations

### 8.1 Infrastructure (`aws/terraform/`)

ECS Fargate backend behind an HTTPS ALB; RDS PostgreSQL 16 with pgvector; S3 and CloudFront for the frontend; an artefact bucket with lifecycle policies; scheduled workers; SSM Parameter Store for secrets; GitHub Actions with OIDC.

### 8.2 Current configuration (`aws/terraform/variables/dev.tfvars`; the running environment is `dev`)

| Variable | Value | Effect |
|---|---|---|
| `sdl_stage1_only` | false | Standard AC attribution mode |
| `zotero_source_only` | false | Non-Zotero sources may ingest (required by the monitor) |
| `active_learning_enabled`, `learned_classifier_enabled` | false | Retraining and learned overrides disabled |
| `worker_schedules_enabled` | false | Classification and retraining schedules paused |
| `pipeline_discovery`, `pipeline_fulltext` | false | Scheduled discovery and full-text processing disabled |
| `model_auto_promote` | false | No automatic promotion |

The repository tfvars may differ from the running task definition; confirm with `aws ecs describe-task-definition` before changing production. `prod.tfvars` is an unused template (`sdl_stage1_only = true`, domains unset).

### 8.3 CI/CD

- `ci.yml`: backend tests, PostgreSQL migration round trip, frontend build.
- `cloud-development.yml`: acceptance on `cloud/**` branches; no deployment.
- `deploy.yml`: on push to `main`, build and push to ECR, update ECS, publish the frontend. `[skip ci]` suppresses it.
- Manual deployment: `./aws/scripts/deploy.sh dev`.

### 8.4 Local and Codespaces execution

```bash
cd backend && python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
python -m app.scripts.run_classification --reset                  # metadata only
python -m app.scripts.run_classification --reset --with-fulltext  # with full text
python -m app.scripts.run_eval
uvicorn app.main:app --reload --port 8000                         # OpenAPI at /docs
cd ../frontend && npm install && npm run dev                      # port 5173; override backend with VITE_API_BASE
# Codespaces: bash scripts/cloud/preview.sh (port 8877, /fixture, keep private); bash scripts/cloud/check.sh before pushing
```

The root `paper_attribution.db` is empty; production data resides in RDS. Local databases must not be restored into production.

### 8.5 Backups

- Workspace archive of 2026-10-07 (code, local papers and databases; no credentials or dependencies): `s3://paper-attribution-artifacts-dev-247893369214/workspace-backups/20261007T153551Z/workspace.tar.gz`. The SHA-256 and manifest are recorded in `docs/cloud-development.md`. Restore into a separate directory after verifying the checksum.
- RDS snapshot `paper-attribution-dev-pre-zotero-20260805` (10,715 legacy papers) is a full-rollback artefact only.

### 8.6 Principal environment variables

| Variable | Purpose |
|---|---|
| `PAS_DATABASE_URL` | Database connection |
| `PAS_SDL_STAGE1_ONLY`, `PAS_ZOTERO_SOURCE_ONLY` | Operating mode |
| `PAS_CONTEXTUAL_CHUNKING`, `PAS_EMBEDDING_BACKEND`, `PAS_RERANKER_BACKEND`, `PAS_GROBID_URL` | Retrieval |
| `PAS_LLM_PROVIDER`, `PAS_KIMI_API_KEY`, `PAS_ANTHROPIC_API_KEY` | Answer generation |
| `PAS_LLM_JUDGE`, `PAS_LLM_JUDGE_BACKEND` | LLM judge |
| `PAS_LEARNED_CLASSIFIER`, `PAS_LEARNED_BACKEND`, `PAS_LEARNED_MODEL_PATH`, `PAS_MODEL_REGISTRY_DIR` | Learned classifier |
| `PAS_ACTIVE_LEARNING`, `PAS_ACTIVE_RETRAIN_EVERY`, `PAS_MODEL_MIN_VALIDATION_EXAMPLES`, `PAS_MODEL_MIN_VALIDATION_LABELS` | Model evolution |
| `PAS_PIPELINE_DISCOVERY`, `PAS_PIPELINE_FULLTEXT`, `PAS_PIPELINE_STATUS_CHECK`, `PAS_PIPELINE_STATUS_LIMIT` | Scheduled pipeline |
| `PAS_ATTRIBUTION_EVIDENCE_TREE_ENABLED` | AET |
| `PAS_HYBRID_TOPIC` | Embedding-assisted topic scoring |
| `PAS_DISCOVERY_AUTO_CITE_THRESHOLD` | Discovery citation threshold N |
| `PAS_MONITOR_INGEST`, `PAS_MONITOR_MODE` | Monitor ingestion into PAS |
| `PAS_API_KEY` | `X-API-Key` for mutating endpoints |

---

## 9. Open items and known risks

### 9.1 Module status

| Module | Status |
|---|---|
| Rule classifier, evidence, graph signals | Production baseline |
| Staged screening, review queue | Production |
| Adjudication boundary, publication-status monitor | Implemented in `9139da5`; on the development branch, not deployed |
| Model evolution | Implemented; disabled in production |
| Auditable analytics and filters | Production |
| Retrieval (modular RAG, deterministic SQL) | Production; lacks gold evidence for recall evaluation |
| Cross-SDL KB, OKF export, SAG-lite, graph ML export and baseline | Implemented; SAG-lite is a derived view |
| Evolutionary transfer search | Research |
| Domain adaptation, consensus, MPU | Research; awaiting human gold annotation and a second domain |
| Author monitor (Scholar / Microsoft 365) | Deployed; awaiting IT authorisation and real-alert acceptance |
| Multi-user access (P0–P2) | Production |

### 9.2 Open items, in priority order

1. Decide when to merge `9139da5` to `main`. A merge deploys automatically and requires migration `0027` on RDS. Merge `e5871ae` from `main` into the development branch to stop the branches diverging further.
2. Complete Microsoft 365 shared-mailbox authorisation with university IT, run an end-to-end test with a real alert, then enable the 15-minute schedule. Subscribe a recipient to the SNS alert topic.
3. Populate `validation_labels.csv` (currently header only). Without at least 20 examples across two labels the promotion gate blocks every candidate. `training_labels.csv` is also empty. `eval_labels.csv` has 11 rows scoped to `AC_REPORTING` and is not a strict SDL accuracy set; `eval_labels_silver.csv` (424 rows) is silver-standard.
4. Build a gold evidence set for retrieval to measure recall@k, nDCG and MRR.
5. Decide which classifier (Scopus batch or general) is canonical in the product.
6. Persist a `rule_id` for each classification decision and centralise rule thresholds in configuration.
7. Complete domain-adaptation gold batch 001 (20 protocols, 275 claims) and add the organic-synthesis cohort.
8. Evaluate Jev shadow-mode functions once an API key is available.

### 9.3 Unmerged branches

| Branch | Unmerged commits | Note |
|---|---|---|
| `feature/aws-full-stack` | `4e51624` isolated AWS Terraform deployment | Likely superseded by `aws/`; compare before discarding |
| `feature/cross-sdl-ontology-kernel` | `a6674d5` cross-SDL ontology compatibility gate | |
| `feature/catalyst-entity-pilot` | `a6674d5`, `edf09aa` evidence-linked catalyst entity hierarchy | Builds on the ontology kernel |
| `feature/robust-etl-model-evolution` | `ecae7ad` durable review-driven model workers | May overlap the current model-evolution implementation |
| `fix/demo-deploy-stability` | `7b34acb` demo API startup and retrieval stability | |
| `release/institution-charts-20260823` | `b809e35` institution trend and network charts | |

Stale worktrees for these branches (under `/private/tmp/` and `~/orca/workspaces/`) can be removed with `git worktree prune`.

### 9.4 Technical risks

- `HybridIndex.from_session()` refits the embedder per query; corpus growth will require persistent vectors in pgvector while retaining BM25 and RRF.
- Excess centrality is disabled above 5,000 nodes, degrading bridge scores on large graphs.
- Institution betweenness is unweighted; citation affinity depends on reference-parsing coverage and considers only AC core papers.
- Topic density depends on paragraph segmentation and can trigger rule 3 on long abstracts.
- Cross-region Bedrock inference (source data in `ca-central-1`, inference in `us-east-1`) must comply with the project's data-residency policy.
- In environments without delete permission, git leaves lock files under `.git`.

---

## 10. Onboarding plan

**Day 1.** Read §1, §2, §4, §5.5 and §5.10–5.12. Run `scripts/cloud/check.sh` in the Codespace and start the backend locally to review `/docs`.

**Week 1.**

1. Read this handover and the three algorithm documents.
2. Run `run_classification --with-fulltext` on `data/sample_papers.csv`, review reasons, evidence and graph explanations at `/attribution`, and trace one or two papers through the rule tree by hand.
3. Read the tests that specify core behaviour: `test_relevance_rules.py`, `test_relevance_necessary_conditions.py`, `test_review_queue*.py`, `test_model_evolution.py`, `test_adjudication_boundary.py`, `test_publication_status.py`, `test_sdl_stage1_classifier.py`.
4. Using SSO with read-only intent, review the ECS task definitions, the RDS Alembic revision and the monitor stack state.

**Change checklist.**

- Does the change allow an LLM to originate facts or a model to bypass human review?
- Does it touch the boundary between training, validation and holdout data?
- If analytics logic changes, are audit fields and algorithm versions updated?
- Is a migration required, and has it been round-tripped on PostgreSQL?
- Has it passed acceptance on a `cloud/**` branch before merging to `main`?

---

## Appendix A: Code location index

| Area | Files |
|---|---|
| Classification core, rerank, judge, learned override | `services/relevance_classifier.py` |
| Author, institution, topic matching | `author_matcher.py`, `institution_matcher.py`, `topic_classifier.py` |
| Evidence, propositions, entities | `evidence_extractor.py`, `proposition_extractor.py`, `entity_extractor.py` |
| Graph signals, importance | `graph_service.py`, `node_importance_service.py`, `network_service.py` |
| AET | `attribution_evidence_scoring.py`, `attribution_evidence_tree.py` |
| Adjudication, screening, review queue | `adjudication_boundary.py`, `staged_screening.py`, `review_queue.py` |
| Model evolution | `active_learning.py`, `model_evolution.py`, `learned_classifier.py` |
| Discovery, external sources | `discovery_service.py`, `external/*` |
| Publication status | `publication_status_service.py` |
| Retrieval | `pdf_parser.py`, `fulltext_service.py`, `chunking_service.py`, `domain_tokenizer.py`, `embedding_service.py`, `retrieval_service.py`, `modular_rag_service.py`, `rag_evaluator.py`, `nl_to_sql_service.py`, `api/retrieval.py` |
| Analytics, reporting | `analytics_service.py`, `drift_service.py`, `reporting_service.py`, `filter_spec.py`, `geographic_service.py` |
| Cross-SDL | `transfer_service.py`, `tku_extractor.py`, `transfer_designer.py`, `evolutionary_transfer_service.py` |
| Domain adaptation | `app/domain_adaptation/` (`builder`, `teacher`, `consensus`, `perturbation`, `evidence_following_mpu`, `gold`, `rag`, `nmi_study`) |
| Scheduled pipeline | `scheduled_pipeline.py`, `scripts/run_daily_pipeline.py` |

## Appendix B: Curated data files

| File | Content |
|---|---|
| `data/ac_members.csv` | 82 AC members with aliases, institutions and ORCIDs |
| `data/ac_core_papers.csv` | Five AC core seed papers |
| `data/institution_aliases.csv` | Canonical institutions, aliases, countries, partner flags |
| `data/topic_taxonomy.yaml` | Core and adjacent topics, keywords, blacklists |
| `data/domain_vocabulary.yaml`, `data/retrieval_operationalization_terms.yaml` | Retrieval vocabulary |
| `data/sdl_entities.yaml`, `data/method_stages.yaml` | Entity vocabulary and method stages |
| `data/sdl_labs.yaml`, `data/sdl_targets.yaml` | Lab registry and transfer targets |
| `data/eval_labels.csv`, `eval_labels_silver.csv`, `training_labels.csv`, `validation_labels.csv` | Label sets (11 rows, 424 rows, empty, empty) |
| `data/domain_adapters/` | Teacher benchmark matrix and MPU cohort |
