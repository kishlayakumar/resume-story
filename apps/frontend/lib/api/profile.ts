import { apiDelete, apiFetch, apiPatch, apiPost, parseErrorDetail } from './client';

/** What a source document in the career file is. */
export type DocumentKind = 'resume' | 'cover_letter' | 'job_description' | 'notes';
export const DOCUMENT_KINDS: DocumentKind[] = [
  'resume',
  'cover_letter',
  'job_description',
  'notes',
];

/** open: waiting for you. answered: not yet in the master CV. merged: written into it. */
export type QuestionStatus = 'open' | 'answered' | 'merged' | 'skipped';

export interface ProfileDocument {
  document_id: string;
  kind: DocumentKind;
  title: string;
  filename: string | null;
  characters: number;
  excerpt: string;
  created_at: string;
}

export interface ProfileQuestion {
  question_id: string;
  /** Stable name of a standard fact about the user ("notice_period"); null otherwise. */
  key?: string | null;
  topic: string;
  question: string;
  /** The resume line the answer completes, with a blank for the missing fact. */
  purpose?: string;
  answer: string;
  status: QuestionStatus;
  /**
   * Who asked: the agent, a missing requirement of a job, you, the app (a fact every
   * recruiter asks for), or `document` when the answer was read from the master CV document.
   */
  source: 'agent' | 'gap' | 'user' | 'standard' | 'document';
  job_id: string | null;
  position: number;
  updated_at: string;
}

export interface ProfileCounts {
  documents: number;
  questions: number;
  open: number;
  answered: number;
  merged: number;
}

/** The master CV, without its text. */
export interface MasterCvSummary {
  resume_id: string;
  title: string;
  filename: string | null;
  characters: number;
  updated_at: string | null;
  /** False for a master CV built in the app that has no document yet. */
  has_document: boolean;
  /** True once the document was read into the structured copy resumes are cut from. */
  has_base: boolean;
}

/** The master CV with its document as Markdown, as the page shows and downloads it. */
export interface MasterCv extends MasterCvSummary {
  content: string;
}

export interface MasterCvUploadResult {
  master: MasterCvSummary;
  /** True when an earlier document was replaced (it is kept as a source document). */
  replaced: boolean;
  /** Open questions the document lists that were added to the pending ones. */
  questions_added: number;
  /** True when the document was handed to the user's agent to read, with nothing to copy. */
  review_started?: boolean;
}

/** File types a master CV can be uploaded as. */
export const MASTER_CV_FILE_TYPES = '.pdf,.docx,.md,.markdown,.txt';

/** The master CV and what feeds it: source documents and questions. */
export interface Profile {
  master: MasterCvSummary | null;
  documents: ProfileDocument[];
  questions: ProfileQuestion[];
  counts: ProfileCounts;
}

export interface UploadResult {
  added: ProfileDocument[];
  failed: { filename: string; reason: string }[];
}

async function json<T>(res: Response, fallback: string): Promise<T> {
  if (!res.ok) {
    const detail = parseErrorDetail(await res.text().catch(() => ''));
    throw new Error(detail || `${fallback} (status ${res.status}).`);
  }
  return res.json() as Promise<T>;
}

async function done(res: Response, fallback: string): Promise<void> {
  if (!res.ok) {
    const detail = parseErrorDetail(await res.text().catch(() => ''));
    throw new Error(detail || `${fallback} (status ${res.status}).`);
  }
}

export async function fetchProfile(): Promise<Profile> {
  const res = await apiFetch('/profile', { credentials: 'include' });
  return json<Profile>(res, 'Failed to load your career file');
}

/** The master CV with its text, or null when none has been uploaded or built yet. */
export async function fetchMasterCv(): Promise<MasterCv | null> {
  const res = await apiFetch('/profile/master', { credentials: 'include' });
  if (res.status === 404) return null;
  return json<MasterCv>(res, 'Failed to load your master CV');
}

/** The master CV document as a PDF: the plain document, with no resume design. */
export async function downloadMasterCvPdf(): Promise<Blob> {
  const res = await apiFetch('/profile/master/pdf', { credentials: 'include' });
  if (!res.ok) {
    const detail = parseErrorDetail(await res.text().catch(() => ''));
    throw new Error(detail || `Failed to download your master CV (status ${res.status}).`);
  }
  return res.blob();
}

/** Upload the master CV. A later upload replaces the document and keeps the earlier text. */
export async function uploadMasterCv(file: File): Promise<MasterCvUploadResult> {
  const form = new FormData();
  form.append('file', file);
  const res = await apiFetch('/profile/master', { method: 'POST', body: form });
  return json<MasterCvUploadResult>(res, 'Failed to upload your master CV');
}

/** Upload several files at once; a file that cannot be read is reported, not fatal. */
export async function uploadProfileDocuments(
  files: File[],
  kind: DocumentKind
): Promise<UploadResult> {
  const form = new FormData();
  for (const file of files) form.append('files', file);
  form.append('kind', kind);
  const res = await apiFetch('/profile/documents', { method: 'POST', body: form });
  return json<UploadResult>(res, 'Failed to upload');
}

/** Add a source pasted as text: notes, a story, a posting. */
export async function addProfileText(
  kind: DocumentKind,
  content: string,
  title = ''
): Promise<ProfileDocument> {
  const res = await apiPost('/profile/documents/text', { kind, content, title });
  return json<ProfileDocument>(res, 'Failed to save this text');
}

export async function deleteProfileDocument(id: string): Promise<void> {
  await done(await apiDelete(`/profile/documents/${id}`), 'Failed to remove the document');
}

/** Put experience on file, as a question with its answer. */
export async function addProfileQuestion(payload: {
  question: string;
  answer?: string;
  topic?: string;
  source?: 'gap' | 'user';
  job_id?: string;
}): Promise<ProfileQuestion> {
  const res = await apiPost('/profile/questions', payload);
  return json<ProfileQuestion>(res, 'Failed to save this');
}

export async function updateProfileQuestion(
  id: string,
  payload: { answer?: string; status?: QuestionStatus }
): Promise<ProfileQuestion> {
  const res = await apiPatch(`/profile/questions/${id}`, payload);
  return json<ProfileQuestion>(res, 'Failed to save this');
}

export async function deleteProfileQuestion(id: string): Promise<void> {
  await done(await apiDelete(`/profile/questions/${id}`), 'Failed to remove the question');
}
