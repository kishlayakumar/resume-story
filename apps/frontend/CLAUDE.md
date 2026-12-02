# CLAUDE.md - Frontend (apps/frontend)

> Frontend deep-dive for Claude Code. Read the repo-root [`.claude/CLAUDE.md`](../../.claude/CLAUDE.md) and [`docs/agent/README.md`](../../docs/agent/README.md) first for project-wide context. This file goes deeper on the Next.js app only.

**Stack:** Next.js 16 (App Router, Turbopack) · React 19 · TypeScript (strict) · Tailwind CSS v4 · no UI framework (hand-rolled `components/ui`). Import alias `@/*` → `apps/frontend/*`.

---

## Route / Page Map

App Router under `app/`. A `(default)` route group wraps the main app in providers; `print/*` is provider-free (server-rendered for headless-Chromium PDF capture).

| Route | File | Type | Purpose |
|-------|------|------|---------|
| `/` | `app/(default)/page.tsx` | Server | Redirects to `/dashboard` |
| `/dashboard` | `app/(default)/dashboard/page.tsx` | Client | Home. In agent mode `components/dashboard/applications-home.tsx`: the master CV and its career file, a new application, every application with its stage, resume and answers, what the applications say (`InsightsPanel`), and the recruiter FAQ. With the app's own model, the classic grid: resume list, upload, delete, retry. `/status` picks; the last layout is remembered in localStorage so a reload does not flash the other |
| `/apply` | `app/(default)/apply/page.tsx` → `components/apply/new-application-view.tsx` | Client | Start an application: the posting (pasted, or read from its link) and the country. Saving puts the job on the board in Saved and opens its page. In agent mode the button reads "Save and prepare" when somebody starts on it at once (a listening session, or the Claude Code the app starts itself: no session has to be open) and plain "Save the job" when it will wait |
| `/applications/[id]` | `app/(default)/applications/[id]/page.tsx` → `components/application/application-view.tsx` | Client | One application: the next step, the fit of the master CV (`fit-panel.tsx`, with "I have this" per gap; a fit the agent judged shows each requirement with the line of the master CV behind it, split into shown, in part and gaps, and a word match says it is only that; in agent mode the word match is not shown while a run is open, because the agent's verdict is on its way), the posting and its English version, the documents (resume, cover letter, recruiter answers, interview preparation), the interview preparation itself (`prep-view.tsx`: what was read about the employer with a link per note, likely questions with the answer folded away to practise against, gaps, stories, questions to ask), the timeline with the reply box (`reply-box.tsx`, `timeline.tsx`), and the rejection review (`rejection-panel.tsx`). In agent mode a saved posting is on the agent's queue and `application-agent-status.tsx` replaces the first next-step card: waiting, being picked up, being written (with what is done so far, read from the page's own data), failed with the reason and a retry, done with the agent's report; a posting never handed over gets one button, `startApplicationRun`. A cover letter or an interview preparation that is missing is written by the same task (it does only the steps whose result is not there), from a **Write it** / **Prepare the interview** button. The rejection panel has **Review this rejection** (`startRejectionReview`; its task comes back as `rejection_run`, and the panel remounts when a review finishes so the saved stage, reason and lessons show). **Nothing in the app is a prompt to copy** (see the rule under Styling) |
| `/profile` | `app/(default)/profile/page.tsx` → `components/profile/career-file-view.tsx` | Client | The master CV: one document that holds everything about the user. Uploaded with `components/profile/master-cv-upload.tsx` (also on the home card), shown read-only through `components/common/markdown-view.tsx` (React elements only, no HTML from the document), and downloaded as it is: **Download PDF** (`GET /profile/master/pdf`, the plain document with no resume design) and **Download text file** (the Markdown already on the page, made into a file in the browser). Below it: pending questions (every saved answer is written into the document), experience the user adds, other source documents, and the button that has the document read into the structured copy resumes are cut from |
| `/answers` | `app/(default)/answers/page.tsx` → `components/answers/answers-view.tsx` | Client | Answers to recruiter questions: the reusable ones, or one application's with `?resume=<id>`. Edit in place, copy, add, delete. In agent mode **Fill in the answers** (shown while an answer is empty) puts the writing on the agent's queue (`startAnswersRun(resumeId)`); the list's `agent_run` says where it is, shown by `AgentTaskStatus` |
| `/builder` | `app/(default)/builder/page.tsx` | Client wrapper → `components/builder/resume-builder.tsx` | Resume editor (forms, drag-drop sections, layout and formatting, AI regenerate, cover letter / outreach). `formatting-controls.tsx` leads with a **recommendation**: the layout that fits the resume's job and country best (`fetchLayoutAdvice`), then the four layouts on offer (`OFFERED_TEMPLATES`; the other six still render for a resume saved on one, which shows it as no longer offered), with paper, margins, spacing and type folded under "Fine-tune". A resume written for a job has a **page limit** (two pages) whatever the layout: the count is the real PDF's (`measureResumePages`, never the preview's own pagination, which can count a page more), a new layout is tightened one step at a time until it fits (`tightenSettings`: compact mode, gaps, lines, margins, type last), and the tightening is undone when the layout changes again. A master CV has no limit and is not measured |
| `/tailor` | `app/(default)/tailor/page.tsx` | Client | Paste JD → preview/confirm tailored resume (diff modal). The app's own model only: in agent mode it (and `/queue`) redirects to `/apply`, where a posting is saved and prepared through the queue |
| `/tracker` | `app/(default)/tracker/page.tsx` | Client | Kanban application tracker — 7-column board (drag/drop, bulk ops, manual add). A card's dialog takes a pasted reply too and links to the application's page |
| `/settings` | `app/(default)/settings/page.tsx` | Client | LLM provider/model/key, per-provider API keys, features, prompts, language, reset DB |
| `/resumes/[id]` | `app/(default)/resumes/[id]/page.tsx` | Client | View one resume, download PDF, rename, enrichment modal |
| `/print/resumes/[id]` | `app/print/resumes/[id]/page.tsx` | **Server** | Print-only resume render for PDF (reads `searchParams` for template settings + `lang`) |
| `/print/cover-letter/[id]` | `app/print/cover-letter/[id]/page.tsx` | **Server** | Print-only cover-letter render for PDF |
| `/print/master` | `app/print/master/page.tsx` | **Server** | Print-only render of the master CV document for its PDF. Margins come from the PDF renderer. Lines a converted PDF left cut at its page width are joined with `unwrapHardWraps` (`components/common/markdown-view.tsx`). **A new print page's root class must be added to the `visibility: visible` rule under `@media print` in `globals.css`, or its PDF is blank** (`tests/print-page-visibility.test.ts` checks this) |

`app/layout.tsx` (root) wires fonts (Space Grotesk for the label face, Noto Sans SC/KR/JP as CJK fallbacks for resume content), the `theme-color` viewport meta (`lib/theme-color.ts`, kept equal to Canvas by a test) and global CSS. `app/(default)/layout.tsx` nests providers: `StatusCacheProvider` → `LanguageProvider` → `ResumePreviewProvider` → `LocalizedErrorBoundary` → `MotionProvider` → `EffectsProvider` (whether the page background effect is on: default on, stored in localStorage, toggled in Settings; outside the provider effects are off, so `print/*` never shows one).

> Most pages are `'use client'`. The `print/*` pages are intentionally server components and fetch from the backend directly via `API_BASE` + `lib/i18n/server.ts` (`translate`). Do not add `'use client'` to them.

---

## Directory Layout

```
app/                 # routes (see table)
components/
  ui/                # primitives: button (+ buttonClass), input, textarea, label,
                     #   dialog, confirm-dialog, link-dialog, dropdown, card,
                     #   retro-tabs, toggle-switch, segmented-control, alert,
                     #   toaster (+ lazy-toaster: sonner toasts, Swiss-styled),
                     #   brand-icon (monochrome brand marks), status-indicator,
                     #   panel-header, empty-state, page-frame, page-header,
                     #   rich-text-editor (Tiptap), rich-text-toolbar
  builder/           # builder page UI + forms/ (per-section form components)
  dashboard/         # resume list/card, upload dialog
  tailor/            # diff-preview-modal
  tracker/           # kanban-board, kanban-column, application-card,
                     #   card-detail-modal, bulk-action-bar,
                     #   manual-add-application-dialog, reorder.ts (pure planMove)
  enrichment/        # AI enrichment wizard modal/steps
  resume/            # resume render templates (single/two-column, modern) + styles/*.module.css
  preview/           # paginated A4/Letter preview (use-pagination.ts)
  home/              # swiss-grid (the classic home's frame)
  application/       # application-view, application-agent-status, prep-view, fit-panel, reply-box, timeline, rejection-panel
  apply/             # new-application-view
  profile/           # career-file-view
  settings/          # chatgpt-connection, subscription-risk-dialog
  effects/           # background-effect (client wrapper, renders nothing when off),
                     #   dither-field (the canvas pixel-beams background)
  common/            # error-boundary, resume_previewer_context, motion-provider,
                     #   motion-features, presence (FadePresence/FadeItem),
                     #   llm-setup-alert, default-badge, section-nav (the five places,
                     #   at the top of each page)
lib/
  api/               # backend client (see Data Flow)
  i18n/              # translation engine (see i18n)
  context/           # status-cache, language-context, effects-context
  effects/           # beams.ts (pure frame maths for the pixel-beams background)
  motion.ts          # EASE_OUT_EXPO, DURATION, SPRING (the motion vocabulary)
  format-date.ts     # formatDate(value, locale) — the one date formatter
  theme-color.ts     # THEME_COLOR (= Canvas)
  utils/             # download, html-sanitizer, keyword-matcher, section-helpers
  types/             # template-settings
  config/brand.ts    # APP_NAME / APP_DESCRIPTION (the product's name, in one place)
  constants/page-dimensions.ts
hooks/               # use-file-upload, use-regenerate-wizard, use-enrichment-wizard
i18n/config.ts       # locale list + names/flags (NOTE: distinct from lib/i18n)
messages/            # en/es/fr/ja/ko/pt-BR/zh JSON (see i18n)
tests/               # vitest (see Testing)
```

---

## Data Flow (page → hook → lib/api → backend)

All backend calls go through **`lib/api/`** — never call `fetch` to the backend directly from a component.

- `lib/api/client.ts` — single source of truth. Exports `apiFetch / apiPost / apiPatch / apiPut / apiDelete`, `API_URL`, `API_BASE`, `getUploadUrl()`.
  - Base URL: `NEXT_PUBLIC_API_URL` (default `'/'`) → `API_BASE` becomes `/api/v1`. On the **server** a `/`-relative base is rewritten to `${BACKEND_ORIGIN}/api/v1` (`INTERNAL_API_ORIGIN`, default `http://127.0.0.1:8000`, the same origin the proxy uses); browser uses the relative path (proxied by `next.config.ts` rewrites to `BACKEND_ORIGIN`).
  - Default request timeout **240_000ms** (matches backend `wait_for` hard limit). `AbortError` → friendly "Request timed out" message.
- `lib/api/resume.ts` — resumes/jobs: upload, improve / improve.preview / improve.confirm, fetch, list, update (PATCH), PDF URLs + blob download, delete, cover-letter / outreach generate+update, rename, retry-processing, fetch JD.
- `lib/api/config.ts` — LLM config, `testLlmConnection`, system `/status`, feature flags, prompt config, **feature prompts** (`FeaturePromptsError` for 422 `missing_placeholders`), **per-provider API-key management** (each provider's key persists independently — switching the active provider no longer wipes another's; stored encrypted server-side), language config, `resetDatabase`. `PROVIDER_INFO` lists supported providers + default models.
- `lib/api/enrichment.ts` — AI enrichment (analyze/enhance/apply) and AI regenerate (regenerate/apply-regenerated).
- `lib/api/answers.ts` — recruiter answers (`fetchAnswers`, `createAnswer`, `updateAnswer`, `deleteAnswer`), the home `fetchOverview`, and `fetchCountries` / `matchCountry` for the country conventions.
- `lib/api/tracker.ts` — the board and everything on an application's page: grouped list, detail (posting, fit, resume, cover letter, interview prep, answer counts, timeline), saving a job (`createApplication` with `status: 'saved'`, country, location, link), status/position/notes/rejection PATCH, bulk move, delete, `addApplicationEvent` (a note, or a pasted reply that moves the card), `saveJobTranslation`, `translateJob` / `analyseJob` (own-model installs), `fetchJobPosting` (read a posting from a link) and `fetchInsights`.
- `lib/api/agent.ts` — work handed to the user's agent: `fetchAgentState` (is an agent session listening, can the app start Claude Code itself, may it, and the last task), `startMasterReview` (hand the master CV over now), `startQuestionRound` (ask what the master CV still lacks for a resume; the agent says so and asks nothing when it is full), `startApplicationRun(applicationId)` (the whole application for a saved posting; its task comes back as `agent_run` on the application's detail), `startAnswersRun(resumeId | null)` (the recruiter answers that are still empty: the reusable ones, or one application's), `startRejectionReview(applicationId)`, `setAutoStart`. `AgentReviewStatus` takes `task` and shows either one. `components/agent/agent-review-status.tsx` shows it on the home card and the Master CV page: waiting for an agent, being picked up, being read, what the agent reported (plain text, hideable), and why a task failed with a retry. `components/agent/agent-task-status.tsx` (`AgentTaskStatus`, `useAgentStart`) is the same for a task started with a button on any other page (the answers, a rejection review): give it the run, the agent state and the six message keys of the task. Every page fetches the state inside its `load`, so the 4-second agent refresh is the polling.
- `lib/api/profile.ts` — the master CV (`fetchMasterCv`, `uploadMasterCv`) and what feeds it: `fetchProfile`, `uploadProfileDocuments` (several files in one multipart request), `addProfileText`, `deleteProfileDocument`, and the questions (`addProfileQuestion`, `updateProfileQuestion`, `deleteProfileQuestion`).
- `lib/api/layout.ts` — `fetchLayoutAdvice(resumeId)` (the layout that fits the resume's job and country, the layouts on offer, the page limit, and the country's paper and photo rule) and `measureResumePages(resumeId, settings)` (page count and fill of the real PDF for the formatting on screen).
- `lib/api/index.ts` — barrel re-export (note: not everything is re-exported; some functions are imported from `./resume` / `./config` / `./enrichment` directly).

**Contracts:** `lib/api/*` interfaces mirror backend Pydantic schemas. See [front-end-apis.md](../../docs/agent/apis/front-end-apis.md) and [api-flow-maps.md](../../docs/agent/apis/api-flow-maps.md).

**Shared client state (React Context, not a fetch lib):**
- `StatusCacheProvider` (`lib/context/status-cache.tsx`) — caches `/status` (LLM health 30min, DB stats 5min stale), with optimistic counter updates. Use `useStatusCache()` / `useIsStatusStale()`.
- `LanguageProvider` (`lib/context/language-context.tsx`) — UI + content language, localStorage + backend sync. Use `useLanguage()`.

> The **tracker board owns its state locally** — `components/tracker/kanban-board.tsx` holds the columns in `useState` and owns the single `@dnd-kit` `DndContext`. There is **no** `TrackerProvider` / tracker context; don't look for one.

---

## i18n — READ THIS BEFORE TOUCHING TRANSLATIONS

Two distinct settings, configured independently in Settings:
- **UI language** — interface text, client-only (`uiLanguage`, localStorage).
- **Content language** — language the LLM writes resumes/cover letters in (`contentLanguage`, persisted to backend).

**Supported locales (source of truth = `i18n/config.ts`):** `en`, `es`, `zh`, `ja`, `pt`, `fr`, `ko` — seven (the `pt` file is `messages/pt-BR.json`, imported as `pt`). The `docs/agent/features/i18n.md` table may lag behind; trust the code.

Engine (no external i18n lib, plain JSON):
- `i18n/config.ts` — `locales`, `defaultLocale='en'`, `localeNames`, `localeFlags`.
- `lib/i18n/messages.ts` — static-imports every locale JSON; the critical types live here.
- `lib/i18n/translations.ts` — `useTranslations()` returns `{ t, messages, locale }`; `t('a.b.c', params)` does dot-path lookup + `{placeholder}` substitution. Missing key returns the key string (no throw).
- `lib/i18n/server.ts` — `translate(locale, key, params)` for server/print pages.

### ⚠️ CRITICAL build-breaking constraint

`lib/i18n/messages.ts`:
```ts
export type Messages = typeof en;                       // shape derived from en.json
const allMessages: Record<Locale, Messages> = { en, es, zh, ja, pt, fr, ko };
```
Because every locale is typed as `Messages` (= the exact shape of `en.json`), **every locale JSON must structurally match `en.json` exactly.** Add a key to `en.json` and the production `tsc` / `next build` FAILS until that same key path exists in `es`, `fr`, `ja`, `ko`, `pt-BR`, and `zh`. (A real build break was caused by exactly this.)

**When editing translations:** any key you add/remove/rename in `en.json` MUST be mirrored in all 7 files (`en`, `es`, `fr`, `ja`, `ko`, `pt-BR`, `zh`) with identical structure (`scripts/check_locale_parity.py` and `tests/i18n-locale-parity.test.ts` enforce it). `npm run dev` may tolerate drift; the build will not.

The tracker ships a `tracker.*` key tree (`columns`, `modal`, `manualAdd`, `bulk`, `errors`, `scroll`) plus `nav.applicationTracker`, present in all 7 locale files — subject to the same parity rule.

See [i18n.md](../../docs/agent/features/i18n.md), [i18n-preparation.md](../../docs/agent/features/i18n-preparation.md).

---

## Styling: ink and paper (MANDATORY)

The interface was redesigned on 2026-11-27 from the hard-edged Swiss style to a quiet "ink and paper" one: a cool grey desk, white sheets, blue-black ink for text, ink blue for actions. All UI changes MUST follow it. The token names keep their `sw-` prefix and the guard keeps its name, so older docs that say "Swiss" mean this system; where they describe square corners, hard shadows, upper-case mono labels or `//` subtitle prefixes, they are out of date.

Tailwind v4, configured **in CSS** (`app/(default)/css/globals.css`: hex values on `:root` as `--sw-*`, mapped in `@theme inline`); there is no `tailwind.config`. Light theme only. Use semantic tokens only; raw hex, `rgba()` and Tailwind palette scales (`blue-700`, `gray-500`) are banned outside `globals.css`.

| Token | Hex | Use |
|-------|-----|-----|
| `canvas` | `#EDF0F4` | The desk: page background (`bg-canvas`) |
| `white` | `#FFFFFF` | Sheets: cards, inputs, dialogs |
| `ink` / `ink-soft` | `#141C28` / `#364152` | Headings and selected states / body text |
| `steel` | `#566273` | Secondary text, placeholders (AA on every surface, panel included) |
| `paper`, `panel`, `panel-hover` | `#F6F8FA`, `#E2E7ED`, `#D3DAE3` | Sub-panel tint, secondary fills, hover fill |
| `line` | `#D5DBE4` | Hairlines: box borders and dividers. `border-ink` and `divide-ink` resolve to it (`--border-color-ink`), so a border "in ink" is a hairline |
| `field` | `#77859A` | Form field outlines (`border-field`): 3:1 on white and on the desk |
| `primary` (+`-hover`) | `#2B4ACB` | Ink blue: links, primary actions, focus |
| `success` (+`-hover`) | `#13713F` | Ready, confirmed |
| `destructive` (+`-hover`) | `#C4281C` | Delete, errors |
| `warning` (+`-hover`) | `#F97316` | Orange fill. **Ink text only**; use `warning-text` (`#A84A02`) for orange labels and icons |
| `info-tint`, `success-tint`, `warning-tint`, `destructive-tint` | `#EEF2FE`, `#EDF9F1`, `#FFF6EC`, `#FDF0EF` | Alert fills |
| `highlight`, `overlay` | `#FFF085`, `rgb(20 28 40 / 0.45)` | Keyword `<mark>`; dialog backdrop |

Conventions:
- **Corners by role:** `rounded-md` controls (buttons, fields, tabs), `rounded-lg` boxes and alerts, `rounded-xl` dialogs, `rounded-full` dots and switches. The resume sheet stays square, like paper. No other radius.
- **Borders:** 1px hairlines (`border border-ink`) on boxes and dividers; form fields use `border border-field`. A hairline never marks a control on its own.
- **Elevation by role, always soft and straight down:** boxes that sit in the page are flat (`shadow-sw-nested` is zero; keep the class, it names the role). Only what floats casts a shadow: `shadow-sw-sm` controls (via `Button`/`buttonClass`) · `shadow-sw-default` menus, popovers, toasts · `shadow-sw-lg` dialogs · `shadow-sw-card` the resume and cover-letter sheet · `shadow-sw-xl` reserved. No `shadow-md`, no `shadow-[…]`. Nothing moves on hover; a button changes fill and drops its shadow when pressed. `tests/swiss-shadows.test.ts` pins the six tokens.
- **Type:** IBM Plex Sans for everything read and clicked (`font-sans`; `font-mono` is the old label role and renders in the same face), IBM Plex Serif (`font-serif`) for page, dialog and document titles. **Sentence case everywhere: no `uppercase`, no wide tracking.** Type floor is `text-xs`; page H1 is `text-3xl md:text-4xl` serif semibold; field labels are `text-sm font-medium text-ink`.
- **Spacing:** 4px scale: `1, 2, 3, 4, 6, 8, 12, 16`. No `5, 7, 9, 10, 11, 14`, no half-steps outside `components/ui/**`.
- **Selection is ink, blue is action:** a selected segment, tab or switch is `bg-ink text-white`.
- **One blue, on the resume too.** `components/resume/styles/_tokens.css` carries the app's own ink, hairlines and blue (`tests/resume-palette.test.ts` fails when they drift from `globals.css`). A resume has no accent-colour choice: `ACCENT_COLOR_MAP` maps every stored colour to that blue.
- **No prompt to copy, anywhere.** The app never tells the user to ask, paste to or copy something for their agent, and there is no dialog that shows a prompt (the old `AgentPromptDialog` and its `agentPrompt.*` texts are gone). What needs the agent is a button that puts a task on the queue (`lib/api/agent.ts`) and a status that says where it is. Where no queue task exists for something the app's own model does (rewriting parts of a resume, an outreach message, a follow-up email, the batch queue), agent mode does not show the control at all.
- **Every page opens with `SectionNav`** (the five places), never a "Back to dashboard" link; the builder alone keeps a back button, because leaving it has to check for unsaved edits. A section heading (`PanelHeader`) is a heading on a hairline with no dot or icon beside it: colour is for meaning.
- **Phone gutter is 16px:** `PageHeader` and each page body use `px-4` below `md` and `md:px-12` from there.
- **Status is a dot and a label** (`StatusIndicator`): green ready, orange to check, blue waiting or active, red failed. Never colour alone.
- **The page has no frame.** `PageFrame` is the centred content column on the desk (`data-page-frame`); `PageHeader` is a serif title with a plain sentence under it and a hairline below. Boxes inside carry the structure.
- **The background effect is off** until the user turns it on in Settings (`EffectsProvider defaultEnabled={false}` in `app/(default)/layout.tsx`).
- **One signature detail:** the country stamp on an application (`CountryStamp` in `components/dashboard/applications-home.tsx`), a two-letter code in a double ring. Do not add more ornaments.
- **Classic dashboard tiles** (the non-agent grid) still highlight with a full `bg-primary` fill and white text on hover and keyboard focus.
- **Use the primitives** in `components/ui/**` and don't restyle them at call sites. A `<Link>` that looks like a button takes `buttonClass({ variant, size })`, never a `<Button>` inside a `<Link>`. Pages use `PageFrame` (`width`: `narrow` = `max-w-4xl` for single-column form pages, `default` = `max-w-[86rem]`, `wide` = `max-w-[104rem]`) + `PageHeader`; alerts are `Alert`; an outcome the user doesn't act on ("Resume downloaded") is a toast: `toast.success(…)` imported from `components/ui/toaster`, never from `sonner`. Choices and retryable errors stay `ConfirmDialog`; persistent status is `StatusIndicator` (`SpinnerGap` only for work in flight); panels open with `PanelHeader`; empty lists use `EmptyState`. Dates go through `formatDate(value, locale)`.
- **Focus:** controls `focus-visible:ring-2 ring-primary ring-offset-2 ring-offset-canvas`; fields `focus-visible:border-primary ring-1 ring-primary`. Never a bare `focus:`.
- **Legacy names:** don't use the shadcn-era `bg-background`, `steel-grey`, `paper-tint`, `muted-foreground`, `secondary`, `muted`; the guard's `legacy-token` rule flags them.

**The guard** (still named Swiss guard). Run `npm run guard -- <path>` on what you touched; it prints `file:line [rule]` with a fix hint. Its `radius` rule allows only the house radii. `tests/swiss-guard.test.ts` ratchets the counts in `tests/swiss-guard.allowlist.json`: it fails when a count rises (new drift) and when one falls without the allowlist being lowered. Lower the allowlist with `npm run guard:update`, which refuses increases. Fix drift; never raise the allowlist. `components/resume/**` and `app/print/**` are out of its scope.

**Motion.** `import { m } from 'motion/react'` only; `LazyMotion` runs in `strict` mode, so `motion.*` throws and the guard's `motion-import` rule flags it (never import `framer-motion` directly; see the alias gotcha below). `MotionProvider` lives in `app/(default)/layout.tsx` and never in `app/print/**`. Use `FadePresence` and `FadeItem` (`components/common/presence.tsx`) for alerts and list items; `Dialog` and `Dropdown` animate themselves. Take durations, the curve and the spring from `lib/motion.ts`. Motion is feedback only: press-in on hover, `transform`/`opacity` for presence, surfaces snap, no `transition-all`, no `layout`. Read reduced motion with `useReducedMotion()`, never raw `matchMedia`. The home hero entrance is plain CSS (`.hero-enter`).

Resume render templates have their own CSS modules in `components/resume/styles/` (`_tokens.css`, `swiss-single`, `swiss-two-column`, `modern`, `modern-two-column`). Template types/settings: `lib/types/template-settings.ts`. The Serif/Sans/Mono choices render in Noto Serif, Noto Sans and Noto Sans Mono, loaded by `components/dashboard/resume-component.tsx` from static `@fontsource/*` files so the preview and the PDF use the same fonts, never OS fonts; keep them static (Chromium writes variable fonts into PDFs as Type 3 fonts with uneven letter spacing). See [resume-templates.md](../../docs/agent/features/resume-templates.md), [template-system.md](../../docs/agent/design/template-system.md), [pdf-template-guide.md](../../docs/agent/design/pdf-template-guide.md), [adding-resume-templates.md](../../docs/agent/features/adding-resume-templates.md).

---

## Essential Commands

```bash
# from apps/frontend
npm install
npm run dev       # next dev --turbopack (:3000)
npm run build     # next build  (runs tsc — i18n shape drift fails HERE)
npm run start
npm run lint      # oxlint + oxfmt --check (JS/TS files)
npm run typecheck # tsc --noEmit
npx oxfmt <files> # format only the files you changed
npm run format    # oxfmt on EVERY supported file, incl. JSON and Markdown — don't use it for a change
npm run test      # vitest run (includes the Swiss guard and contrast tests)
npm run guard     # Swiss drift report; `npm run guard -- <path>` to filter
npm run guard:update  # lower the guard allowlist (refuses increases)
npm run report:first-load  # first-load JS per route, after a build
```

Backend must run separately on :8000 (see root CLAUDE.md). Frontend proxies `/api/*`, `/docs`, `/redoc`, `/openapi.json` to `BACKEND_ORIGIN` via `next.config.ts` rewrites. **Do not create `app/api/` routes** — filesystem routes shadow the proxy.

---

## Non-Negotiable Frontend Rules

1. All UI MUST follow the ink-and-paper system above: corners and elevation by role, hairline borders, sentence case, semantic tokens, shared primitives, and a clean `npm run guard -- <path>` on what you touched.
2. Run `npm run lint` before committing frontend changes, and format only the files you changed with `npx oxfmt <files>`. Never run `npm run format` for a change: bare `oxfmt` rewrites every supported file (JSON and Markdown too, which `lint` doesn't even check), so files you never touched end up in your diff.
3. Any `en.json` key change MUST be mirrored across all 7 locale files (see i18n) or the build breaks.
4. **Textarea Enter-key pattern** — confirmed in code (e.g. `app/(default)/tailor/page.tsx`): when a textarea sits inside a dialog/form that submits on Enter, stop propagation:
   ```tsx
   const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
     if (e.key === 'Enter') e.stopPropagation();
   };
   ```
5. All backend access via `lib/api/*` (never raw `fetch` to the backend in components).
6. Sanitize user/LLM HTML with `sanitizeHtml` (`lib/utils/html-sanitizer.ts`, DOMPurify, whitelist `strong/em/u/a`) before `dangerouslySetInnerHTML`.
7. Next.js perf patterns are required reading: [nextjs-performance pack](../../docs/portable/nextjs-performance/README.md) + [checklist](../../docs/portable/nextjs-performance/checklist.md).

---

## Key Gotchas

- **Resume templates repeat their markup on purpose:** each template in `components/resume/` carries its own full section rendering, so blocks of it look duplicated across templates. That is by design (owner decision). Don't extract shared components or "deduplicate" them, even when a code-quality tool flags it.
- **In a resume template, space a flex column's items with `gap`, never margins:** Chromium mis-paginates a flex column whose items have margins. When an item's bottom margin crosses the page end, the PDF moves the whole section to the next page and leaves a blank gap. So `.resume-items` (`_base.module.css`), deedy's `.entries`, and the two-column templates' `.mainColumn`/`.sidebarColumn` zero their children's margins and widen the gap to match. Test: `apps/backend/tests/integration/test_pdf_page_breaks.py`.
- **Icons are Phosphor:** import from `@phosphor-icons/react` (`@phosphor-icons/react/dist/ssr` in server components such as `page-header`) at the default `regular` weight; `optimizePackageImports` in `next.config.ts` tree-shakes it, tiptap and dnd-kit, so there is no deep-path import. The guard's `lucide-import` rule flags `lucide-react` everywhere except `components/resume/**`: the printed templates still use `lucide-react` (and keep it in the bundle). Brand marks (AI providers, LinkedIn, GitHub) are `<BrandIcon name="…" />` from `components/ui/brand-icon.tsx`, never Phosphor's logo glyphs.
- **240s timeout** on AI calls (`apiFetch` default) — matches backend; don't shorten for improve/regenerate flows.
- **`print/*` pages are server components** that read template settings from `searchParams` and call the backend via internal origin — keep them server-side.
- Two i18n locations exist: `i18n/` (config) and `lib/i18n/` (engine). Don't confuse them.
- **`motion/react` is aliased to `framer-motion` for Turbopack** (`turbopack.resolveAlias` in `next.config.ts`). Without it `import { m } from 'motion/react'` pulls in most of framer-motion and defeats `LazyMotion`'s lazy chunk (about +43 KB gzip per product route). Keep the alias, and keep `framer-motion` and `motion` pinned together. Details and the budget (250 KB per route, currently exceeded; the bundle pass is a separate sub-project) are in [first-load-js.md](../../docs/agent/architecture/first-load-js.md).
- **Linting is Oxlint** (`.oxlintrc.json`, migrated from the old `eslint-config-next` setup: Next.js core-web-vitals, React/React Compiler hooks rules, jsx-a11y subset, TypeScript recommended). Only listed rules run (`correctness` category off). `react/set-state-in-effect` stays off (existing effects sync props/DOM measurements). Formatting is Oxfmt (`.oxfmtrc.json`, migrated from Prettier with the same options except `endOfLine`, now `lf`; import and Tailwind class sorting off) and is enforced by the `oxfmt --check` half of `npm run lint`. Oxlint honours `eslint-disable` comments; new ones use `oxlint-disable-next-line <rule> -- <reason>` (three intentional `new Date()` render reads carry `react/purity` disables).

---

## Testing

`vitest` (jsdom) + Testing Library. Config `vitest.config.ts`, setup `vitest.setup.ts` (auto-cleanup, and a global mock of `motion/react` that renders `m.*` as plain DOM and presence as a passthrough, so tests see the final state immediately). Run `npm run test` (or `./node_modules/.bin/vitest run`). **Tests are in scope** (see [testing-strategy.md](../../docs/agent/testing-strategy.md)); keep them deterministic and anti-theater (a test must fail when its target breaks).

Specs (`tests/`):
- **i18n** — `i18n-utils.test.ts` (`getNestedValue` dot-path + `applyParams` substitution), `i18n-locale-parity.test.ts` (every `messages/*.json` must structurally match `en.json` — the in-suite guard for the build break).
- **lib/utils** — `keyword-matcher.test.ts`, `section-helpers.test.ts`, `html-sanitizer.test.ts` (XSS whitelist), `download-utils.test.ts`.
- **lib/api** — `api-client.test.ts` (URL resolution, timeout/AbortError; `fetch` stubbed).
- **job search** — `application-view.test.tsx` (next step by state, the agent's task on an application in each state, fit and gaps, posting versions, the reply box moving and undoing, rejection review, documents, interview preparation with sources and folded answers), `new-application.test.tsx` (link reading, saving to Saved), `career-file.test.tsx` (multi-file upload, questions, own experience), `agent-mode.test.tsx` (home, insights, and `AgentTaskStatus` in each state), `answers-view.test.tsx` (the fill-in button and its task), `builder-agent-mode-panels.test.tsx` (the builder generates nothing with the user's agent).
- **components** — `diff-preview-modal.test.tsx`, `regenerate-wizard.test.tsx`, plus behaviour specs for the shared primitives: `dialog`, `dropdown`, `segmented-control`, `toggle-tabs`, `button`, `card`, `alert-status`, `panel-empty`, `page-frame`, `presence`, `reduced-motion`.
- **effects and icons** — `beams.test.ts` (pure frame maths), `dither-field.test.tsx` (canvas loop against a fake 2D context: reduced motion, hidden tab, off-screen), `effects-context.test.tsx` (default on, storage, off outside the provider), `background-effect.test.tsx`, `brand-icon.test.tsx` (every mark is single-colour `currentColor`), `builder-brand-marks.test.tsx` (the outreach preview shows LinkedIn and the project form GitHub as brand marks).
- **Swiss design** — `swiss-guard.test.ts` (the count ratchet over `tests/swiss-guard.allowlist.json`), `swiss-guard-rules.test.ts` (every rule flags what it should and allows what it should), `swiss-contrast.test.ts` (parses the `--sw-*` hex from `globals.css` and asserts WCAG 2.2 AA for every text and text-on-fill pairing, 3:1 for meaningful graphics, and that `THEME_COLOR` equals Canvas), `swiss-shadows.test.ts` (parses the `--shadow-sw-*` tokens: exactly six, none blurred or spread, the five floating/pressing roles solid `#000000`, and `nested` pinned to `4px 4px 0px 0px rgb(0 0 0 / 0.15)`). Changing a token so a pairing falls below its threshold, or turning a shadow soft, fails the test.

Pure logic (i18n, utils, api) is tested directly with stubbed `fetch`/`t`; component specs render via Testing Library. The locale-parity spec mirrors `scripts/check_locale_parity.py` (which the pre-push hook also runs without Node). The local `pre-push` gate runs this vitest suite too when Node is available — `git config core.hooksPath .githooks`; see [`.githooks/README.md`](../../.githooks/README.md).

---

## Documentation by Task

| Task | Docs |
|------|------|
| Frontend architecture / user flow | [frontend-architecture.md](../../docs/agent/architecture/frontend-architecture.md), [frontend-workflow.md](../../docs/agent/architecture/frontend-workflow.md) |
| Coding conventions | [coding-standards.md](../../docs/agent/coding-standards.md) |
| API contracts | [front-end-apis.md](../../docs/agent/apis/front-end-apis.md), [api-flow-maps.md](../../docs/agent/apis/api-flow-maps.md) |
| Scope / principles / process | [scope-and-principles.md](../../docs/agent/scope-and-principles.md), [workflow.md](../../docs/agent/workflow.md) |
| Swiss design system (MANDATORY) | [pack README](../../docs/portable/swiss-design-system/README.md), [tokens](../../docs/portable/swiss-design-system/tokens.md), [components](../../docs/portable/swiss-design-system/components.md), [anti-patterns](../../docs/portable/swiss-design-system/anti-patterns.md), [layouts](../../docs/portable/swiss-design-system/layouts.md) |
| Swiss realignment (decisions, tokens, phases) | [swiss-realignment-design.md](../../docs/superpowers/specs/2026-10-10-swiss-realignment-design.md) |
| First-load JS budget and the Motion alias | [first-load-js.md](../../docs/agent/architecture/first-load-js.md) |
| Next.js performance (REQUIRED) | [pack README](../../docs/portable/nextjs-performance/README.md), [checklist](../../docs/portable/nextjs-performance/checklist.md) |
| i18n | [i18n.md](../../docs/agent/features/i18n.md), [i18n-preparation.md](../../docs/agent/features/i18n-preparation.md) |
| Resume templates / PDF | [resume-templates.md](../../docs/agent/features/resume-templates.md), [template-system.md](../../docs/agent/design/template-system.md), [pdf-template-guide.md](../../docs/agent/design/pdf-template-guide.md), [adding-resume-templates.md](../../docs/agent/features/adding-resume-templates.md) |
| Custom sections | [custom-sections.md](../../docs/agent/features/custom-sections.md) |
| AI enrichment | [enrichment.md](../../docs/agent/features/enrichment.md) |
| JD matching | [jd-match.md](../../docs/agent/features/jd-match.md) |

---

## Out of Scope (do not modify without explicit request)

- `.github/workflows/`, CI/CD, Docker behavior
- Existing tests (no removal/disabling)
- `next.config.ts` rewrites / proxy behavior unless the task is about it
