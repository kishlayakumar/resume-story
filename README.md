# Resume Story

A job search, start to finish, on your own machine.

Resume Story is not a resume checker. It builds one complete CV with you, tells you how you fit a job before you spend an evening on it, writes the application for that job and that country, keeps track of where every application stands, and learns from each answer you get back.

It is free, open source (Apache-2.0) and local: your CV, your applications and your salary answers live in one SQLite file on your computer.

## What it does

**1. Builds your master CV from everything you have.**
Upload every CV you ever sent, your cover letters, and postings of jobs you held or want. An AI agent reads them and interviews you about what they leave out: results, numbers, team sizes, tools, what you actually did on that security project. Your answers go into a *career file*, in your words, and from there into one master CV. Nothing is invented; a claim that is not in the file is never made.

**2. Tells you how you fit, before anything is written.**
Paste a job posting or its link, in any language, and pick the country you are applying in. You get the posting in English if it was not, and a fit report: the share of the posting's requirements your CV covers, what is strong, and where the gaps are. For each gap you either say "I have this" and describe it, or you apply knowing it is missing.

**3. Writes the application.**
Three documents per job:

- a **resume** tailored to the job and to the country (length, paper size, language, what personal details a recruiter there expects), checked for the things applicant tracking systems trip over;
- a **cover letter**;
- **answers** to the questions recruiters always ask: salary expectation, notice period, right to work, relocation. Answer once; every later application reuses them.

The writing rule is "AI-assisted, not AI-written": it starts from your own sentences, keeps every fact and number, and avoids the phrases that make a recruiter stop reading.

**4. Tracks every application.**
A board with seven stages, from Saved to Accepted or Rejected. A job lands in Saved when you add it and moves to Applied when its resume is written. When the employer writes back, paste the email: a rejection, an interview invitation, an offer or a recruiter's question moves the card on its own, in seven languages, and shows you the sentence that decided it. Every card keeps a timeline of replies, notes and moves.

**5. Learns from the answers.**
For an interview: likely questions, the stories to tell, the gaps to read up on. For a rejection: where it ended (on the resume, after first contact, after an interview, at the offer), what that stage says to work on, and what you decide to change. The home page adds it up: your reply rate, the stage most rejections end at, and the requirements several postings ask for that your CV still lacks.

## Two ways to run the AI

| | Agent mode | Your own model |
|---|---|---|
| Who does the AI work | A coding agent you already use: Claude Code, Codex, Cursor or Copilot | A model you configure: OpenAI, Anthropic, Gemini, OpenRouter, DeepSeek, or Ollama on your machine |
| API key | None | Yours (none for Ollama) |
| Interview for the master CV | Yes | Add documents and notes yourself |
| Fit report, translation, tailored resume, cover letter | Yes | Yes |
| Recruiter answers | Written for you | You write them; they are stored and reused |
| Board, pasted replies, rejection review, insights | Yes | Yes |

The app is a connector to your agent. Upload your master CV or save a job posting and it goes on a queue, with nothing for you to copy and paste. You do not have to keep an agent session open: with Claude Code installed, the button in the app is enough, because the app starts Claude Code in the background for that one task (it can only use Resume Story's own commands, plus a web search when it prepares an application, and you can switch this off on the Master CV page). An agent session that is open and listening with the skill gets the work first, and any agent that can load the skill works; where the app cannot start one itself, the task waits for the next session. A master CV is read, and you are asked for what it leaves out. The answers a recruiter asks for (why you are leaving, your strengths, why you fit a role, why you want to move to another country) are drafted from it with one button, for you to check. A rejection is reviewed the same way. A posting becomes the whole application: how you fit, a two-page resume for that job and country, a cover letter, the recruiter answers, and an interview preparation with what the agent can read about the employer and an answer to practise for each likely question. Nothing is sent for you: the card stays in Saved until you say you applied.

How you fit is the agent's judgment, not a count of matching words. It reads each thing the posting asks for against your master CV and says whether your CV shows it, shows part of it, or does not, and under each one you see the line of your own CV it rests on. The app checks that line really is in your master CV before it accepts the verdict, and does the arithmetic.

The resume is two pages at most. Your master CV keeps everything; for each job the agent keeps what shows how you would add value to that employer and leaves the rest out. Every role and degree stays, so your work history has no hole in it, and nothing is added: the app checks each kept line against your master CV, and a number cannot move in from a line that was left out. Sections it hid are still there in the editor, one click from showing again.

The app never needs AI to store, score, render or track: reading a reply into a board stage, the fit arithmetic, the ATS checks and the PDFs are all plain code. The AI writes; the app checks what it wrote against your master CV.

In agent mode the agent works through a command-line tool (`resume-story`) or an MCP server (`resume-story-mcp`). The instructions it follows are in [`.claude/skills/resume-story/SKILL.md`](.claude/skills/resume-story/SKILL.md); in Claude Code that file is the `/resume-story` skill.

## Quick start

You need Python 3.14+, [uv](https://docs.astral.sh/uv/) and Node.js 26 (see `.nvmrc`).

```bash
git clone https://github.com/kishlayakumar/resume-story.git
cd resume-story

# Backend (API on :8000)
cd apps/backend
cp .env.example .env
uv sync
uv run playwright install chromium   # renders the PDFs
uv run app

# Frontend, in a second terminal (web app on :3000)
cd apps/frontend
npm install
npm run dev
```

Open <http://localhost:3000>.

**With a coding agent (no API key):** open this folder in your agent and say *"set up Resume Story"*. In Claude Code, type `/resume-story setup`. It installs, starts both servers, switches on agent mode and then asks for your CV.

**As a Claude Code plugin, without cloning first:** install the skill, then type `/resume-story:resume-story setup` in any folder. It asks where the app may go (`~/resume-story` unless you name another folder), fetches it and carries on as above.

```
/plugin install resume-story --marketplace kishlayakumar/resume-story
```

**With your own model:** open **Settings**, choose a provider and paste a key, or point it at a local Ollama.

**With Docker:** `docker compose up -d --build`.

Windows, ports already in use, Ollama, PostgreSQL and troubleshooting are covered in [SETUP.md](SETUP.md).

## Your data

- Everything is stored on your machine, in `~/.resume-story/data` (a SQLite file, your exports, an encrypted key store). That folder is outside the app's own, so your master CV and applications are still there when you fetch the app again, and every new agent session picks them up. An install that already kept its data in `apps/backend/data/` goes on using that folder. Postings you save as files are in `jobs/`.
- No account, no telemetry, no server of ours.
- Text leaves your machine only where you send it: to the model provider you configured, or to the provider of the coding agent you use. Reading a job posting from a link fetches that one page from your machine.
- API keys are encrypted at rest.
- **Reset database** in Settings deletes it all.

## Countries and languages

Resume and salary conventions are on file for 21 countries: Australia, Austria, Brazil, Canada, France, Germany, India, Ireland, Italy, Japan, Mexico, the Netherlands, New Zealand, Poland, Singapore, Spain, Sweden, Switzerland, the United Arab Emirates, the United Kingdom and the United States. Any other country works with safe defaults. They are written by hand in [`country_guide.py`](apps/backend/app/services/country_guide.py); corrections from people who hire or apply there are the most useful contribution this project can get.

The interface is available in English, Spanish, French, Japanese, Korean, Brazilian Portuguese and Simplified Chinese. Job postings can be in any language. Employer replies are read in English, German, French, Spanish, Portuguese, Italian and Dutch.

## How it is built

| Layer | Stack |
|---|---|
| Backend | FastAPI, Python 3.14, SQLAlchemy (SQLite by default, PostgreSQL optional), LiteLLM for model providers |
| Frontend | Next.js 16, React 19, Tailwind CSS v4 |
| PDFs | Headless Chromium through Playwright |
| Agent tools | An MCP server and the same tools as a command line |

```
apps/backend/     the API, the checks, the tools an agent calls
apps/frontend/    the web app
.claude/skills/   the instructions an agent follows
jobs/             postings you save for batch runs (gitignored)
```

Tests: `cd apps/backend && uv run pytest`, and `cd apps/frontend && npm run test`.

## Contributing

See [CONTRIBUTING.md](.github/CONTRIBUTING.md). Never attach your own CV or a real application to an issue.

## License and origin

Apache License 2.0; see [LICENSE](LICENSE).

Resume Story began as a fork of Resume Matcher, an Apache-2.0 project, and keeps its resume editor, templates, PDF rendering and scoring. What was changed and added is listed in [NOTICE](NOTICE).
