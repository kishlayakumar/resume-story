import type { ApplicationDetail, FitReport } from '@/lib/api/tracker';

export const NO_FIT: FitReport = {
  available: false,
  match_percentage: null,
  required_percentage: null,
  band: null,
  title_match: null,
  strong: [],
  gaps: [],
  total: 0,
};

/** The fields a card's page adds to the card, in their empty state. */
export const DETAIL_EXTRAS: Pick<
  ApplicationDetail,
  | 'job'
  | 'has_resume'
  | 'resume_title'
  | 'cover_letter'
  | 'interview_prep'
  | 'score'
  | 'answers'
  | 'events'
  | 'fit'
> = {
  job: null,
  has_resume: true,
  resume_title: null,
  cover_letter: null,
  interview_prep: null,
  score: null,
  answers: { total: 0, ready: 0, draft: 0, needs_input: 0 },
  events: [],
  fit: NO_FIT,
};
