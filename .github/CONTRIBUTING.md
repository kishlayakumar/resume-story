# Contributing to Resume Story

Thank you for taking the time to contribute to Resume Story.

We want you to have a great experience making your first contribution.

This contribution could be anything from a small fix to a typo in our
documentation or a full feature.

Tell us what you enjoy working on and we would love to help!

If you would like to contribute, but don't know where to start, check the
issues that are labeled
`good first issue`
or
`help wanted`.

Contributions make the open-source community a fantastic place to learn, inspire, and create. Any contributions you make are greatly appreciated.

The development branch is `main`. This is the branch where all pull requests should be made.

## Reporting Bugs

Please try to create bug reports that are:

- Reproducible. Include steps to reproduce the problem.
- Specific. Include as much detail as possible: which version, what environment, etc.
- Unique. Do not duplicate existing opened issues.
- Scoped to a Single Bug. One bug per report.

## Testing

Please test your changes before submitting the PR. See [Running the tests](#running-the-tests).

## Good First Issues

We have a list of `help wanted` and `good first issue` that contains small features and bugs with a relatively limited scope. Nevertheless, this is a great place to get started, gain experience, and get familiar with our contribution process.

## Development

Follow these steps to set up the environment and run the application.

## How to install

1. Fork this repository on GitHub.

2. Clone the forked repository.

   ```bash
   git clone https://github.com/<YOUR-USERNAME>/resume-story.git
   cd resume-story
   ```

3. Follow [SETUP.md](../SETUP.md) to install prerequisites (Python 3.14+, Node.js, [uv](https://docs.astral.sh/uv/)) and configure an LLM provider.

4. Install dependencies and run the backend and frontend (separate terminals):

   ```bash
   # Backend: FastAPI on :8000
   cd apps/backend
   uv sync --extra dev
   uv run uvicorn app.main:app --reload --port 8000

   # Frontend: Next.js on :3000
   cd apps/frontend
   npm install
   npm run dev
   ```

5. Open <http://localhost:3000>.

### Docker

```bash
docker compose up -d
```

See [Docker Deployment](../SETUP.md#docker-deployment) for details and the optional PostgreSQL setup.

## Running the tests

```bash
(cd apps/backend && uv run pytest)     # backend
(cd apps/frontend && npm run test)     # frontend (vitest)
```

## Code Formatting

Format only the files you changed. Never run a whole-repo format, which rewrites files you didn't touch.

```bash
(cd apps/backend && uv run ruff format <files>)    # Python (ruff)
(cd apps/frontend && npx oxfmt <files>)            # Frontend (oxfmt)
(cd apps/frontend && npm run lint)                 # Frontend lint
```

## Git Hooks

The repo ships a `pre-push` hook that runs backend Ruff checks and tests, locale parity, and frontend Vitest and TypeScript checks when the local Node tools are available. Activate it once per clone:

```bash
git config core.hooksPath .githooks
```

See [`.githooks/README.md`](../.githooks/README.md) for details.

## Releasing

The skill never fetches the newest code. It fetches one release and checks its commit before anything is installed ("The app folder" in [`.claude/skills/resume-story/SKILL.md`](../.claude/skills/resume-story/SKILL.md)), so what runs on a user's machine is what was reviewed. When a change to the app is merged:

1. Tag the merge commit and push the tag: `git tag -a v2.1.0 <commit> -m "Resume Story v2.1.0"`, then `git push origin v2.1.0`. A pushed tag is never moved or reused.
2. In a pull request, put the new tag and the full commit hash in `SKILL.md`, everywhere the old ones are. `apps/backend/tests/unit/test_plugin_package.py` fails when they disagree with each other, or with the tag in your checkout.

A change to the skill alone needs no release: the skill is installed from `main`.

## What helps most

Pull requests and issues are welcome.

- **Country conventions.** `apps/backend/app/services/country_guide.py` holds what a recruiter in each country expects (length, paper, photo, salary, right to work). If you hire or apply in a country and an entry is wrong or missing, fix it and say what you checked it against.
- **Reply reading.** `apps/backend/app/services/reply_signals.py` reads an employer's email into a board stage in seven languages. Add phrases for your language, with a test in `tests/unit/test_reply_signals.py` for each.
- **Job boards.** `apps/backend/app/services/job_fetch.py` reads a posting from a link. If a board you use is read badly, open an issue with the link.
- **Translations** of the interface, in `apps/frontend/messages/`.
- Bugs: open an issue with what you did, what you expected and what happened.

Never attach your own CV, a real job application or anything from `apps/backend/data/` or `jobs/` to an issue.
