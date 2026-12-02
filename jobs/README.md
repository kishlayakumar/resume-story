# jobs/

Your coding agent turns each job into an application: a resume tailored to the job and to the country you are applying in, and answers to the questions recruiters keep asking. Give it a job posting in chat, in any language, or save postings here, one per file (`.md` or `.txt`), then ask it:

> Prepare my application for every job in jobs/.

It asks which country you are applying in when the posting does not say. Each job becomes an application on the home page of the app, with its tailored resume, its answers and a tracker card. Finished files move to `jobs/done/`, so running it again only picks up new ones.

| Folder | What is in it |
|---|---|
| `jobs/out/<company>-<role>/` | The resume as a PDF, ready to send |
| `jobs/done/` | Job postings already handled |
| `jobs/.work/` | The agent's working files |

Your answers (salary target, notice period, right to work and the rest) live in the app under **Recruiter answers**, not in this folder. The agent asks once for what only you know and reuses it for every job.

Everything in this folder except this README is gitignored, so your job postings and applications stay on your machine.

Setup: [SETUP.md](../SETUP.md#use-job-helper-with-a-coding-agent).
