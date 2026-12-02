import { apiFetch } from './client';
import { toPageFitSettings } from './resume';
import { type TemplateSettings } from '@/lib/types/template-settings';

/** Which layout fits a resume best, and how long it may be. */
export interface LayoutAdvice {
  /** The layout that fits best for this resume's job and country. */
  template: string;
  /** The layouts on offer, best fit first. */
  offered: string[];
  /** Written for a job, so the page limit applies. A master CV has none. */
  tailored: boolean;
  max_pages: number | null;
  country: string | null;
  country_code: string | null;
  page_size: 'A4' | 'LETTER' | null;
  photo: 'leave_out' | 'optional' | 'expected' | null;
}

export async function fetchLayoutAdvice(resumeId: string): Promise<LayoutAdvice> {
  const res = await apiFetch(`/resumes/${encodeURIComponent(resumeId)}/layout`);
  if (!res.ok) {
    throw new Error(`Failed to load the layout advice (status ${res.status})`);
  }
  return res.json();
}

/** How long a resume is with one formatting, measured on its real PDF. */
export interface ResumePages {
  page_count: number;
  /** How far down each page the text reaches, 0 to 1. */
  page_fills: (number | null)[];
}

/**
 * Counts the pages of the saved resume with this formatting, on the real PDF. The
 * builder's preview paginates in the browser and can count a page more than the PDF
 * has, so a page limit is judged with this, not with the preview.
 */
export async function measureResumePages(
  resumeId: string,
  settings: TemplateSettings,
  locale?: string
): Promise<ResumePages> {
  const res = await apiFetch(`/resumes/${encodeURIComponent(resumeId)}/pages`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(toPageFitSettings(settings, locale)),
  });
  if (!res.ok) {
    throw new Error(`Failed to measure the resume (status ${res.status})`);
  }
  return res.json();
}
