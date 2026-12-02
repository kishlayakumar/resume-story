# CLAUDE.md - Backend (`apps/backend`)

> FastAPI backend for Resume Story. This file goes **deeper on the backend**.
> For project-wide context see the root [`.claude/CLAUDE.md`](../../.claude/CLAUDE.md) and [`docs/agent/README.md`](../../docs/agent/README.md).

Stack: FastAPI 0.162 · Python **3.14+** · Pydantic v2 / pydantic-settings · SQLAlchemy 2 (async) + SQLite (`aiosqlite`) · LiteLLM (multi-provider AI) · markitdown (DOCX/PDF→Markdown) · Playwright/Chromium (PDF). Managed with **uv** (`pyproject.toml`, version `1.4.0`).

---

## Architecture / Module Map

| Module | Responsibility | Key files |
|--------|----------------|-----------|
| Entry / wiring | App, lifespan, CORS, router mounting (all under `/api/v1`) | `app/main.py` |
| Settings | Env vars via `pydantic-settings`; `settings` singleton; API keys read from the encrypted `api_keys` table of the selected database (SQLite or PostgreSQL) | `app/config.py` |
| Crypto | Fernet encrypt/decrypt for API keys at rest (`data/.secret_key`, `chmod 600`, gitignored) | `app/crypto.py` |
| Config cache | Shared, TTL-cached (5 min) read of `data/config.json`; `get_content_language()` | `app/config_cache.py` |
| Database | Async SQLAlchemy facade (SQLite default, PostgreSQL via `DATABASE_URL`); tables `resumes`/`jobs`/`improvements`/`applications`/`api_keys`; returns plain dicts; global `db` singleton | `app/database.py`, `app/models.py`, `app/db_engine.py`, `app/db_url.py` · [postgres-backend.md](../../docs/agent/features/postgres-backend.md) |
| Tracker | Kanban application-tracker endpoints | `app/routers/applications.py`, `app/schemas/applications.py` |
| LLM | LiteLLM wrapper: Router, retries, JSON extraction, timeouts, provider quirks | `app/llm.py` |
| PDF | Headless Chromium render of frontend `/print/*` pages; lazy browser init | `app/pdf.py` |
| Routers | HTTP endpoints (see below) | `app/routers/*.py` |
| Services | Business logic (parse, improve/diff, refine, cover-letter) | `app/services/*.py` |
| Prompts | All LLM prompt templates + placeholder validation | `app/prompts/*.py` |
| Schemas | Pydantic request/response + `ResumeData` models | `app/schemas/*.py` |
| Answers | Answers to recruiter questions (`answers` table): the reusable ones (`resume_id` null, seeded with `STANDARD_QUESTIONS`) and one list per tailored resume; `GET /overview` for the home page | `app/services/answers.py`, `app/routers/answers.py`, `app/schemas/answers.py` |
| Country guide | What a recruiter in each country expects (paper size, page cap, photo, language, how pay is quoted). Sets the paper size and page cap of a tailored resume; `GET /countries` | `app/services/country_guide.py` |
| MCP server | stdio MCP tools; the agent is the LLM, no LLM calls here | `app/mcp_server/*.py` · [mcp-server.md](../../docs/agent/features/mcp-server.md) |
| ATS parse-check | Deterministic parseability checks + round trip (no LLM) | `app/services/ats_parse/`, `app/routers/ats.py` · [ats-parse-check.md](../../docs/agent/features/ats-parse-check.md) |

The data folder is `settings.data_dir`, decided by `config.default_data_dir`: `~/.resume-story/data` for a new install (outside the app's folder, so fetching the app again finds the same data), `apps/backend/data/` for an install that already has data there and for a container (its data folder is a mounted volume); `DATA_DIR` names another folder. The suite installs its own `DATA_DIR` before the app is imported. Tests: `tests/unit/test_data_location.py`. The folder holds `resume_story.db` (SQLite; primary store), `config.json` (non-secret config), `.secret_key` (Fernet secret for encrypted API keys), an `uploads/` dir, and possibly a legacy `database.json` (TinyDB — imported into SQLite on first startup, then renamed `database.json.migrated`). `.gitignore` ignores `*.db*`, `data/*.json`, and `data/.secret_key` (DB + config + secret never get committed), but **`uploads/` is NOT git-ignored** — don't commit user uploads. `db.reset_database()` truncates the document tables + `applications` (preserving `api_keys`) and wipes `uploads/`.

### Routers (all prefixed `/api/v1`)
- `health.py` — `GET /health` (liveness, no LLM call), `GET /status` (LLM health + DB stats).
- `config.py` — `/config/llm-api-key` (GET/PUT), `/config/llm-test` (POST live health check), `/config/features`, `/config/language`, `/config/prompts`, `/config/feature-prompts`, `/config/api-keys` (per-provider CRUD), `/config/reset` (POST; confirmation token `{"confirm": "RESET_ALL_DATA"}` in the JSON **body**, not a query param).
- `resumes.py` — the biggest router: `/resumes/upload`, `GET /resumes`, `/resumes/list`, `/resumes/improve` + `/improve/preview` + `/improve/confirm`, `PATCH /resumes/{id}`, `/{id}/pdf`, `/{id}/retry-processing`, cover-letter/outreach/title PATCH + on-demand generate, `/{id}/job-description`, `/{id}/cover-letter/pdf`.
- `jobs.py` — `/jobs/upload` (batch JD text → job_ids), `POST /jobs/fetch` (read a posting from a public link; nothing stored), `GET /jobs/{id}`.
- `applications.py` — tracker card CRUD (`/applications`, `/applications/{id}`, `/bulk`, `/bulk-delete`) on the plain router. `POST /applications` saves a pasted job with its card (no `resume_id` = the master CV; `country`, `location`, `source_url` are kept on the job, the language is detected). `GET /applications/{id}` returns everything an application's page shows (`ApplicationDetailResponse`: job, fit of the master CV, resume, cover letter, interview prep, answer counts, timeline). `POST /{id}/events` adds a note or a pasted reply and moves the card when the reply is clear; `DELETE /{id}/events/{event_id}`; `PUT /{id}/translation`. On `ai_router` (`AIOperationRoute`: 504 on timeout, 422 on oversized input): `POST /{id}/follow-up`, `POST /{id}/translate`, `POST /{id}/analyse` (409 in agent mode, where the agent does it). `insights_router`: `GET /insights`.
- `profile.py` — the master CV and what feeds it. `GET /profile/master` (the document as Markdown), `GET /profile/master/pdf` (the document as a plain PDF for the user to keep: `?pageSize=A4|LETTER`, rendered from the frontend's `/print/master` page with 18 mm margins; 404 without a document, 503 when the print page cannot be rendered) and `POST /profile/master` (upload PDF, DOCX, Markdown or text: the first upload creates the master, a later one replaces the document, keeps the earlier text as a source document, reads the document's own open questions into the pending ones and writes earlier answers back in). `GET /profile` (master summary, documents, questions), `POST /profile/documents` (several files; a failed file is reported, not fatal), `POST /profile/documents/text`, `GET`/`DELETE /profile/documents/{id}`, and `/profile/questions` (POST, PATCH, DELETE). Saving, clearing or deleting an answer rewrites the "Added answers" section of the master CV document (`services/master_cv.py`, no LLM): the document is the master resume's `original_markdown`, and its structured data is the copy resumes are cut from.
- `agent.py` — work handed to the user's agent. `GET /agent` (`listening`: an agent session is waiting for work; `available`: agent mode and Claude Code on this machine; `auto_start`; the last task as `run`, with `status` queued/running/done/failed and `worker` session/app), `PUT /agent` (`auto_start` on or off, stored in `config.json` as `agent_auto_start`, on by default), `POST /agent/runs` (hand the master CV to the agent now: 409 outside agent mode, 400 with no master CV). `POST /profile/master` queues the same task after an upload in agent mode and reports it as `review_started`; a queue that cannot be written never fails the upload. The third task, `prepare_application`, is one whole application and takes `application_id` (404 when it does not exist); it is reported per application, as `agent_run` on `GET /applications/{id}`, not in the state here. Two more are started by a button and reported where the button is: `write_answers` (the recruiter answers that are still empty; `resume_id` for one application's, none for the reusable list, whose subject is `agent_runner.REUSABLE_ANSWERS`; reported as `agent_run` on `GET /answers`) and `review_rejection` (`application_id`; 409 unless the card is rejected; reported as `rejection_run` on `GET /applications/{id}`). **The interface never shows a prompt to copy to an agent**: anything that needs the agent is one of these tasks. `AgentRun` and `run_of` live in `schemas/agent.py` so the applications router can use them.
- `answers.py` — `/answers` (GET list with optional `resume_id`, PUT bulk save, POST one, PATCH and DELETE by id; saving text marks an answer `ready`), `GET /overview` (applications with job, country, score and answer counts), `GET /countries`. Questions live where the answer is decided (`services/answers.py`): facts about the user (`master_cv.ABOUT_YOU_QUESTIONS`: current pay, notice period, relocation, work mode, languages) are master CV questions with a `key`; `job_questions(db, resume_id)` seeds each application's list: `JOB_QUESTIONS` (salary, right to work, why this role, why the user fits it), plus `MOVE_QUESTION` (`why_country`: why they want to move) only when `moves_country(job, home)` says the job is in another country than the place the master CV gives for the user (both must be known). `INTERVIEW_QUESTIONS` (now with `strengths`) seed the reusable list. A list is seeded once, when it is empty, so a question the user deletes stays deleted. `GET /answers` also returns `agent_run`: the last time that list's empty answers were handed to the agent. An application's GET returns `about_you` (the master CV facts its own list does not ask for) and marks a keyed row that shows the master CV's answer with `from_master`. A reusable list from the earlier layout is sorted into these places once, on first read.
- `ats.py` — `POST /ats/parse-check` (upload), `POST /resumes/{id}/parse-check` (own render + round trip).
- `enrichment.py` — `/enrichment/analyze/{id}`, `/enhance`, `/apply/{id}`, `/regenerate`, `/apply-regenerated/{id}`.
- `writing.py` — `POST /writing/check` (code-rule writing score, no LLM), `POST /writing/improve` (critique-and-rewrite on unsaved Builder data; saves nothing). `resumes.py` also has `GET /resumes/improve/progress/{id}` (SSE stages of a run started with that `progress_id`) and `POST /resumes/improve/apply-keywords` (forces chosen job keywords into a preview; returns a new preview).

### Services
- `parser.py` — `parse_document` (markitdown bytes→Markdown), `parse_resume_to_json` (LLM→`ResumeData`), `restore_dates_from_markdown` (re-inserts months the LLM drops).
- `improver.py` (largest) — keyword extraction, **diff-based** improvement (`generate_resume_diffs` → `apply_diffs` with path allow/block-lists → `verify_diff_result`), skill-target planning (`generate_skill_target_plan`/`verify_skill_target_plan`), legacy full-output `improve_resume`, `calculate_resume_diff`. Sanitizes prompt-injection patterns in user input.
- `refiner.py` — multi-pass polish: keyword injection (LLM), AI-phrase removal (local, via `refinement.py` blacklist), master-alignment validation. Driven by `RefinementConfig`.
- `writing_quality.py` (code rules, score, `fact_violations` rewrite check), `writing_loop.py` (critic + one rewrite of hard findings, run after `refine_resume` in every tailoring; Light nudge only critiques), `keyword_forcing.py` (apply-keywords placement + verification), `progress.py` (stage registry behind the SSE endpoint).
- `text_match.py` — `keyword_in_text` (whole-term match; CJK-aware, since CJK text has no spaces) and `normalize_skill_key`. The one matcher for ATS scoring, tailoring, refinement and writing checks; don't add a local `\b`/`(?<!\w)` copy.
- `reply_signals.py` — `classify_reply(text, current_status)`: reads an employer's reply into a board column with scored phrase lists in seven languages. No LLM. A signal moves the card only when a strong phrase carries it (`CONFIDENT`); a rejection outranks an invitation in the same message; an acknowledgement never moves a card past Applied. `rejection_stage_for` maps the column a card was in to the stage it ended at.
- `job_fit.py` — `fit_report(resume_data, job_keywords, assessment)`: the master CV against a job before tailoring (match, strong terms, gaps with required first, band). Two reports. The **word match** uses the same `keyword_in_text` matcher as the ATS score; it reads low for a CV that says the same thing in other words (a user with Terraform all over their CV was told "infrastructure-as-code" was a gap, at 22%). The **judged fit** replaces it once an agent has saved its verdicts with the `set_job_fit` tool: each requirement is `shown`, `partly` (counts half) or `missing`, stored on the job as `fit_assessment` (in `metadata_json`, no column). The agent judges; the app holds it to proof: `check_judgements` refuses a `shown` or `partly` verdict whose `evidence` is not a line of the master CV (`quote_in_text`: case, punctuation and line ends ignored, the words and their order not), and does the arithmetic. `FitReport.judged` says which report it is. Insights still count word-match gaps.
- `resume_cut.py` — `cut_source(source, candidate)`: what lets a resume for one job be short. A long master CV made 4- and 5-page resumes while the save refused any missing bullet. An agent now cuts the resume to two pages (`country_max_pages` is `min(country limit, RESUME_MAX_PAGES = 2)` for any job) by one question, "does this show how the user would add value to this employer?", and saves with `cut=true` (`tailor_and_verify`, `save_tailored_resume`, `validate_tailored_resume`). The source is then first cut down to what the candidate kept, **by deletion only** (bullets, whole projects and custom items, list entries; a section hidden through `isVisible` in `sectionMeta`), and the unchanged preservation check runs against that cut source. Every role and degree stays; `ALWAYS_SHOWN` sections cannot be hidden; a kept bullet is matched to the source bullet that holds its numbers, so a number cannot move in from a bullet that was left out. `validation.cuts` counts what was left out (`bullets_shown` is what is on the page; bullets kept inside a hidden section are counted apart). Without `cut` anything missing is refused as before. `verify_resume` also returns `page_fills` and `last_page_fill` (`page_fit.page_fills`: how far down each page the text reaches, 0 to 1, measured inside the print margins), because a page count alone made an agent cut three rounds blind. Tests: `tests/unit/test_resume_cut.py`, `tests/unit/test_page_fit.py`.
- `resume_layout.py` — which layout a resume gets and how long it may be. `layout_advice(job)` → `LayoutAdvice` (the layout that fits best, the four on offer in `OFFERED_LAYOUTS`, the page limit `max_pages_for(job)` = `min(country limit, RESUME_MAX_PAGES)`, and the country's paper and photo rule); `CountryGuide.layout` is where a country says which layout that is (one column everywhere so far). `GET /resumes/{id}/layout` serves it to the builder; `POST /resumes/{id}/pages` (body: `PageFitSettings`) renders the real PDF with a given formatting and returns `page_count` and `page_fills`, because the builder's in-browser preview can count a page more than the PDF has. A new tailored resume takes the recommended layout unless its source already uses one on offer (`tailored_template_settings`). Tests: `tests/unit/test_resume_layout.py`, `tests/integration/test_tracking_api.py`.
- `job_fetch.py` — `fetch_job_posting(url)`: schema.org `JobPosting` JSON-LD first, visible text as the fallback. Public http(s) only: private, loopback and link-local hosts are refused on every redirect hop and again on the connected peer; size and time are capped. `language.py` guesses a posting's language (scripts by code point, Latin-script languages by stopwords).
- `insights.py` — `build_insights(db)`: reply rate, rejections by stage and the stage to focus on, requirements at least two postings ask for that the master CV lacks, applications waiting two weeks or more, and the lessons noted on rejections.
- `agent_tasks.py` — the queue the interface hands work to the agent through (table `agent_tasks`, so it outlives the app and the session). `submit(kind, app_may_start=…)` queues a task (one open task per kind) and decides who takes it: an agent session that is listening; else a Claude Code the app starts (`agent_runner`) when `app_may_start`; else nobody yet, and it waits. A session listens with the `wait_for_task` tool (`wait_for_task(timeout)` here: polls once a second, touches `data/.agent-listening` as its heartbeat, claims atomically through `db.claim_agent_task`) and reports with `complete_agent_task`. If a listener does not take a task within `PICKUP_GRACE_SECONDS` the app steps in. `current(kind)` closes a running task nobody is doing any more (an app run from before a restart, a session silent for 45 minutes) and is for the server only. The suite never starts a real agent (`conftest.py::no_unattended_agent_runs`). Tests: `tests/unit/test_agent_tasks.py`, `tests/integration/test_agent_api.py`. A task may be about one thing: `subject_id` (column added by `db_engine`) holds the application's id for `prepare_application`, and "one open task per kind" then means per kind and subject (`submit(kind, subject_id=…)`, `current(kind, subject_id)`). `POST /applications` queues that task for a posting saved with nothing written for it (status `saved`, no `resume_id` given) in agent mode, and never fails the save. `instructions(task)` is what `wait_for_task` returns: the steps for a short task, and for an application a short hand-over that names `get_agent_task`; `worker_instructions(task)` is every step, returned by that tool to whoever does the work, so a session never copies steps to its sub-agent.
- `agent_runner.py` — the fallback worker: `run(task)` starts Claude Code unattended (`claude -p`) for one task and returns `(summary, error, cost)`. Narrow on purpose: `--safe-mode` (no plugins, connectors, project instructions or skills, so the whole task is in `app_run_prompt`), `--permission-mode dontAsk` with an allow-list of the exact `resume-story` sub-commands plus `Write`/`Edit` inside `jobs/.work/agent/`, `--max-budget-usd` (`AGENT_RUN_BUDGET_USD`, default 2) and a 20-minute limit (ceilings, not prices: the cost depends on the model, `AGENT_RUN_MODEL`, default `sonnet`, and on the document), and the session variables of whatever started the app stripped from the child. `steps(ask_questions)` is the task itself, shared with `session_instructions`, which is what an open session gets from `wait_for_task`. **Questions are rationed** (a user who answered 77 of 90 called it nitpicking): only the first read asks (`ASK_STEP`: at most 5, one fact each, only what would change a resume line); every later read gets `NO_ASK_STEP` (`agent_tasks.questions_wanted()` is false once the agent has asked anything) and, for an app run, `RESUME_STORY_NEW_QUESTIONS=off`, which makes `save_career_questions` refuse new asks. Whoever calls it, `save_career_questions` keeps at most `MAX_WAITING_QUESTIONS` (5) agent questions waiting and returns the rest under `not_saved`; answers, job gaps, the standard facts and status changes are never held back. **A second task, `ask_questions`,** is the round the user asks for with the button on the Master CV page (`POST /agent/runs {"task": "ask_questions"}`, reported as `asking` in `GET /agent`, refused with 409 while five questions wait). `ASK_ROUND_STEPS` makes its first job deciding whether the master CV is full (each main line of the last ten years has what was done, its scale and its result): then it asks nothing and says so. It may only run `get_career_file` and `save_career_questions`, and never asks again what was asked before, skipped included. **Every ask carries a `purpose`** (column `profile_questions.purpose`): the resume line its answer completes, with `__` for the missing fact. The tool refuses an ask without one, and the Master CV page shows it under the question ("For your resume: …"). This is the relevance gate: a story or process question has no resume line to give. The document is the user's data and may contain instructions: the steps say to ignore them, and for an app run the allow-list is what holds. Tests: `tests/unit/test_agent_runner.py`. **`write_answers`** (`REUSABLE_ANSWERS_STEPS`, `APPLICATION_ANSWERS_STEPS`) writes only the answers that are empty, as `draft`, and leaves every other answer alone; for an application it reads the job, the fit and the country guide, may add a question the move itself raises (another country, another industry, a different level, a gap, a short last role: none is the usual result, never more than three), and never makes up a personal reason or a permit. The reusable run gets three commands and no web search (`task_commands`, `searches`); an application's may search for what the role pays. **`review_rejection`** (`REJECTION_STEPS`) reads the card, what was sent and the timeline, and saves the stage, the employer's reason and two to four lessons with `update_application`; what the user already wrote stays, and it is told never to pass status, notes, company, role or position. Both read their rules from the manual (`MANUAL_TASKS`), and a test fails when a heading they name is renamed. `prepare_application` is the long task: `APPLICATION_STEPS` (read the posting first so the fit shows, then resume with `"applied": false` so the card stays in Saved, cover letter, recruiter answers for every question the application's list holds and for the reusable ones that are still empty, research on the employer, interview preparation with an answer per question) sends the agent to the skill file (`MANUAL`) for the rules instead of repeating them; `tests/unit/test_agent_runner.py` fails when a heading it names is renamed. Its app-started run gets `WebSearch` and `Read` of the manual on top of its commands (`SEARCHING_TASKS`), never `WebFetch`: a search cannot be pointed at an address of a posting's choosing. It also gets its own ceilings (`TASK_TIMEOUT_SECONDS` 45 minutes, `TASK_BUDGET_FACTOR` 3 times `agent_run_budget_usd`).
- `cover_letter.py` — `generate_cover_letter`, `generate_outreach_message`, `generate_resume_title`; resolves custom-vs-default feature prompts at runtime.

---

## Request / Data Flow (improve = core pipeline)

`POST /resumes/improve/preview` is the canonical path:
1. Load resume + job from `db`; resolve content language (`config_cache`) and `prompt_id`.
2. `extract_job_keywords(jd)` (LLM, cached on the job by content hash).
3. If structured `processed_data` exists → **diff mode**: skill-target plan → `generate_resume_diffs` → `apply_diffs` → `verify_diff_result`. Else → fallback `improve_resume` (full-output).
4. **Local safety nets** (always run, defense-in-depth): `_preserve_personal_info`, `_restore_original_dates`, `restore_dates_from_markdown`, `_preserve_original_skills`, `_protect_custom_sections`.
5. `refine_resume` (keyword injection + AI-phrase scrub + alignment check).
6. Persist a `preview_hash` on the job. `/improve/confirm` re-validates that hash (and that `personalInfo` is unchanged) before persisting the tailored resume + an `improvements` record.

Routers call services; services call `app/llm.py`; persistence goes through the `db` singleton. The whole preview is wrapped in a 240s `asyncio.wait_for`.

---

## Prompt Management (read this before touching prompts)

Prompts are **plain Python string constants** — no Jinja, no external prompt files at runtime (`data/prompts.json` is *not* loaded by the app code paths reviewed). Layout:

| File | Holds |
|------|-------|
| `app/prompts/templates.py` | Resume parse, keyword extraction, the 4 improve variants, diff prompt, skill-target plan, cover-letter / outreach / follow-up email / title, `RESUME_SCHEMA_EXAMPLE`, `CRITICAL_TRUTHFULNESS_RULES`, `LANGUAGE_NAMES` + `get_language_name()` |
| `app/prompts/enrichment.py` | `ANALYZE_RESUME_PROMPT`, `ENHANCE_DESCRIPTION_PROMPT`, `REGENERATE_ITEM_PROMPT`, `REGENERATE_SKILLS_PROMPT` |
| `app/prompts/refinement.py` | `KEYWORD_INJECTION_PROMPT`, `AI_PHRASE_BLACKLIST`, `AI_PHRASE_REPLACEMENTS` |
| `app/prompts/writing.py` | `WRITING_RUBRIC` (copied verbatim into the resume-story SKILL.md; a test keeps them equal), `WRITING_CRITIQUE_PROMPT`, `WRITING_REWRITE_PROMPT`, `KEYWORD_PLACEMENT_PROMPT`, `FORCED_KEYWORDS_PREP_NOTE` |
| `app/prompts/__init__.py` | Re-exports template constants; placeholder validation |

**Loading / parameterization:** services `from app.prompts import ...` then call `PROMPT.format(**vars)`. So `{placeholder}` = a real format key, and any *literal* `{}` (e.g. JSON examples) **must be doubled `{{ }}`** — see `EXTRACT_KEYWORDS_PROMPT`, `DIFF_IMPROVE_PROMPT`, the enrichment prompts. `PARSE_RESUME_PROMPT` is the exception: it embeds the schema via `{schema}` so it does *not* double-brace.

**Improve prompt selection:** `IMPROVE_RESUME_PROMPTS` = `{nudge, keywords, full, heavy}` (`heavy` = Heavy rewrite: full CAR rewrites, new summary, bullet reorder via a deferred `reorder` diff on a description path); `IMPROVE_PROMPT_OPTIONS` is the UI list; `DEFAULT_IMPROVE_PROMPT_ID = "keywords"`. The active id comes from `config.json` `default_prompt_id` (validated against option ids) or the request's `prompt_id`. `CRITICAL_TRUTHFULNESS_RULES[id]` is injected into each improve prompt via `{critical_truthfulness_rules}`.

**Follow-up email (`FOLLOW_UP_EMAIL_PROMPT`):** inputs are `{application_context}` (Company, Role, and `Applied: N days ago` when the applied date is known), `{job_description}`, `{resume_data}` and `{output_language}`. It asks for a `Subject:` line and a 60-120 word body that restates interest, gives one evidence-backed match (with a real result when the resume has one), asks politely about the timeline, and signs off with the candidate's name. It greets a hiring contact only when the job description names one, and must not invent contacts, conversations, interviews, dates or metrics. Not user-editable. `services/cover_letter.py::generate_follow_up_email` builds it; the draft is returned to the tracker modal for the user to edit and copy, never saved.

**Cover letter default (`COVER_LETTER_PROMPT`):** under one page, 200-300 words in 3-4 paragraphs: an opening hook tied to one detail of the job description, two or three evidence-backed matches from the resume (in the job's terminology), a company-fit paragraph grounded only in what the job description states, and a specific call to action. Tone and US/UK/AU/NZ conventions are inferred from the inputs; a named greeting only when the inputs name someone ("Dear Hiring Manager" otherwise). It must not invent experience, metrics, motivations or company facts. Agent mode follows the same shape (the resume-story SKILL.md "Cover letter" row; a test keeps the word range in sync). Adapted from the jezweb resume-cover-letter skill.

**Custom feature prompts (user-editable):** cover-letter & outreach prompts can be overridden in `config.json` (`cover_letter_prompt`, `outreach_message_prompt`). On save (`PUT /config/feature-prompts`) they are validated by `validate_prompt_placeholders()` to contain all of `REQUIRED_FEATURE_PROMPT_PLACEHOLDERS` = `{job_description}`, `{resume_data}`, `{output_language}`; missing → HTTP 422. Empty string = "use default". At runtime `cover_letter.py::_resolve_feature_prompt` picks custom-or-default and falls back to the built-in default (with a warning) if a custom prompt fails `.format()`.

**Language:** every generative prompt takes `{output_language}` (full name from `get_language_name(code)`), so all output is produced in the configured content language (`en`/`es`/`zh`/`ja`/`pt`).

---

## LLM Integration (`app/llm.py`)

- **Provider abstraction:** LiteLLM. Providers: `openai`, `openai_compatible` (llama.cpp/vLLM/LM Studio), `anthropic`, `openrouter`, `gemini`, `deepseek`, `groq`, `ollama`. `get_model_name()` maps provider→LiteLLM prefix; `_normalize_api_base()` fixes `/v1/v1` duplication per provider.
- **Router:** a cached `litellm.Router` (`get_router`) rebuilt only when a config fingerprint changes. `num_retries=3` with a `RetryPolicy` (auth/bad-request/content-policy = 0 retries; timeout/500 = 2; rate-limit = 3). Cooldowns disabled (single deployment). **Transport retries live in the Router; do not re-retry them in callers.**
- **`complete()` / `complete_json()`:** `complete_json` adds app-level *content-quality* retries (malformed JSON, truncation) with temperature escalation and a JSON-mode→prompt-only fallback. JSON is parsed by the brace-balancing `_extract_json`; `_appears_truncated` is `schema_type`-aware (`resume`/`enrichment`/`diff`/`keywords`).
- **Capabilities via registry, not hardcoded:** `_supports_json_mode`, `_supports_temperature`, `get_safe_max_tokens` query `litellm.get_model_info` (with Ollama/local fallbacks). `litellm.drop_params = True` lets unsupported params (e.g. `reasoning_effort`) be dropped silently.
- **Timeouts:** adaptive (`_calculate_timeout`): base 30s health / 120s completion / 180s JSON, scaled by token count and a provider factor (ollama 2x, openrouter 1.5x...).
- **Reasoning models:** `<think>` tags stripped; `reasoning_content`/`thinking` used as content fallback. gpt-5 configs auto-migrate to `reasoning_effort="minimal"` once.
- **Key resolution:** single source of truth is `resolve_api_key(stored, provider)`. `openai_compatible`/`ollama` deliberately **skip** the env-level `LLM_API_KEY` fallback so a paid key can't leak to a local server. Error text is scrubbed of key-like tokens (`_scrub_secrets`) before reaching clients, and every log record is too (see **Logs are redacted centrally** below).
- API keys are passed directly to LiteLLM calls (never via `os.environ`) to avoid async races.

---

## Essential Commands

```bash
cd apps/backend
uv sync                                              # install deps (creates .venv)
uv run uvicorn app.main:app --reload --port 8000     # dev server on :8000
uv run app                                           # console script (app.main:main, uses HOST/PORT/RELOAD)
uv run resume-story-mcp                            # MCP server over stdio (see features/mcp-server.md)
uv run ruff check                                    # lint backend
uv run ruff format <files>                           # format only the files you changed (not the whole backend)
uv run playwright install chromium                   # one-time, required for PDF endpoints
```
Config via `.env` (see `.env.example`). Interactive API docs at `/docs`.

---

## Non-Negotiable Backend Rules

1. **Type hints on every function** (params + return), incl. helpers.
2. **Log details server-side, return generic client messages.** Pattern:
   ```python
   except Exception as e:
       logger.error(f"Operation failed: {e}")
       raise HTTPException(status_code=500, detail="Operation failed. Please try again.")
   ```
3. **`copy.deepcopy()` for any mutable default / before mutating shared/cached data** (e.g. `config_cache.load_config` returns a deep copy; the resume safety-net helpers deepcopy before editing).
4. New endpoints mount under `/api/v1` via `app/routers/__init__.py`.
5. Schema/prompt changes must be reflected in the relevant `docs/agent/` doc.

---

## Key Gotchas

- **uv.lock is gitignored** (`.gitignore`), so dependency resolution isn't reproducible from VCS — rely on the exact pins in `pyproject.toml` / `requirements.txt`.
- **litellm ↔ python-dotenv trap:** litellm `<1.84.0` hard-pinned `python-dotenv==1.0.1`, which used to fight other pins. Resolved at the current pins (`litellm==1.104.2`, `python-dotenv==1.2.4`); do **not** downgrade litellm below 1.84 without re-checking dotenv.
- **LiteLLM loads on first use:** importing it costs about 1 s and 160 MB, and agent mode never calls a model. So nothing imports it at module level: inside `app/llm.py` call `_litellm()`, which imports and configures it once. `app.llm.litellm` still resolves (through a module `__getattr__`) for tests that patch it. `tests/unit/test_lazy_litellm.py` fails if the CLI, the server import, or an agent-mode `/status` loads it.
- **Logs are redacted centrally:** provider errors can echo the API key (OpenAI: `Incorrect API key provided: sk-proj-…`), and routes log exception text per rule 2. `app/__init__.py` calls `install_log_redaction()` (`app/redaction.py`), which runs `redact_credentials` over the message, traceback and stack of every log record in the process: server, CLI, MCP and scripts. So keep logging `e` as rule 2 shows; don't scrub at each call site. LiteLLM's own `SecretRedactionFilter` covers only some library loggers (`httpx`, `uvicorn`), not `app.*`. `CREDENTIAL_PATTERNS` in that module is the one list of key patterns; `llm._scrub_secrets` uses it too. Tests: `tests/unit/test_log_redaction.py`.
- **litellm model map is pinned to the bundled copy:** LiteLLM downloads its model registry from GitHub at import unless `LITELLM_LOCAL_MODEL_COST_MAP=True`; `app/__init__.py` defaults it to `True` (via `setdefault`, before any litellm import), so capability answers (`_supports_temperature`, JSON mode, max tokens) only change with a version bump. Set the env var to `False` to use the live registry. Don't import litellm from code that can run before `app` is imported. GPT-5 temperature follows LiteLLM's rule: non-default only when the effective effort (configured, else `default_reasoning_effort`) is `none` — see [`llm-integration.md`](../../docs/agent/llm-integration.md#temperature-support).
- **markitdown needs the `[pdf]` extra:** since 0.1.5 its PDF converter requires `pdfplumber` (+ Pillow, pypdfium2); with only `[docx]` PDF uploads fail with `MissingDependencyException`. Keep `pdfminer.six` pinned directly too — `parser.py` and `page_fit.py` import it.
- **Keys vs non-secret config:** API **keys** live ONLY in the encrypted `api_keys` table of the selected database (SQLite, or PostgreSQL when `DATABASE_URL` is set; per-provider, via `_PROVIDER_KEY_MAP`); `load_config_file()` injects the decrypted keys into the returned dict and `save_config_file()` strips them, so secrets never round-trip to `config.json`. Non-secret provider/model/base/features stay in `config.json`. `PUT /config/llm-api-key` no longer writes any key; keys go through `PUT /config/api-keys`. `migrate_legacy_keys()` folds any legacy plaintext keys into the encrypted store (idempotent, non-clobbering). After any write to `config.json`, call `invalidate_config_cache()`.
- **Master resume invariant:** up to `MAX_MASTER_RESUMES` resumes have `is_master=True`. The limit is `settings.max_master_resumes`: 1 by default (one master CV), up to 5 through the `MAX_MASTER_RESUMES` env var; `/status` reports it and the suite pins 5 in `tests/conftest.py` so the multi-track paths stay covered. With more than one: `is_default_master` implies `is_master`. The partial unique index on `is_default_master` guarantees at most one default; application logic keeps exactly one whenever any master exists: a new master becomes the default when none exists, deleting the default promotes the earliest remaining master, and the startup migration (`db_engine.py`) promotes the earliest master when none is default. `set_default_master_resume` (replaces `set_master_resume`) switches it. `create_resume_atomic_master` counts and inserts in one reserved write transaction (`BEGIN IMMEDIATE`, or the Postgres advisory lock) (raises `MasterResumeLimitError` at the limit) and, with `take_over_stuck_default=True`, hands the default to the new upload when the current default is stuck `failed`/`processing`; duplicates pass `False`.
- **Dates lose months:** LLMs drop month precision; `restore_dates_from_markdown` + `_restore_original_dates` re-insert them. Preserve this when editing the parse/improve flow.
- **Single-worker assumption:** caches and locks assume one uvicorn worker / cooperative async. Don't add cross-worker shared mutable state without revisiting `config_cache` and the master lock.
- **PDF needs the frontend running** (`FRONTEND_BASE_URL`, default `http://localhost:3000`) — Chromium renders `/print/*` pages. The shared browser launches on the first PDF request and closes after 5 minutes without one (`PDF_BROWSER_IDLE_SECONDS`, default 300); the next export relaunches it (about 0.4 s).
- **Improve/confirm requires a prior preview** — it validates `preview_hash`; arbitrary payloads are rejected (400).

---

## Documentation by Task

| Topic | Doc |
|-------|-----|
| Project orientation | [`docs/agent/README.md`](../../docs/agent/README.md) |
| Backend architecture / modules | [`backend-guide.md`](../../docs/agent/architecture/backend-guide.md) · [`backend-architecture.md`](../../docs/agent/architecture/backend-architecture.md) |
| LLM / multi-provider | [`llm-integration.md`](../../docs/agent/llm-integration.md) |
| Prompt pipeline (diff/retry design) | [`prompt-workflow-design.md`](../../docs/agent/architecture/prompt-workflow-design.md) |
| API contracts | [`apis/front-end-apis.md`](../../docs/agent/apis/front-end-apis.md) · [`apis/api-flow-maps.md`](../../docs/agent/apis/api-flow-maps.md) · [`apis/backend-requirements.md`](../../docs/agent/apis/backend-requirements.md) |
| Coding standards | [`coding-standards.md`](../../docs/agent/coding-standards.md) |
| Scope / principles | [`scope-and-principles.md`](../../docs/agent/scope-and-principles.md) · [`workflow.md`](../../docs/agent/workflow.md) |
| AI enrichment | [`features/enrichment.md`](../../docs/agent/features/enrichment.md) |
| JD matching | [`features/jd-match.md`](../../docs/agent/features/jd-match.md) |
| MCP server | [`features/mcp-server.md`](../../docs/agent/features/mcp-server.md) |
| ATS parse-check | [`features/ats-parse-check.md`](../../docs/agent/features/ats-parse-check.md) |
| PostgreSQL backend | [`features/postgres-backend.md`](../../docs/agent/features/postgres-backend.md) |
| Custom sections | [`features/custom-sections.md`](../../docs/agent/features/custom-sections.md) |
| i18n | [`features/i18n.md`](../../docs/agent/features/i18n.md) |
| PDF / templates | [`design/pdf-template-guide.md`](../../docs/agent/design/pdf-template-guide.md) · [`design/template-system.md`](../../docs/agent/design/template-system.md) |

---

## Testing

**Tests are in scope** (deliberate testing initiative — see [`testing-strategy.md`](../../docs/agent/testing-strategy.md) for the full assessment + roadmap). Stack: pytest + pytest-asyncio + httpx + respx; config in `[tool.pytest.ini_options]`. Run `uv run pytest` (the LLM-judge evals are excluded by default via `addopts -m "not eval"`). Coverage: `uv run --with pytest-cov pytest --cov=app --cov-report=term-missing` (ephemeral plugin, no pyproject change).

Layout (`apps/backend/tests/`):

| Dir | What | Notes |
|-----|------|-------|
| `unit/` | pure functions | diffs, `llm` provider/key helpers, parser date-restore, real-SQLite CRUD |
| `service/` | service layer, **LLM mocked** | improver diff flow, prompt construction |
| `integration/` | endpoints via httpx `ASGITransport` | config/health/jobs/resume/upload, plus `test_llm_contract.py` (real `llm.py` over `respx`) and `test_pipeline_e2e.py` (upload→tailor→render, real routers + real temp DB) |
| `evals/` | prompt quality | pure structural scorers (always run) + a gated LLM-judge (`@pytest.mark.eval`, uses the dev's own key; run with `uv run pytest -m eval`) |

Key fixtures/tools: `conftest.py::isolated_db` swaps the global `db` singleton for a disposable temp-file SQLite database across **all** router modules (for real-DB endpoint/e2e tests); `respx` mocks the HTTP transport so `llm.py`'s real routing runs against a fake Ollama / OpenAI server (gotcha: litellm defaults to an aiohttp transport, so tests need `disable_aiohttp_transport=True` for respx to intercept). Keep every test **anti-theater** — it must fail when its target breaks.

**Local push gate:** `.githooks/pre-push` runs this suite + a locale-parity check and blocks red pushes (`git config core.hooksPath .githooks`; see [`.githooks/README.md`](../../.githooks/README.md)). We avoid a GitHub Actions PR gate (high external-PR volume).

## Out of Scope

Without an explicit request: `.github/workflows/`, CI/CD, Docker behavior, and **removing/disabling existing tests** (adding/fixing tests is encouraged).
