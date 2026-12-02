# AGENTS.md

Instructions for AI coding agents (Claude Code, Codex, Cursor, GitHub Copilot, Antigravity and others) opened in this repository.

## Using Resume Story

If the user wants to **use** Resume Story (set it up, build their master CV, add a job posting and see how they fit, make an application with a resume, a cover letter and recruiter answers, record an employer's reply, prepare an interview, review a rejection, export a PDF), read and follow [`.claude/skills/resume-story/SKILL.md`](.claude/skills/resume-story/SKILL.md).

You do the AI work, so no API key is needed. The `resume-story` command stores, checks, renders and tracks what you write, and the user edits the result in the web app at <http://localhost:3000>. In Claude Code the same instructions are the `/resume-story` skill.

Job descriptions the user saves for you go in [`jobs/`](jobs/README.md). That folder and the app's `apps/backend/data/` hold personal data and are gitignored: never commit them.

## Changing Resume Story's code

If the user wants to **change** Resume Story itself, follow [`.claude/CLAUDE.md`](.claude/CLAUDE.md) and [CONTRIBUTING.md](.github/CONTRIBUTING.md). Setup for development is in [SETUP.md](SETUP.md).
