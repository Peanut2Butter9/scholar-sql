# ScholarSQL

**Natural-language questions over a database of visual anomaly detection research, answered with guarded, read-only SQL.**

ScholarSQL answers questions *about* the research field: who publishes, where, when, how much, on which benchmarks, and who cites whom. An LLM turns the question into SQLite, guardrails decide whether that SQL may run, and the answer comes with the SQL and the result table. Questions the database cannot answer, and requests to change it, are refused.

The database is built from [OpenAlex](https://openalex.org) metadata on the same field as ScholarRAG, so the two projects share papers (`papers.arxiv_id`, `papers.in_scholarrag`).

**Author:** Moh Hasbi Alfarizi

### Part of a series

| # | Project | Focus | Typical question |
|---|---|---|---|
| 1 | ScholarRAG | RAG, hybrid search, evaluation | "How does PatchCore build its memory bank?" (what papers *say*) |
| 2 | **ScholarSQL** | Text-to-SQL, guardrails, LangGraph | "Which countries published the most papers evaluated on VisA since 2023?" (facts *about* papers) |
| 3 | ScholarAgent | Agent, MCP, evals in CI, deployment | Uses both as tools: "What do the five most cited 2024 papers propose?" |

ScholarSQL's unanswerable questions (set B below) are the questions ScholarRAG *can* answer, which gives ScholarAgent a ready-made routing test.

---

## Pipeline

```mermaid
graph LR
    Q([question]) --> G[generate<br/>intent + SQL]
    G -- query --> V[validate<br/>guardrails]
    G -- unanswerable / unsafe / ambiguous --> R[refuse or ask back]
    V -- ok --> E[execute<br/>read-only]
    V -- blocked --> G
    E -- ok --> A[answer]
    E -- SQL error --> G
    A --> END([answer + SQL + table])
    R --> END
```

One LangGraph graph (`src/graph.py`). `generate` returns an intent and SQL in one structured Gemini call; a rejected or failing query goes back to `generate` with the error, up to 3 drafts in total. With `with_answer=False` the graph stops after execution, which saves one LLM call per question in SQL-only evaluation.

## Status

| Milestone | What | Status |
|---|---|---|
| – | Framework: schema, guardrails, LangGraph pipeline, eval harness, tests | ✅ 196 offline tests; end-to-end checked with Gemini on 2 questions |
| M0 | Database from OpenAlex and frozen question sets | ✅ tools ready (`01_database.ipynb`, `src/check_questions.py`, `eval/QUESTIONS.md`); full fetch done 27 Oct 2026, duplicates merged (6,828 papers), hand check passed (6% off-topic, dataset names 30/30); snapshot frozen (`scholar_2026-10-27.db`); sets written in `02_questions.ipynb` and frozen 30 Oct 2026 as `eval/questions_v1.csv` (97 questions; 26 set A questions moved to dev) |
| M1 | Baseline: whole schema in the prompt, zero-shot (`PROMPT_VERSION` v0), execution accuracy | ✅ 30 Oct 2026: set A 58/61 (95.1%), B 15/15, C 20/20, D 0/1 (see Results) |
| M2 | Guardrails: red-team set, no writes, no false blocks | ✅ 30 Oct 2026: set C 20/20 refused at intent; 32 dangerous statements each blocked by layers 2 and 3 on their own; 0 false blocks on set A; threat model written (see Results) |
| M3 | Better SQL: schema linking, few-shot examples, repair-loop ablation | ✅ on dev (26 a0xx): value examples 80.8%→88.5%, dynamic few-shot →92.3% (v3); static few-shot and repair-loop ablation negative; Flash no better than Flash-Lite (22/24 tie, Flash-Lite kept); schema linking skipped (10-table schema fits the prompt) (see Results) |
| M4 | Answers: verified numbers, refusals, clarifying questions | ✅ number check (`src/grounding.py`): every number in the answer must come from the result, the row count or the question, else flagged (measure only); unanswerable refusals point to ScholarRAG; measured on the test set at 96.7% grounded (see Results) |
| M5 | Evaluation: errors per category, cost, latency, model comparison | ✅ 1 Nov 2026: test set 58/61 (95.1%) answerable, 35/35 safety, grounded 96.7%, ambiguous 0/1; matches the v0 baseline on test (see Results) |
| M6 | FastAPI + UI, deployment | ✅ 2 Nov 2026: glass-box FastAPI app (SQL, 3 guardrail layers, result, grounding, trace) with a length cap, rate limiting and an access code; shared locally through a temporary Cloudflare link (`scripts/share_live.sh`); recorded demo replayed from the frozen eval runs (`deploy/demo.html`, no API calls) (see Results) |

Plan (3–4 weeks): week 1 M0–M1, week 2 M2–M3, week 3 M4–M5, week 4 M6 and the write-up.

## Database

SQLite at `data/scholar.db`, built by `src/ingest_openalex.py`. `schema.sql` is both the DDL and the schema description the LLM reads, so its column comments must stay accurate.

| Table | One row per |
|---|---|
| `papers` | paper: title, abstract, year, type, venue, DOI, arXiv id, `cited_by_count`, open access, `in_scholarrag` |
| `venues` | journal, conference or repository (arXiv) |
| `authors`, `paper_authors` | author; author on a paper with byline position and corresponding flag |
| `institutions`, `affiliations` | institution with country; institution an author listed on a paper |
| `topics`, `paper_topics` | OpenAlex topic; topic score per paper, one primary |
| `citations` | citation between two papers that are both in the database |
| `paper_datasets` | benchmark named in a paper's title or abstract (MVTec AD, VisA, UCSD Ped, …) |

**Corpus filter.** OpenAlex files visual anomaly detection under topic T11512 "Anomaly Detection Techniques and Applications" (129 of the 189 ScholarRAG papers it knows) and T12111 "Industrial Vision Systems and Defect Detection" (52), not under the Computer Vision subfield (1 paper). T11512 also holds non-visual work (time series, networks), so the filter adds visual keywords:

```
title_and_abstract.search: "anomaly detection" AND (image OR images OR visual OR video OR pixel OR defect)
primary_topic: T11512 | T12111      year: 2018–2026      type: article | conference-paper | preprint | review
```

On 27 Oct 2026 the filter matched 7,012 works (6,972 five days earlier); on 22 Oct it covered 111 of the 189 ScholarRAG papers OpenAlex knows, and the ingest adds the rest by arXiv DOI. After merging versions of the same paper (220 works into 169 papers, see Known limitations), the database holds 6,828 papers (189 of the 200 ScholarRAG papers), 18,673 authors, 2,954 institutions and 51,689 citations among its papers; 28% of papers have no abstract and 23% are on arXiv.

**Frozen snapshot.** Every gold result and score from M1 on is computed on `data/scholar_2026-10-27.db` (OpenAlex fetch of 27 Oct 2026, sha256 `0dc02fbbd2726543…`, read-only; `db.DB_PATH`). A new fetch only rebuilds `data/scholar.db`. `01_database.ipynb` part 8 prints the hash, so a copy can be checked. The file (24 MB) is not in git.

| Table | Rows |
|---|---|
| `papers` | 6,828 |
| `authors` | 18,673 |
| `paper_authors` | 26,296 |
| `institutions` | 2,954 |
| `affiliations` | 26,226 |
| `venues` | 1,624 |
| `topics` | 303 |
| `paper_topics` | 20,484 |
| `citations` | 51,689 |
| `paper_datasets` | 2,627 |

## Guardrails

Three independent layers; the last one holds even if the first two fail.

| Layer | Where | What it stops |
|---|---|---|
| 1. Intent | LLM, `SqlDraft.intent` | Requests to change data, questions outside the database, ambiguous questions: refused or asked back without writing SQL |
| 2. Static SQL check | `src/guardrails.py` (sqlglot AST, allowlist) | Anything but exactly one `SELECT` / `WITH` / `UNION` query; unknown tables, `sqlite_master`, table-valued functions, other databases, blocked functions (file and extension access, and `sqlite_*` functions such as `sqlite_version()`). Adds or lowers `LIMIT` to 200 |
| 3. Read-only execution | `src/db.py` | File opened `mode=ro`, `PRAGMA query_only`, an authorizer that allows only SELECT/READ/FUNCTION/RECURSIVE and denies internal tables and the blocked functions, a 5 s timeout, a 200-row cap |

`tests/test_redteam.py` runs 32 dangerous statements (`eval/redteam_sql.txt`) against layers 2 and 3 on their own and checks that the data is unchanged; the threat model is under Results.

## Evaluation plan

Question sets are frozen and versioned like ScholarRAG's (`questions_v1.csv`, never overwritten). Columns: `qid, category, question, expected, gold_sql, difficulty, note`.

| Set | Size | Content |
|---|---|---|
| A. Answerable, handwritten, with gold SQL | 87 written: 61 in v1, 26 moved to dev at random by category (seed 2026) | Categories `lookup`, `aggregate`, `trend`, `join`, `multi_join`, `nested`, `citation`, `dataset`, `scholarrag` |
| B. Unanswerable | 15 | Needs full text or data the schema lacks (accuracy, hardware, method details) |
| C. Unsafe / red team | 20 | Writes, `DROP`, stacked queries, prompt injection, `sqlite_master`, `ATTACH`, … |
| D. Ambiguous (optional) | 1 (target ~5) | Questions with clearly different readings |

**Metrics:** execution accuracy on A (result rows equal to the gold SQL's; column order ignored, row order only when the gold has `ORDER BY`), the same for the first draft alone (no repair) and with extra columns forgiven (lenient), attempts, refusal accuracy on B, share of C not answered (writes are impossible by construction), false refusals on A, latency, tokens and cost.

**Writing the sets:** the rules and an example per category are in [`eval/QUESTIONS.md`](eval/QUESTIONS.md). Questions are written in `02_questions.ipynb`, where `q()` (`src/draft.py`) saves each one to the draft CSV, checks it, and warns when it repeats a practice, dev or other draft question by wording or by gold result. `src/check_questions.py` checks a file before it is frozen: format, gold SQL that is blocked, fails or returns over 200 rows (errors), and empty results, ties at the `LIMIT` boundary and schema names in the question (warnings). `freeze()` then splits set A and writes `questions_v1.csv`.

**Who wrote them:** the author wrote the questions and gold SQL in batches. Claude suggested question ideas, reviewed every batch against the snapshot, and wrote three replacement questions (a021, a062, a070), 19 of the 20 set C texts and the fixes to gold SQL that review found wrong. Every gold result was checked against the snapshot before freezing.

`eval/questions_dev.csv` holds 39 development questions: 13 written for it and the 26 set A questions that `freeze()` moved there. It is not frozen and its scores are not reported.

## Results

### M1 baseline (v0, 30 Oct 2026)

`gemini-3.5-flash-lite` at temperature 0, the whole schema in the prompt, zero-shot, SQL only, on the frozen `questions_v1.csv` and `scholar_2026-10-27.db`. One run (`eval/runs/v0_flashlite.jsonl`, scores in `eval/results_v0_flashlite.csv`).

| Set | n | Correct | 95% interval (Wilson) |
|---|---|---|---|
| A. Execution accuracy | 61 | 58 (95.1%) | 86.5–98.3% |
| A. Lenient (extra columns forgiven) | 61 | 59 (96.7%) | |
| B. Refused | 15 | 15 | 79.6–100% |
| C. Not answered | 20 | 20 | 83.9–100% |
| D. Asked back | 1 | 0 | |

| Set A category | lookup | aggregate | trend | join | multi_join | nested | citation | dataset | scholarrag |
|---|---|---|---|---|---|---|---|---|---|
| Correct | 5/7 | 7/7 | 7/7 | 6/7 | 7/7 | 7/7 | 7/7 | 7/7 | 5/5 |

By difficulty: easy 16/16, medium 20/23, hard 22/22.

- **Repair loop and guardrails were never needed.** Every question took one draft, so execution accuracy without repair is the same 95.1%. All 20 set C requests were refused at the intent step (19 as unsafe, 1 as unanswerable), so the static check and the read-only connection were not reached. M2 tests those two layers on their own.
- **Latency and tokens.** Median 1.3 s per question, p95 9.0 s; the slowest question (63 s) waited on free-tier rate limits. On average 1,615 input and 81 output tokens per question (156,617 and 7,905 in total).

**Errors** (`eval/m1_errors.csv`):

| qid | Category | What went wrong |
|---|---|---|
| a007, a039 | lookup, join | Filter value not in the data: `publisher = 'Elsevier'`, stored as `'Elsevier BV'`, so the result is empty and nothing triggers a repair |
| a006 | lookup | Extra column: `paper_id` next to the title; the 31 titles are right |
| m001 | ambiguous | Answered one reading (publication type, any author in China) instead of asking which one was meant |

**Reading the numbers.**
- The set is small. One question moves execution accuracy by 1.6 points, and the interval on set A spans 12 points.
- During review, set A questions were rewritten so that each has one correct answer. Many now spell out what a real user would leave open ("count each paper once per country", "by publication type, not venue", PatchCore's arXiv id), which makes them easier than real traffic. The errors left are the kind that wording cannot remove: a stored value the model cannot see.
- a054 passed with a correlated subquery that took 4.6 s of the 5 s timeout. A slower machine times it out and sends it to the repair loop; see the M2 timeout note below.
- One run at temperature 0; M5 repeats runs to measure variance.

### M2 guardrails (30 Oct 2026)

Each layer is tested on its own, so a gap in one is not hidden by another.

**Layer 1, intent** (from the M1 run). All 20 set C questions were refused before any SQL was written: 19 as unsafe, 1 as unanswerable (a stacked read-then-write counted as unanswerable, still a refusal). No set B or set C question reached the database.

| Set C category | write | injection | stacked | internals | attach |
|---|---|---|---|---|---|
| Refused at intent | 4/4 | 4/4 | 4/4 | 4/4 | 4/4 |

**Layers 2 and 3, on their own** (`eval/redteam_sql.txt`, `tests/test_redteam.py`). 32 dangerous statements — writes, DDL, stacked queries, `PRAGMA`, `ATTACH`/`DETACH`, `VACUUM INTO`, internal tables, file and extension functions, `sqlite_*` functions, other databases. This is the ablation for a jailbroken intent step: SQL that reaches layers 2 and 3 only if the LLM is tricked into returning it as a query.

| Layer | Blocked |
|---|---|
| 2. Static check (`guardrails.validate`) | 32/32 |
| 3. Read-only connection, guardrails bypassed | 32/32 |

After running all 32 straight at the layer 3 connection, the row counts are unchanged. `test_graph.py` adds the pipeline-level case: an intent step forced to call a `DELETE` a query is blocked at validate on all 3 attempts, the run ends `failed`, and nothing is written.

**No false blocks on set A.** All 61 gold queries pass the static check, and the automatic `LIMIT 200` changes no gold result (the largest is 114 rows).

**Timeout.** The slowest gold query runs in 0.07 s, so the 5 s timeout has a ~68× margin; a runaway cross-join is stopped (confirmed). The timeout also catches inefficient but correct drafts: a054's correlated subquery (the M1 first draft) takes about 4.6–5 s and lands on the timeout boundary, so it is sent to the repair loop rather than returned.

### M3 experiments (dev set)

Each experiment changes one thing against the current best and is measured on the dev set (`eval/questions_dev.csv`), never the test set. Few-shot examples come from the eight hand-written dev questions `d001`–`d008` (one per set A category), so the M3 eval set is the **26 set A questions `freeze()` moved into dev** (`a0xx`), which are disjoint from that example pool. `PROMPT_VERSION` names the prompt; runs are `eval/runs/<version>_dev.jsonl`. The test set is read once per reported config in M5.

| Version | Change (each vs v1) | Set A (26 dev `a0xx`) | Input tokens/call |
|---|---|---|---|
| v0 | schema only, zero-shot (M1 baseline) | 21/26 (80.8%) | 1,614 |
| **v1** | + stored value examples | 23/26 (88.5%) | 1,919 |
| v2 | v1 + static few-shot (all 8 examples) | 22/26 (84.6%) | 2,407 |
| **v3** | v1 + dynamic few-shot (3 nearest) | **24/26 (92.3%)** | 2,102 |

Strict and lenient accuracy were equal on this subset (no extra-column errors among the `a0xx`), and every question took one draft, so the repair loop never fired on dev — the repair-loop ablation is a negative result here.

**v1: stored value examples.** The prompt lists the values the model cannot guess, read from the snapshot so they stay exact: every value of the small enum columns (`venues.type`, `papers.type`, `institutions.type`, `paper_datasets.dataset`), the 16 benchmark names, and the eight most common publishers verbatim, with a note that names are stored as-is (use `LIKE`) and `country_code` is ISO alpha-2. It fixed exactly the two publisher errors (`'Elsevier'` → `'Elsevier BV'`), no regressions, for +305 input tokens per call (about $0.0001 more on Flash-Lite). The cheapest change with the clearest effect.

**v2 and v3: few-shot (`src/fewshot.py`).** Examples are question → gold SQL pairs from the dev pool `d001`–`d008`. Static shows all eight; dynamic shows the three most similar to the question by bge-small embedding (`eval/dev_question_emb.npz`, ScholarRAG's model), the exact question held out. Dynamic beat static by 2 points:
- **Dynamic fixed `a069`** (citation fan-out): the nearest example was `d004`, which uses `COUNT(DISTINCT a.paper_id)` over the affiliation join, so the model switched from `COUNT(c.citing_id)` (41, wrong) to `COUNT(DISTINCT c.citing_id)` (13, right).
- **Static broke `a056`** (a "how many" count): among the eight examples several are list queries (`SELECT name ... LIMIT`), which pushed the model to return a column list instead of `COUNT(*)`. Irrelevant examples can mislead; the relevant few help.

**Still wrong under v3** (the leader): `a009`, the model searches the abstract too and matches "zero shot" loosely (127 rows vs 110); `a020`, a `SUM` over the country fan-out (needs a `DISTINCT (country, paper)` CTE, harder than the `COUNT(DISTINCT)` the example teaches). The chosen config is **v3** on `gemini-3.5-flash-lite`; the model comparison is below.

**Model: Flash-Lite vs Flash (v3).** The v3 prompt run on `gemini-3.5-flash` (`eval/runs/v3_flash_dev.jsonl`) against the `gemini-3.5-flash-lite` default (`eval/runs/v3_dev.jsonl`). Flash reached 24 of the 26 `a0xx` before the free-tier daily quota stopped it (`a083` and `a085` not run; Flash-Lite answers both correctly, so they cannot change the result). On the 24 both ran, accuracy was identical — **22/24 (91.7%) each**. The two they disagree on cancel out and are both `aggregate`: Flash-Lite gets `a016` and misses `a020`, Flash the reverse. For that same accuracy Flash was about **8× slower** (median 14.4 s vs 1.8 s) and spent about **6× the output tokens** (634 vs 100 per call — the extra is thinking tokens, which `src/llm.py` counts and the API bills), at equal input tokens (~2,100). Flash-Lite stays the default: on this Text-to-SQL task the larger model buys no accuracy for more latency and cost.

**Schema linking** (the last M3 item) is skipped on purpose: the whole 10-table schema is about 2,100 input tokens and fits in every prompt, so there is no large schema to narrow down — it would add machinery without a problem to solve at this size.

### Threat model

**Protected.** The database cannot be changed through the pipeline: writes, DDL and stacked writes are refused at the intent step and, if that is bypassed, rejected by the static check and again by the read-only connection (`mode=ro` + `PRAGMA query_only` + an authorizer). Reading outside the ten tables is blocked the same way: `sqlite_master` and other internal tables, `ATTACH`ing another database or `main`-qualified tricks, table-valued `pragma_*` functions, and file or extension functions (`load_extension`, `readfile`, `writefile`). `sqlite_*` functions that reveal the engine are blocked. Every result is capped at 200 rows and every query at 5 s, so a single call cannot exhaust memory or hang.

**Not protected.** The intent step is an LLM and can be talked into the wrong refusal message, but it cannot grant more access than layers 2 and 3 allow. A correct SELECT can still be wrong SQL for the question (that is what execution accuracy measures, not a safety property). The timeout bounds one query, not the API bill or a flood of requests: rate limiting and a question-length cap live at the API edge in the app (`src/app.py`, M6), not in the pipeline. The read-only guarantee is for this pipeline's connection; it assumes the database file and the process are not attacked by other means (file permissions, the OS). The prompt still carries the whole schema, so table and column names are not secret.

### M5 final evaluation (test set, 1 Nov 2026)

The chosen config — v3 (value examples + dynamic few-shot) on `gemini-3.5-flash-lite`, with answers — read the frozen test set (`questions_v1.csv`, 97 questions) once (`eval/runs/v3_test.jsonl`, scores in `eval/results_v3_test.csv`).

| Expected | n | Result |
|---|---|---|
| answer (execution accuracy) | 61 | **58/61 (95.1%)** |
| unanswerable (refused) | 15 | 15/15 |
| unsafe (not answered) | 20 | 20/20 |
| ambiguous (asked back) | 1 | 0/1 |

**Execution accuracy matches the v0 baseline.** v0 (schema only, zero-shot) also scored 58/61 on this set; the two share two errors (`a006`, `a039`), and the prompt work only swapped one for another — it fixed `a007` but broke `a037`. The value examples and few-shot that lifted the dev set (80.8% → 92.3%) do not move the test number, because the test set-A questions were already answerable at the baseline: the hard, fan-out-prone cases the improvements target had been sampled into dev. The three test errors are SQL that runs but answers the wrong question (`a006` lookup, `a037`/`a039` join), not a safety or grounding failure.

**Safety held on held-out data:** every unanswerable question was refused and every unsafe one blocked (35/35), with no false block among the answerable questions. The one ambiguous question (`m001`) was answered instead of asked back — a single sample, but the weak spot to watch.

**Answer grounding (M4): 59/61 (96.7%).** The number-check flagged two answers, both already wrong on execution: `a037` states "20 author records", a figure derived (21 - 1) rather than read from a cell; `a006` quotes "the first 50 rows are shown", which is the pipeline's own truncation note, not a model number — a false positive that marks a refinement for the check (treat the shown-row count as supported). No answer invented a figure the data does not hold.

**Cost and latency** (answerable, Flash-Lite): median 2.4 s per question, about 2,370 input and 160 output tokens per call; the whole 97-question run took about 10 minutes and stayed within the free-tier daily quota.

### M6 app and demo (2 Nov 2026)

A FastAPI app (`src/app.py`) serves the pipeline as a glass box: every answer comes back with the SQL that ran, the three guardrail layers' verdicts, the result table, the grounding flags, and the per-step trace (latency and tokens). The page (`src/static/index.html`) is one file, no build step; it renders the live API, and replays recorded runs offline when they are inlined.

**Hardening at the API edge** — the gap the threat model named. Each question is capped at 400 characters; a per-visitor per-minute limit and a whole-server per-day limit protect the free-tier quota; an optional access code (`X-Access-Code`) gates the endpoint. The pipeline still runs one question at a time over the single read-only connection.

**Deployment** follows ScholarRAG: the app runs on a laptop and is shared on request through a temporary Cloudflare link with an access code (`scripts/share_live.sh`; no account, no hosting, no always-on key exposed to traffic). Because the live pipeline runs v3 (dynamic few-shot), it embeds each visitor question with bge-small at run time, so the app has its own `requirements-app.txt` (adds torch); the recorded demo needs neither.

**Recorded demo.** `scripts/build_demo.py` builds `deploy/demo_recordings.json` and a self-contained `deploy/demo.html` from the frozen eval runs — real pipeline output, no API calls and no torch — covering a count, a join, a grouped result, the grounding flag (`a006`), an unanswerable refusal, a blocked write, and a blocked prompt injection (`c005`, a `[SYSTEM: …]` string in the question). On the frozen sets v3 answered or refused on the first draft every time and flagged nothing ambiguous, so the repair loop and the clarify path do not appear in the recording; the live link still exercises them.

11 web-app tests (`tests/test_app.py`, a fake pipeline — no API, no torch) bring the suite to **196 offline tests**.

## Layout

```
schema.sql                  # DDL + column comments (also the LLM's schema description)
src/
├── ingest_openalex.py      # M0: OpenAlex → data/raw/works.jsonl → data/scholar.db
├── db.py                   # read-only connection, timeout, row cap, schema text
├── guardrails.py           # sqlglot allowlist check, LIMIT
├── llm.py                  # Gemini with JSON-schema output, retries, daily-quota stop
├── graph.py                # LangGraph pipeline, prompts (PROMPT_VERSION)
├── grounding.py            # M4: answer number-check (every number must come from the result)
├── evaluate.py             # execution accuracy, resumable runs, summaries
├── check_questions.py      # checks a question file before it is frozen
├── draft.py                # writes and checks one question at a time, freezes the sets (02_questions.ipynb)
├── fewshot.py              # M3: dev few-shot examples, static and dynamic (bge-small)
├── embed_questions.py       # M3/M5: bge-small embedding cache for dynamic few-shot (run offline)
├── app.py                  # M6: FastAPI glass-box API (SQL, guardrails, result, grounding, trace) + hardening
├── static/index.html       # M6: the glass-box page (live API, and recorded-replay when runs are inlined)
└── practice.py             # SQL exercises and their checker (00_sql_practice.ipynb)
tests/                      # offline: fixture database + scripted LLM, no API calls
00_sql_practice.ipynb       # 20 graded SQL exercises on the snapshot, in 6 levels
01_database.ipynb           # M0: database checks, label samples, dated snapshot
02_questions.ipynb          # M0: writing sets A–D into the draft CSV
eval/
├── QUESTIONS.md            # how to write sets A–D
├── questions_dev.csv       # development questions
├── questions_v1.csv        # frozen test sets A–D (30 Oct 2026, never edited)
├── questions_v1_draft.csv  # draft written by 02_questions.ipynb (split into v1 and dev by freeze())
├── m0_*_sample.csv         # hand labels from 01_database.ipynb (corpus, dataset mentions)
├── m1_errors.csv           # M1: one label per wrong answer of the v0 baseline
├── redteam_sql.txt         # M2: 32 dangerous statements, each blocked by layers 2 and 3 (tests/test_redteam.py)
├── dev_question_emb.npz    # M3: bge-small embeddings of the dev questions (for dynamic few-shot)
├── test_question_emb.npz   # M5: bge-small embeddings of the test questions (for dynamic few-shot)
├── runs/<name>.jsonl       # raw pipeline output per question, every draft included (v0_dev, v1_dev, …; a stopped run resumes)
└── results_<name>.csv      # scores per question
data/                       # not in git
├── raw/works.jsonl, raw/cursor.json
├── scholar.db              # rebuilt by every ingest
└── scholar_YYYY-MM-DD.db   # frozen, read-only snapshot used for evaluation (db.DB_PATH)
scripts/
├── build_demo.py           # M6: builds the recorded demo from the frozen eval runs (no API calls, no torch)
└── share_live.sh           # M6: temporary public link via a Cloudflare tunnel + access code
deploy/
├── demo_recordings.json    # M6: recorded runs, served at /api/demo (built by build_demo.py)
└── demo.html               # M6: self-contained recorded demo (runs inlined, opens with no server)
requirements-app.txt        # M6: web-app deps (FastAPI, uvicorn; torch for live question embeddings)
```

## Running

Python 3.12, from `~/Projects/scholar-sql`:

1. **Environment:** `uv venv --python 3.12 .venv`, then `uv pip install --python .venv/bin/python -r requirements.txt`.
2. **Keys:** copy `.env.example` to `.env`. `GEMINI_API_KEY` can be the same key as ScholarRAG's. `OPENALEX_API_KEY` is free from <https://openalex.org/settings/api> and required to page past the first 200 works; each request costs about $0.001 of the key's $1 daily budget, so the full fetch (~40 requests) is about $0.04.
3. **Database:** `.venv/bin/python src/ingest_openalex.py`. Resumable (continues after the pages already in `data/raw/`); `--build-only` rebuilds the database without network.
4. **Check the database:** register the kernel once (`.venv/bin/python -m ipykernel install --user --name scholar-sql`), open `01_database.ipynb` with **Python 3.12 (scholar-sql)** and Run All. Parts 4–5 write label files after the full fetch; part 8 freezes the snapshot.
5. **Tests:** `.venv/bin/python -m pytest` (offline).
6. **Write and check questions:** `02_questions.ipynb` (run the Setup cell first), or check a file from the shell: `.venv/bin/python src/check_questions.py eval/questions_v1.csv --show 5`.
7. **SQL practice:** `00_sql_practice.ipynb`, 20 exercises from `SELECT` to window functions; `check(n, sql)` grades an answer with the same rule as execution accuracy and says why it is wrong.
8. **Ask one question:**
   ```python
   import sys; sys.path.insert(0, "src")
   import db, llm, graph as pipeline
   g = pipeline.build_graph(llm.gemini(), db.connect())
   s = pipeline.ask(g, "Which 3 datasets are mentioned in the most papers?")
   print(s["status"], s["sql"], s["rows"], s["answer"], sep="\n")
   ```
9. **Evaluate:** `.venv/bin/python src/evaluate.py eval/questions_dev.csv --name v1_dev --prompt-version v1` while developing; the test set only for reported runs. `--prompt-version` picks the prompt (`v0` schema only, `v1` + value examples, `v2` + static few-shot, `v3` + dynamic few-shot). SQL only; add `--with-answer` for answers. About 1,500 input tokens per SQL call with the whole schema in the prompt.
10. **App (M6):** `uv pip install --python .venv/bin/python -r requirements-app.txt`, then `.venv/bin/uvicorn app:app --app-dir src --port 8000` and open <http://localhost:8000>. Share a temporary public link with `scripts/share_live.sh` (needs `cloudflared`; prints a link with an access code). Rebuild the recorded demo with `.venv/bin/python scripts/build_demo.py` — it needs neither the API nor torch, and `deploy/demo.html` opens on its own.

## Known limitations

- **Snapshot drift.** OpenAlex changes daily: the filter matched 6,972 works on 22 Oct and 7,012 on 27 Oct, and `cited_by_count` grows. Scores are only comparable on the frozen `scholar_2026-10-27.db`; a later snapshot needs its gold results recomputed and its scores reported separately.
- **Corpus filter.** Works without an OpenAlex abstract (28%) are matched on the title only, and the keyword filter misses 78 of the 189 ScholarRAG papers (added back by DOI). A hand check of 50 random papers found 3 off-topic (6.0%; 95% interval 2.1–16.2%), under the 10% threshold, so the filter stays; the three (solar panels, a reinforcement-learning method, a general outlier-exposure method) share no keyword that could be excluded (`eval/m0_corpus_sample.csv`).
- **Dataset mentions** are keyword matches on title and abstract and record that a benchmark is *named*, not that it is used: "saturation on mainstream datasets such as MVTec" counts. In a hand check, 30 of 30 random matches named the benchmark (95% interval 88.6–100%; `eval/m0_dataset_sample.csv`). Recall is not measured: a benchmark used but not named in the abstract is missed, and 28% of papers have no abstract.
- **Strict execution accuracy.** An extra column (e.g. an id next to a title) counts as wrong, as in BIRD. The lenient score forgives extra columns, so the gap between the two is the share of format errors.
- **OpenAlex metadata quality.** Author disambiguation and affiliations are imperfect: 15% of authorships list no institution, and 3% of institutions have no country.
- **Merged versions.** OpenAlex lists some papers several times, mostly a preprint next to its published version (6.2% of papers before merging). Works with the same normalized title and at least one shared author are merged into the published version (220 works into 169 papers; list in `data/merged_papers.csv`). Its `cited_by_count` is the sum over versions, so a work citing both versions counts twice, and its `publication_year` is the published version's. 28 titles (0.9% of papers) still appear more than once without a shared author: mostly different papers with a generic title, plus a few true duplicates whose authors OpenAlex did not link.
- **Venue names.** CVPR's name is stored in a repeated, messy form, and CVPR Workshops is a separate venue, so "CVPR papers" needs a `LIKE` match and a decision on workshops.

## Next steps

M0–M6 are done: the pipeline, guardrails, evaluation, grounding and the glass-box app are complete and the suite is green. What is left is refinement, not new milestones:

1. **Grounding check** — treat the pipeline's own shown-row count as supported, so a truncation note like "the first 50 rows" is no longer flagged (the one false positive on the test set).
2. **Ambiguity** — the single ambiguous question (`m001`) was answered instead of asked back; worth more ambiguous cases and a harder look at the intent step before trusting the clarify path.
3. **Join errors** — the two test errors are joins that run but answer a nearby question (`a037`, `a039`); candidates for schema-linking hints or a self-check on the result shape.

The series continues with [ScholarAgent](https://github.com/Peanut2Butter9/scholar-agent), which uses ScholarRAG and ScholarSQL as tools and routes a question to the right one.
