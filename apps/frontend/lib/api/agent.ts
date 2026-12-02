import { apiFetch, apiPost, apiPut, parseErrorDetail } from './client';

/**
 * What the app can hand to the agent: a read of the master CV into the copy resumes are
 * cut from, or a round of questions about what the master CV still lacks for a resume.
 */
export type AgentTask = 'review_master_cv' | 'ask_questions';

/**
 * Every task on the agent's queue. A whole application (the posting read and its
 * documents written) and the review of a rejection are about one application, so
 * they are reported on that page; the answers to recruiter questions are reported
 * on theirs.
 */
export type AgentTaskName =
  | AgentTask
  | 'prepare_application'
  | 'write_answers'
  | 'review_rejection';

/** A task the app handed to the user's agent. */
export interface AgentRun {
  run_id: string;
  task: AgentTaskName;
  /**
   * What the task is about, for a task about one thing: an application's id, or for
   * the answers the resume's id ("reusable" for the reusable list).
   */
  subject_id?: string | null;
  /** queued: waiting for an agent. running: an agent has it. */
  status: 'queued' | 'running' | 'done' | 'failed';
  /** Who has it: an agent session the user has open, or an agent the app started. */
  worker: 'session' | 'app' | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  /** What the agent said it did. Plain text written by the agent: show it, never run it. */
  summary: string | null;
  /** Why a failed task failed, in words for the user. */
  error: string | null;
  cost_usd: number | null;
}

export interface AgentState {
  /** True when an agent session with the skill is waiting for work from the app. */
  listening: boolean;
  /** True when the app can start Claude Code itself on this computer. */
  available: boolean;
  /** True when the app may do that on its own when no session is open. */
  auto_start: boolean;
  /** The last read of the master CV handed over, if any. */
  run: AgentRun | null;
  /** The last round of questions the user asked for, if any. */
  asking?: AgentRun | null;
}

async function state(res: Response, fallback: string): Promise<AgentState> {
  if (!res.ok) {
    const detail = parseErrorDetail(await res.text().catch(() => ''));
    throw new Error(detail || `${fallback} (status ${res.status}).`);
  }
  return res.json() as Promise<AgentState>;
}

export async function fetchAgentState(): Promise<AgentState> {
  const res = await apiFetch('/agent', { credentials: 'include' });
  return state(res, 'Failed to load the agent status');
}

/**
 * Have the agent read the master CV. An open agent session takes it; with none
 * open the app starts its own agent where it can; otherwise it waits in the queue.
 */
export async function startMasterReview(): Promise<AgentState> {
  const res = await apiPost('/agent/runs', { task: 'review_master_cv' });
  return state(res, 'Failed to hand this to your agent');
}

/**
 * Have the agent check what the master CV still lacks for a resume and ask for it.
 * A master CV gets full: then the agent says so and asks nothing. Refused (with the
 * reason) while five questions are still waiting for the user.
 */
export async function startQuestionRound(): Promise<AgentState> {
  const res = await apiPost('/agent/runs', { task: 'ask_questions' });
  return state(res, 'Failed to hand this to your agent');
}

/**
 * Have the agent prepare one application: read the posting, show the fit, and write
 * the resume, the cover letter, the recruiter answers and the interview preparation.
 * Saving a posting does this on its own; this is for one saved earlier, and for
 * starting again after a failure.
 */
export async function startApplicationRun(applicationId: string): Promise<AgentState> {
  const res = await apiPost('/agent/runs', {
    task: 'prepare_application',
    application_id: applicationId,
  });
  return state(res, 'Failed to hand this to your agent');
}

/**
 * Have the answers that are still empty written: the reusable ones, or with a resume's
 * id the ones of that application. Answers that are there stay as they are.
 */
export async function startAnswersRun(resumeId: string | null): Promise<AgentState> {
  const res = await apiPost('/agent/runs', {
    task: 'write_answers',
    ...(resumeId ? { resume_id: resumeId } : {}),
  });
  return state(res, 'Failed to start this');
}

/**
 * Have a rejected application reviewed: what most likely decided it and what to change,
 * saved to its card. Refused (with the reason) for an application that is not rejected.
 */
export async function startRejectionReview(applicationId: string): Promise<AgentState> {
  const res = await apiPost('/agent/runs', {
    task: 'review_rejection',
    application_id: applicationId,
  });
  return state(res, 'Failed to start this');
}

/** Let the app start an agent itself when no session is open, or not. */
export async function setAutoStart(on: boolean): Promise<AgentState> {
  const res = await apiPut('/agent', { auto_start: on });
  return state(res, 'Failed to save this setting');
}
