import type { AgentRun } from './agent';
import { apiFetch, apiPost, apiPatch, apiPut, apiDelete } from './client';

// The seven stable Kanban columns (keys are decoupled from i18n labels).
export type ApplicationStatus =
  | 'saved'
  | 'applied'
  | 'no_response'
  | 'response'
  | 'interview'
  | 'accepted'
  | 'rejected';

export const APPLICATION_STATUS_ORDER: ApplicationStatus[] = [
  'saved',
  'applied',
  'no_response',
  'response',
  'interview',
  'accepted',
  'rejected',
];

export interface Application {
  application_id: string;
  job_id: string;
  resume_id: string;
  master_resume_id: string | null;
  status: ApplicationStatus;
  company: string | null;
  role: string | null;
  applied_at: string | null;
  notes: string | null;
  /** Where a rejection happened; set when the card moves to Rejected. */
  rejection_stage?: RejectionStage | null;
  /** What the employer said. */
  rejection_reason?: string | null;
  /** What to change next time. */
  lessons?: string | null;
  position: number;
  created_at: string;
  updated_at: string;
}

/** resume: no person answered. screen: after a recruiter's first contact. */
export type RejectionStage = 'resume' | 'screen' | 'interview' | 'offer';
export const REJECTION_STAGES: RejectionStage[] = ['resume', 'screen', 'interview', 'offer'];

/** What a pasted reply was read as. */
export type ReplySignal = 'rejection' | 'offer' | 'interview' | 'response' | 'received';

/** One entry in a card's timeline: a note, a pasted reply or a move. */
export interface ApplicationEvent {
  event_id: string;
  application_id: string;
  kind: 'note' | 'reply' | 'status';
  body: string;
  from_status: ApplicationStatus | null;
  to_status: ApplicationStatus | null;
  signal: ReplySignal | null;
  evidence: string | null;
  created_at: string;
}

/** What adding a timeline entry did to the card. */
export interface ApplicationEventResult {
  event: ApplicationEvent;
  application: Application;
  moved: boolean;
  previous_status: ApplicationStatus | null;
  signal: ReplySignal | null;
  /** A column the reply points to but was not sure enough to move to. */
  suggested_status: ApplicationStatus | null;
  evidence: string | null;
}

/** The posting behind a card. */
export interface ApplicationJob {
  job_id: string;
  content: string;
  country: string | null;
  country_code: string | null;
  location: string | null;
  source_url: string | null;
  language: string | null;
  language_name: string | null;
  /** The posting in English, when it was written in another language. */
  translation: string | null;
  has_keywords: boolean;
}

export interface FitTerm {
  keyword: string;
  kind: 'required' | 'preferred' | 'other';
  /** Judged fit only: the words of the master CV that show it. */
  evidence?: string | null;
  /** Judged fit only: why it counts, or what is missing. */
  note?: string | null;
}

/** The master CV against one job. */
export interface FitReport {
  available: boolean;
  /**
   * True when the user's agent judged each requirement against the master CV.
   * False for the plain word match, which only finds the posting's exact words.
   */
  judged?: boolean;
  judged_at?: string | null;
  match_percentage: number | null;
  required_percentage: number | null;
  band: 'strong' | 'good' | 'stretch' | null;
  title_match: number | null;
  strong: FitTerm[];
  /** Judged fit only: requirements the CV shows in part. */
  partly?: FitTerm[];
  gaps: FitTerm[];
  total: number;
}

export interface InterviewPrepQuestion {
  question: string;
  focus_area?: string | null;
  /** An answer the user could give aloud, written from their master CV. */
  answer?: string | null;
  suggested_answer_points: string[];
}

/** One thing read about the employer, with the page it was read on. */
export interface InterviewPrepResearch {
  note: string;
  /** The page's address. Written by an agent: link it only when it is http(s). */
  source?: string | null;
}

export interface InterviewPrep {
  role_fit_analysis: string[];
  resume_questions: InterviewPrepQuestion[];
  project_follow_ups: InterviewPrepQuestion[];
  skill_gaps: { skill: string; why_it_matters: string; preparation_suggestion: string }[];
  talking_points: string[];
  /** What an agent that can search read about the employer. */
  company_research?: InterviewPrepResearch[];
  /** What the user can ask the interviewer. */
  questions_to_ask?: string[];
}

export interface ApplicationDetail extends Application {
  job_content: string | null;
  // The applied/tailored resume record (null when it has been deleted).
  resume: Record<string, unknown> | null;
  job: ApplicationJob | null;
  /** False while the job is only saved and no resume was written for it. */
  has_resume: boolean;
  resume_title: string | null;
  cover_letter: string | null;
  interview_prep: InterviewPrep | null;
  score: number | null;
  answers: { total: number; ready: number; draft: number; needs_input: number };
  events: ApplicationEvent[];
  fit: FitReport;
  /** The last time this application was handed to the user's agent, if ever. */
  agent_run?: AgentRun | null;
  /** The last time its rejection was handed to the agent to review, if ever. */
  rejection_run?: AgentRun | null;
}

/** A job posting read from a web page; nothing is stored until it is saved. */
export interface FetchedPosting {
  url: string;
  content: string;
  role: string | null;
  company: string | null;
  location: string | null;
  country: string | null;
  language: string | null;
  source: 'structured' | 'page';
}

/** What the applications so far say about the search. */
export interface Insights {
  total: number;
  by_status: Partial<Record<ApplicationStatus, number>>;
  sent: number;
  replies: number;
  reply_rate: number | null;
  interviews: number;
  offers: number;
  rejections: number;
  rejections_by_stage: Partial<Record<RejectionStage, number>>;
  /** The stage most rejections happen at, once there are at least two. */
  focus: RejectionStage | null;
  waiting: { application_id: string; company: string | null; role: string | null; days: number }[];
  top_gaps: { keyword: string; count: number }[];
  lessons: {
    application_id: string;
    company: string | null;
    role: string | null;
    rejection_stage: RejectionStage | null;
    lessons: string;
  }[];
}

export type ApplicationColumns = Record<ApplicationStatus, Application[]>;

export interface ApplicationListResponse {
  columns: ApplicationColumns;
}

export interface ManualApplicationCreate {
  /** The resume the card holds; the default master CV when left out. */
  resume_id?: string;
  job_description: string;
  company?: string;
  role?: string;
  status?: ApplicationStatus;
  notes?: string;
  /** The country the user is applying in. */
  country?: string;
  location?: string;
  /** The posting's web address, when the job was read from a link. */
  source_url?: string;
}

export interface ApplicationUpdate {
  status?: ApplicationStatus;
  position?: number;
  notes?: string;
  company?: string;
  role?: string;
  applied_at?: string;
  rejection_stage?: RejectionStage | null;
  rejection_reason?: string | null;
  lessons?: string | null;
}

export interface ApplicationActionResponse {
  message: string;
  affected: number;
}

// FastAPI returns `detail` as a string for HTTPException but as an array of
// `{ msg, loc, ... }` objects for validation errors — coerce both to a string
// so error messages never render as "[object Object]".
function extractDetail(data: unknown): string | null {
  if (!data || typeof data !== 'object') return null;
  const detail = (data as { detail?: unknown }).detail;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .map((d) =>
        d && typeof d === 'object' && 'msg' in d ? String((d as { msg: unknown }).msg) : null
      )
      .filter((m): m is string => Boolean(m));
    if (messages.length > 0) return messages.join('; ');
  }
  // A dict detail (e.g. HTTPException(detail={...})) — stringify so it reads as
  // something rather than "[object Object]".
  if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
    try {
      return JSON.stringify(detail);
    } catch {
      return null;
    }
  }
  return null;
}

async function asJson<T>(res: Response, fallback: string): Promise<T> {
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(extractDetail(data) || `${fallback} (status ${res.status}).`);
  }
  return res.json() as Promise<T>;
}

// List all applications grouped by status column.
export async function listApplications(): Promise<ApplicationListResponse> {
  const res = await apiFetch('/applications', { credentials: 'include' });
  return asJson<ApplicationListResponse>(res, 'Failed to load applications');
}

// Manually add a card from a pasted job description.
export async function createApplication(payload: ManualApplicationCreate): Promise<Application> {
  const res = await apiPost('/applications', payload);
  return asJson<Application>(res, 'Failed to create application');
}

// Fetch a card with its embedded JD + applied resume (for the modal).
export async function getApplicationDetail(id: string): Promise<ApplicationDetail> {
  const res = await apiFetch(`/applications/${id}`, { credentials: 'include' });
  return asJson<ApplicationDetail>(res, 'Failed to load application');
}

// Update one card (status/position/notes/company/role/applied_at).
export async function updateApplication(
  id: string,
  payload: ApplicationUpdate
): Promise<Application> {
  const res = await apiPatch(`/applications/${id}`, payload);
  return asJson<Application>(res, 'Failed to update application');
}

// Draft a follow-up email from the card's job, resume and applied date (not saved).
export async function draftFollowUp(id: string): Promise<string> {
  const res = await apiPost(`/applications/${id}/follow-up`, {});
  const data = await asJson<{ content: string }>(res, 'Failed to draft a follow-up email');
  return data.content;
}

// Move many cards to one column.
export async function bulkUpdateStatus(
  applicationIds: string[],
  status: ApplicationStatus
): Promise<ApplicationActionResponse> {
  const res = await apiPatch('/applications/bulk', {
    application_ids: applicationIds,
    status,
  });
  return asJson<ApplicationActionResponse>(res, 'Failed to move applications');
}

// Delete one card.
export async function deleteApplication(id: string): Promise<void> {
  const res = await apiDelete(`/applications/${id}`);
  await asJson<ApplicationActionResponse>(res, 'Failed to delete application');
}

// Delete many cards.
export async function bulkDeleteApplications(
  applicationIds: string[]
): Promise<ApplicationActionResponse> {
  const res = await apiPost('/applications/bulk-delete', { application_ids: applicationIds });
  return asJson<ApplicationActionResponse>(res, 'Failed to delete applications');
}

// Add a note, or paste a reply from the employer: a clear reply moves the card.
export async function addApplicationEvent(
  id: string,
  body: string,
  kind: 'auto' | 'note' | 'reply' = 'auto'
): Promise<ApplicationEventResult> {
  const res = await apiPost(`/applications/${id}/events`, { body, kind });
  return asJson<ApplicationEventResult>(res, 'Failed to save this entry');
}

// Remove one entry from a card's timeline.
export async function deleteApplicationEvent(id: string, eventId: string): Promise<void> {
  const res = await apiDelete(`/applications/${id}/events/${eventId}`);
  await asJson<ApplicationActionResponse>(res, 'Failed to delete this entry');
}

// Store the posting's English version (typed or pasted by the user).
export async function saveJobTranslation(
  id: string,
  translation: string
): Promise<ApplicationDetail> {
  const res = await apiPut(`/applications/${id}/translation`, { translation });
  return asJson<ApplicationDetail>(res, 'Failed to save the translation');
}

// Translate the posting with the configured model (not available in agent mode).
export async function translateJob(id: string): Promise<ApplicationDetail> {
  const res = await apiPost(`/applications/${id}/translate`, {});
  return asJson<ApplicationDetail>(res, 'Failed to translate the posting');
}

// Extract the posting's requirements with the configured model, for the fit report.
export async function analyseJob(id: string): Promise<ApplicationDetail> {
  const res = await apiPost(`/applications/${id}/analyse`, {});
  return asJson<ApplicationDetail>(res, 'Failed to analyse the posting');
}

// Read a job posting from its public web page.
export async function fetchJobPosting(url: string): Promise<FetchedPosting> {
  const res = await apiPost('/jobs/fetch', { url });
  return asJson<FetchedPosting>(res, 'Failed to read that page');
}

// Reply rate, where rejections happen and requirements the CV keeps missing.
export async function fetchInsights(): Promise<Insights> {
  const res = await apiFetch('/insights', { credentials: 'include' });
  return asJson<Insights>(res, 'Failed to load insights');
}
