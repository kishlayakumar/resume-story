import type { AgentRun } from './agent';
import { apiDelete, apiFetch, apiPatch, apiPost, parseErrorDetail } from './client';
import type { ApplicationStatus } from './tracker';

/** `ready`: paste it. `draft`: written for you to check. `needs_input`: only you know it. */
export type AnswerStatus = 'ready' | 'draft' | 'needs_input';

export interface Answer {
  answer_id: string;
  /** The tailored resume this answer belongs to; null for a reusable answer. */
  resume_id: string | null;
  /** Stable name of a standard question, used to translate it; null for the user's own. */
  key: string | null;
  question: string;
  answer: string;
  status: AnswerStatus;
  position: number;
  updated_at: string;
  /** True when the text shown is the master CV's answer to this fact about the user. */
  from_master?: boolean;
}

/** A fact about the user that holds for every job, kept in the master CV. */
export interface AboutYouFact {
  key: string;
  question: string;
  answer: string;
}

export interface AnswerList {
  resume_id: string | null;
  items: Answer[];
  /** For an application: the master CV's facts that its own list does not ask for. */
  about_you?: AboutYouFact[];
  /** The last time this list's empty answers were handed to the agent to write. */
  agent_run?: AgentRun | null;
}

/**
 * The wording a new application's standard questions are stored with. A row that still
 * has it is translated by its key; a row the user or the agent reworded is shown as written.
 */
export const JOB_QUESTION_TEXT: Record<string, string> = {
  salary_expectation: 'What are your salary expectations for this role?',
  work_authorization:
    'Do you have the right to work in the country of this job, or do you need visa sponsorship?',
  why_role: 'Why do you want this role, at this company?',
  why_fit: 'Why are you a good fit for this role?',
  why_country: 'Why do you want to move to the country of this job?',
};

export interface AnswerCounts {
  total: number;
  ready: number;
  draft: number;
  needs_input: number;
}

/** One application on the home page: its job, its resume and its answers. */
export interface OverviewApplication {
  /** The tailored resume; null while the job is saved and no resume is written. */
  resume_id: string | null;
  title: string | null;
  processing_status: string | null;
  created_at: string | null;
  updated_at: string | null;
  job_id: string | null;
  company: string | null;
  role: string | null;
  country: string | null;
  /** ISO 3166-1 alpha-2 code when the country is one on file. */
  country_code: string | null;
  location: string | null;
  /** ISO 639-1 code of the posting's language, when it could be told. */
  language?: string | null;
  application_id: string | null;
  status: ApplicationStatus | null;
  score: number | null;
  answers: AnswerCounts;
}

export interface Overview {
  max_master_resumes: number;
  faq: AnswerCounts;
  applications: OverviewApplication[];
}

/** What a recruiter in one country expects from a resume and from pay answers. */
export interface CountryGuide {
  code: string;
  name: string;
  known: boolean;
  document_name: string;
  page_size: 'A4' | 'LETTER';
  max_pages: number;
  photo: 'leave_out' | 'optional' | 'expected';
  personal_details: string;
  language: string;
  salary: string;
  currency: string;
  work_authorization: string;
  notes: string[];
}

async function asJson<T>(res: Response, fallback: string): Promise<T> {
  if (!res.ok) {
    const detail = parseErrorDetail(await res.text().catch(() => ''));
    throw new Error(detail || `${fallback} (status ${res.status}).`);
  }
  return res.json() as Promise<T>;
}

/** Answers of one application, or the reusable ones when `resumeId` is omitted. */
export async function fetchAnswers(resumeId?: string | null): Promise<AnswerList> {
  const query = resumeId ? `?resume_id=${encodeURIComponent(resumeId)}` : '';
  return asJson<AnswerList>(await apiFetch(`/answers${query}`), 'Failed to load answers');
}

export async function createAnswer(question: string, resumeId?: string | null): Promise<Answer> {
  return asJson<Answer>(
    await apiPost('/answers', { question, resume_id: resumeId ?? null }),
    'Failed to add the question'
  );
}

/** Saving text marks the answer ready on the server unless `status` says otherwise. */
export async function updateAnswer(
  answerId: string,
  changes: { answer?: string; question?: string; status?: AnswerStatus }
): Promise<Answer> {
  return asJson<Answer>(
    await apiPatch(`/answers/${encodeURIComponent(answerId)}`, changes),
    'Failed to save the answer'
  );
}

export async function deleteAnswer(answerId: string): Promise<void> {
  const res = await apiDelete(`/answers/${encodeURIComponent(answerId)}`);
  if (!res.ok) throw new Error(`Failed to delete the answer (status ${res.status}).`);
}

export async function fetchOverview(): Promise<Overview> {
  return asJson<Overview>(await apiFetch('/overview'), 'Failed to load your applications');
}

export async function fetchCountries(): Promise<CountryGuide[]> {
  const data = await asJson<{ countries: CountryGuide[] }>(
    await apiFetch('/countries'),
    'Failed to load countries'
  );
  return data.countries;
}

/** The guide whose name or code matches what the user typed, ignoring case. */
export function matchCountry(countries: CountryGuide[], text: string): CountryGuide | null {
  const wanted = text.trim().toLowerCase();
  if (!wanted) return null;
  return (
    countries.find(
      (country) => country.name.toLowerCase() === wanted || country.code.toLowerCase() === wanted
    ) ?? null
  );
}
