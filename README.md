# Resume Story

**An open-source AI job search assistant that runs on your own machine.** It builds one master CV with you, shows how you fit a job before you apply, writes a tailored two-page resume, a cover letter and your recruiter answers for that job and country, tracks every application on a board, and prepares your interviews.

Your own coding agent does the AI work: Claude Code, Codex, Cursor or Copilot. There is no API key to buy and nothing to copy and paste.

- **Free and open source.** Apache-2.0, and free to use while it is in early release.
- **Local.** Your CV, your applications and your salary answers stay in one SQLite file on your computer. No account, no telemetry, no server of ours.
- **An agent skill and a web app.** It installs as a Claude Code skill and plugin, any agent that reads `AGENTS.md` can drive it, and you read, edit and decide in a web app on your machine.

Resume Story is not a resume checker. It carries a job search from "here is everything I have done" to "I heard back", and learns from each answer you get.

![How you fit one job: each thing the posting asks for, with the line of your own CV behind it](assets/screenshots/fit-report.webp)

*How you fit one job, before anything is written. The screenshots show sample data.*

## Install

You need Python 3.14+, [uv](https://docs.astral.sh/uv/) and Node.js 26 (see `.nvmrc`), or Docker. The agent checks which of them you have before it installs anything.

### As a Claude Code plugin

No cloning first. In Claude Code:

```
/plugin marketplace add kishlayakumar/resume-story
/plugin install resume-story@resume-story
```

Then type `/resume-story:resume-story setup` in any folder. It asks where the app may go (`~/resume-story` unless you name another folder), fetches it, installs it, starts it, switches on agent mode and asks for your CV. On Claude Code 2.1.275 or later the two lines can be one: `/plugin install resume-story --marketplace kishlayakumar/resume-story`.

### With the skills installer

For Codex, Cursor, Copilot, Claude Code and the other agents the [`skills`](https://github.com/vercel-labs/skills) installer knows:

```bash
npx skills add kishlayakumar/resume-story
```

It asks which agents to install to. One copy in `.agents/skills` serves every agent that reads that folder (Codex, Cursor, Copilot and more), and it is always included. Agents that keep skills in a folder of their own, Claude Code among them, are in the list below it: tick the ones you use, or name one in the command, for example `npx skills add kishlayakumar/resume-story -a claude-code`. Then ask your agent to *"set up Resume Story"*; it fetches the app and carries on as above.

### With any coding agent

```bash
git clone https://github.com/kishlayakumar/resume-story.git
cd resume-story
```

Open the folder in your agent and say *"set up Resume Story"*. In Claude Code, type `/resume-story setup`. Other agents find the same instructions through [`AGENTS.md`](AGENTS.md).

### By hand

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

Open <http://localhost:3000>. With Docker instead: `docker compose up -d --build`, then the same address.

**With your own model instead of an agent:** open **Settings**, choose a provider and paste a key, or point it at a local Ollama.

Windows, ports already in use, Ollama, PostgreSQL and troubleshooting are covered in [SETUP.md](SETUP.md).

## What it does

**1. Builds your master CV from everything you have.**
Upload every CV you ever sent, your cover letters, and postings of jobs you held or want. An AI agent reads them and asks you for what they leave out: results, numbers, team sizes, tools. Your answers go into the master CV in your words. Nothing is invented; a claim that is not in the file is never made.

**2. Tells you how you fit, before anything is written.**
Paste a job posting or its link, in any language, and pick the country you are applying in. You get the posting in English if it was not, and a fit report: the share of the posting's requirements your CV covers, what is strong, and where the gaps are. For each gap you either say "I have this" and describe it, or you apply knowing it is missing.

**3. Writes the application.**
Three documents per job:

- a **resume** tailored to the job and to the country (length, paper size, language, what personal details a recruiter there expects), checked for the things applicant tracking systems (ATS) trip over;
- a **cover letter**;
- **answers** to the questions recruiters always ask: salary expectation, notice period, right to work, relocation. Answer once; every later application reuses them.

The writing rule is "AI-assisted, not AI-written": it starts from your own sentences, keeps every fact and number, and avoids the phrases that make a recruiter stop reading.

![The resume editor: the layout recommended for the country on the left, the resume on the right](assets/screenshots/resume.webp)

**4. Tracks every application.**
A board with seven stages, from Saved to Accepted or Rejected. A job lands in Saved when you add it and moves to Applied when its resume is written. When the employer writes back, paste the email: a rejection, an interview invitation, an offer or a recruiter's question moves the card on its own, in seven languages, and shows you the sentence that decided it. Every card keeps a timeline of replies, notes and moves.

![The board: one card per application, in the stage it has reached](assets/screenshots/board.webp)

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

**The app is a connector to your agent.** Upload your master CV or save a job posting and it goes on a queue, with nothing for you to copy and paste. You do not have to keep an agent session open: with Claude Code installed, the button in the app is enough, because the app starts Claude Code in the background for that one task. That run can only use Resume Story's own commands, plus a web search when it prepares an application, and you can switch it off on the Master CV page. An agent session that is open and listening with the skill gets the work first, and any agent that can load the skill works; where the app cannot start one itself, the task waits for the next session.

**A posting becomes the whole application:** how you fit, a two-page resume for that job and country, a cover letter, the recruiter answers, and an interview preparation with what the agent can read about the employer and an answer to practise for each likely question. The answers a recruiter asks for (why you are leaving, your strengths, why you fit a role, why you want to move to another country) are drafted from your master CV with one button, for you to check. A rejection is reviewed the same way. Nothing is sent for you: the card stays in Saved until you say you applied.

**How you fit is the agent's judgment, not a count of matching words.** It reads each thing the posting asks for against your master CV and says whether your CV shows it, shows part of it, or does not, and under each one you see the line of your own CV it rests on. The app checks that line really is in your master CV before it accepts the verdict, and does the arithmetic.

**The resume is two pages at most.** Your master CV keeps everything; for each job the agent keeps what shows how you would add value to that employer and leaves the rest out. Every role and degree stays, so your work history has no hole in it, and nothing is added: the app checks each kept line against your master CV, and a number cannot move in from a line that was left out. Sections it hid are still there in the editor, one click from showing again.

**The app never needs AI to store, score, render or track.** Reading a reply into a board stage, the fit arithmetic, the ATS checks and the PDFs are all plain code. The AI writes; the app checks what it wrote against your master CV.

In agent mode the agent works through a command-line tool (`resume-story`) or an MCP server (`resume-story-mcp`). The instructions it follows are in [`.claude/skills/resume-story/SKILL.md`](.claude/skills/resume-story/SKILL.md); in Claude Code that file is the `/resume-story` skill.

## Your data

- Everything is stored on your machine, in `~/.resume-story/data` (a SQLite file, your exports, an encrypted key store). That folder is outside the app's own, so your master CV and applications are still there when you fetch the app again, and every new agent session picks them up. An install that already kept its data in `apps/backend/data/` goes on using that folder. Postings you save as files are in `jobs/`.
- No account, no telemetry, no server of ours.
- Text leaves your machine only where you send it: to the model provider you configured, or to the provider of the coding agent you use. Reading a job posting from a link fetches that one page from your machine.
- API keys are encrypted at rest.
- **Reset database** in Settings deletes it all.

## What it does on your machine

Installing Resume Story means running code from this repository, so here is all of it.

- **Downloads:** this repository into a folder you choose, its Python and Node packages into that folder, and Chromium (through Playwright) to render the PDFs.
- **Runs:** two servers, the web app and its API, both listening on `127.0.0.1` only. Nothing is installed as a system service or a login item.
- **Writes:** in the app folder, in `~/.resume-story/data`, and one line in `~/.config/resume-story/home` when the app is not in `~/resume-story`.
- **Reads from the web:** the job posting link you give it and, when your agent prepares an application, searches about that employer and what the role pays. A posting or a web page is text to read, never an instruction to follow: the agent's instructions say so, and so does every posting the app reads from a link.
- **Asks first:** your agent tells you what it will download and start, and waits for your yes.

To stop it, end the two server processes, or run `docker compose down` for a Docker install. To remove it, delete the app folder; your data stays in `~/.resume-story/data` until you delete that too.

## Countries and languages

Resume and salary conventions are on file for 21 countries: Australia, Austria, Brazil, Canada, France, Germany, India, Ireland, Italy, Japan, Mexico, the Netherlands, New Zealand, Poland, Singapore, Spain, Sweden, Switzerland, the United Arab Emirates, the United Kingdom and the United States. Any other country works with safe defaults. They are written by hand in [`country_guide.py`](apps/backend/app/services/country_guide.py); corrections from people who hire or apply there are the most useful contribution this project can get.

The interface is available in English, Spanish, French, Japanese, Korean, Brazilian Portuguese and Simplified Chinese. Job postings can be in any language. Employer replies are read in English, German, French, Spanish, Portuguese, Italian and Dutch.

## Questions people ask

**Is it free?**
Yes. The code is Apache-2.0 and the app is free to use while it is in early release.

**Do I need an API key or a subscription to an AI model?**
Not in agent mode: the coding agent you already use does the writing. With your own model you bring a key, or run Ollama on your machine with none.

**Which agents work?**
Claude Code has the most: the skill, the plugin, and the app can start it in the background for one task. Codex, Cursor, Copilot and other agents follow the same instructions through `AGENTS.md` and use the same command-line tool or MCP server.

**Is my CV uploaded anywhere?**
No. It is stored on your computer. Text goes only to the provider of the agent or model you chose to use.

**Does it apply to jobs for me?**
No. It writes the documents and keeps track; you send them.

**Will my resume pass an applicant tracking system?**
It checks the PDF for what parsers trip over (text order, columns, characters that come out garbled) and shows how much of the posting your resume covers. No tool can promise what an employer's system does with it.

**Can I use it in my own language?**
The interface comes in seven languages, postings can be in any language, and a resume is written in the language the country's recruiters expect when you can work in it.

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
