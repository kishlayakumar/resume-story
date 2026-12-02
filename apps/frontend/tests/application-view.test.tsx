import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { ApplicationView } from '@/components/application/application-view';
import { SectionNav } from '@/components/common/section-nav';
import type { AgentRun, AgentState } from '@/lib/api/agent';
import type { ProfileQuestion } from '@/lib/api/profile';
import type { ApplicationDetail, ApplicationEvent, FitReport } from '@/lib/api/tracker';
import { DETAIL_EXTRAS } from './helpers/application-detail';

const api = vi.hoisted(() => ({
  detail: vi.fn(),
  update: vi.fn(),
  addEvent: vi.fn(),
  deleteEvent: vi.fn(),
  analyse: vi.fn(),
  translate: vi.fn(),
  profile: vi.fn(),
  addQuestion: vi.fn(),
  agentState: vi.fn(),
  startRun: vi.fn(),
  startReview: vi.fn(),
  agentMode: true,
}));

vi.mock('@/lib/i18n', () => ({
  useTranslations: () => ({
    t: (key: string, params?: Record<string, string | number>) =>
      params ? `${key} ${JSON.stringify(params)}` : key,
    locale: 'en',
  }),
}));
vi.mock('@/lib/context/status-cache', () => ({
  useStatusCache: () => ({ status: { agent_mode: api.agentMode }, isLoading: false }),
}));
vi.mock('@/lib/api/tracker', async (original) => ({
  ...(await original<typeof import('@/lib/api/tracker')>()),
  getApplicationDetail: (...args: unknown[]) => api.detail(...args),
  updateApplication: (...args: unknown[]) => api.update(...args),
  addApplicationEvent: (...args: unknown[]) => api.addEvent(...args),
  deleteApplicationEvent: (...args: unknown[]) => api.deleteEvent(...args),
  analyseJob: (...args: unknown[]) => api.analyse(...args),
  translateJob: (...args: unknown[]) => api.translate(...args),
}));
vi.mock('@/lib/api/agent', () => ({
  fetchAgentState: (...args: unknown[]) => api.agentState(...args),
  startApplicationRun: (...args: unknown[]) => api.startRun(...args),
  startRejectionReview: (...args: unknown[]) => api.startReview(...args),
}));
vi.mock('@/lib/api/profile', () => ({
  fetchProfile: (...args: unknown[]) => api.profile(...args),
  addProfileQuestion: (...args: unknown[]) => api.addQuestion(...args),
}));

const FIT: FitReport = {
  available: true,
  match_percentage: 66.7,
  required_percentage: 50,
  band: 'good',
  title_match: 80,
  strong: [
    { keyword: 'Python', kind: 'required' },
    { keyword: 'Kubernetes', kind: 'other' },
  ],
  gaps: [
    { keyword: 'Go', kind: 'required' },
    { keyword: 'Rust', kind: 'preferred' },
  ],
  total: 4,
};

/** The same posting, judged by the agent: two shown, one in part, one missing. */
const JUDGED_FIT: FitReport = {
  available: true,
  judged: true,
  judged_at: '2026-01-02T10:05:00Z',
  match_percentage: 62.5,
  required_percentage: 50,
  band: 'good',
  title_match: 80,
  strong: [
    {
      keyword: 'Infrastructure-as-code',
      kind: 'required',
      evidence: 'Ran Terraform modules for three data centres on AWS and Azure',
      note: 'Terraform is infrastructure-as-code.',
    },
    {
      keyword: 'Managing vendors',
      kind: 'preferred',
      evidence: 'Renegotiated the hosting contract',
    },
  ],
  partly: [
    {
      keyword: 'Hybrid cloud',
      kind: 'required',
      evidence: 'three data centres on AWS and Azure',
      note: 'Two public clouds, no private one.',
    },
  ],
  gaps: [{ keyword: 'Private cloud on VMware', kind: 'required' }],
  total: 4,
};

const detailOf = (overrides: Partial<ApplicationDetail> = {}): ApplicationDetail => ({
  ...DETAIL_EXTRAS,
  application_id: 'a1',
  job_id: 'j1',
  resume_id: 'm1',
  master_resume_id: 'm1',
  status: 'saved',
  company: 'Acme',
  role: 'Platform Engineer',
  applied_at: null,
  notes: null,
  rejection_stage: null,
  rejection_reason: null,
  lessons: null,
  position: 0,
  created_at: '2026-01-02T10:00:00Z',
  updated_at: '2026-01-02T10:00:00Z',
  job_content: 'Wir suchen eine Person.',
  resume: null,
  has_resume: false,
  job: {
    job_id: 'j1',
    content: 'Wir suchen eine Person.',
    country: 'Germany',
    country_code: 'DE',
    location: 'Berlin',
    source_url: 'https://jobs.example.com/1',
    language: 'de',
    language_name: 'German',
    translation: null,
    has_keywords: false,
  },
  ...overrides,
});

const withJob = (job: Partial<NonNullable<ApplicationDetail['job']>>) => ({
  ...detailOf().job!,
  ...job,
});

const question = (overrides: Partial<ProfileQuestion>): ProfileQuestion => ({
  question_id: 'q1',
  topic: 'Go',
  question: 'Your experience with Go',
  answer: 'Two services in production.',
  status: 'answered',
  source: 'gap',
  job_id: 'j1',
  position: 0,
  updated_at: '2026-01-03',
  ...overrides,
});

const event = (overrides: Partial<ApplicationEvent>): ApplicationEvent => ({
  event_id: 'e1',
  application_id: 'a1',
  kind: 'note',
  body: '',
  from_status: null,
  to_status: null,
  signal: null,
  evidence: null,
  created_at: '2026-01-03T09:00:00Z',
  ...overrides,
});

const AGENT: AgentState = { listening: false, available: false, auto_start: true, run: null };

const runOf = (overrides: Partial<AgentRun> = {}): AgentRun => ({
  run_id: 'r1',
  task: 'prepare_application',
  subject_id: 'a1',
  status: 'running',
  worker: 'session',
  created_at: '2026-01-02T10:00:00Z',
  started_at: '2026-01-02T10:00:05Z',
  finished_at: null,
  summary: null,
  error: null,
  cost_usd: null,
  ...overrides,
});

/** A hand-over of this application's rejection, in the state a test needs. */
const reviewRun = (overrides: Partial<AgentRun>): AgentRun => ({
  run_id: 'review-1',
  task: 'review_rejection',
  subject_id: 'a1',
  status: 'queued',
  worker: null,
  created_at: '2026-12-01T10:00:00Z',
  started_at: null,
  finished_at: null,
  summary: null,
  error: null,
  cost_usd: null,
  ...overrides,
});

const show = async (detail: ApplicationDetail) => {
  api.detail.mockResolvedValue(detail);
  render(<ApplicationView applicationId="a1" />);
  await screen.findByRole('heading', { level: 1, name: 'Platform Engineer' });
};

beforeEach(() => {
  vi.clearAllMocks();
  api.agentMode = true;
  window.localStorage.clear();
  api.agentState.mockResolvedValue(AGENT);
  api.startRun.mockResolvedValue(AGENT);
  api.startReview.mockResolvedValue(AGENT);
  api.profile.mockResolvedValue({ documents: [], questions: [], counts: {} });
  api.update.mockResolvedValue({});
});

describe('the next step', () => {
  it('hands a posting that was never handed over to the agent, with no prompt to copy', async () => {
    await show(detailOf());
    const next = screen.getByRole('region', { name: 'applicationPage.next.prepare.title' });
    // The page that comes back says the agent has it.
    api.detail.mockResolvedValue(
      detailOf({ agent_run: runOf({ status: 'queued', worker: null }) })
    );
    fireEvent.click(within(next).getByRole('button', { name: 'agentRun.application.start' }));
    await waitFor(() => expect(api.startRun).toHaveBeenCalledWith('a1'));
    expect(await screen.findByText('agentRun.queued.title')).toBeInTheDocument();
    // Nothing is copied or pasted: no prompt box opens.
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(api.analyse).not.toHaveBeenCalled();
  });

  it("reads the posting with the app's own model when there is no agent", async () => {
    api.agentMode = false;
    api.analyse.mockResolvedValue(detailOf({ fit: FIT, job: withJob({ has_keywords: true }) }));
    await show(detailOf());
    const next = screen.getByRole('region', { name: 'applicationPage.next.read.title' });
    fireEvent.click(within(next).getByRole('button', { name: 'applicationPage.analyse' }));
    expect(api.analyse).toHaveBeenCalledWith('a1');
    // The fit arrives with the answer, and the step moves on.
    expect(await screen.findByText('67%')).toBeInTheDocument();
    expect(
      screen.getByRole('region', { name: 'applicationPage.next.make.title' })
    ).toBeInTheDocument();
  });

  it('still offers the agent once the fit is known and nothing is written', async () => {
    await show(detailOf({ fit: FIT, job: withJob({ has_keywords: true }) }));
    const next = screen.getByRole('region', { name: 'applicationPage.next.prepare.title' });
    expect(
      within(next).getByRole('button', { name: 'agentRun.application.start' })
    ).toBeInTheDocument();
    // Nothing is copied or pasted: no prompt box opens.
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.queryByRole('link', { name: 'applicationPage.tailorHere' })).toBeNull();
  });

  it('sends a user without an agent to the tailoring page with this job', async () => {
    api.agentMode = false;
    await show(detailOf({ fit: FIT, job: withJob({ has_keywords: true }) }));
    expect(screen.getByRole('link', { name: 'applicationPage.tailorHere' })).toHaveAttribute(
      'href',
      '/tailor?application=a1'
    );
  });

  it.each([
    ['applied', 'wait'],
    ['no_response', 'wait'],
    ['response', 'reply'],
    ['interview', 'interview'],
    ['accepted', 'offer'],
    ['saved', 'send'],
  ] as const)('with a resume in %s the step is %s', async (status, step) => {
    await show(detailOf({ status, has_resume: true, resume_id: 't1' }));
    expect(
      screen.getByRole('region', { name: `applicationPage.next.${step}.title` })
    ).toBeInTheDocument();
  });

  it('a written application still in Saved is marked sent with one click', async () => {
    await show(detailOf({ has_resume: true, resume_id: 't1' }));
    fireEvent.click(screen.getByRole('button', { name: 'applicationPage.markApplied' }));
    await waitFor(() => expect(api.update).toHaveBeenCalledWith('a1', { status: 'applied' }));
  });
});

describe('the fit', () => {
  it('shows the share covered, the strong points and the gaps, required first', async () => {
    await show(detailOf({ fit: FIT, job: withJob({ has_keywords: true }) }));
    const fit = screen.getByRole('region', { name: 'fit.title' });
    expect(within(fit).getByText('67%')).toBeInTheDocument();
    expect(within(fit).getByText('fit.bands.good')).toBeInTheDocument();
    expect(
      within(fit).getByText('fit.covered {"covered":2,"total":4}', { exact: false })
    ).toBeInTheDocument();
    expect(within(fit).getByText('Python')).toBeInTheDocument();
    const gaps = within(fit).getAllByRole('button', { name: 'fit.haveThis' });
    expect(gaps).toHaveLength(2);
    expect(within(fit).getByText('fit.kinds.required')).toBeInTheDocument();
    expect(within(fit).getByText('fit.kinds.preferred')).toBeInTheDocument();
  });

  it('puts experience for a gap on file, tied to this job', async () => {
    api.addQuestion.mockResolvedValue({});
    await show(detailOf({ fit: FIT, job: withJob({ has_keywords: true }) }));
    fireEvent.click(screen.getAllByRole('button', { name: 'fit.haveThis' })[0]);
    const box = screen.getByLabelText('fit.describeLabel {"keyword":"Go"}');
    expect(screen.getByRole('button', { name: 'fit.save' })).toBeDisabled();
    fireEvent.change(box, { target: { value: '  Two services in production.  ' } });
    fireEvent.click(screen.getByRole('button', { name: 'fit.save' }));
    await waitFor(() =>
      expect(api.addQuestion).toHaveBeenCalledWith({
        topic: 'Go',
        question: 'fit.gapQuestion {"keyword":"Go"}',
        answer: 'Two services in production.',
        source: 'gap',
        job_id: 'j1',
      })
    );
  });

  it('marks a gap the user already described, and only for this job', async () => {
    api.profile.mockResolvedValue({
      documents: [],
      counts: {},
      questions: [
        question({}),
        question({ question_id: 'q2', topic: 'Rust', job_id: 'another-job', answer: 'Elsewhere.' }),
      ],
    });
    await show(detailOf({ fit: FIT, job: withJob({ has_keywords: true }) }));
    expect(await screen.findByText('fit.onFile')).toBeInTheDocument();
    expect(screen.getByText('Two services in production.')).toBeInTheDocument();
    expect(screen.queryByText('Elsewhere.')).toBeNull();
    // Rust is still open to describe; Go no longer is.
    expect(screen.getAllByRole('button', { name: 'fit.haveThis' })).toHaveLength(1);
    expect(screen.getByText('fit.addedNote {"count":1}')).toBeInTheDocument();
  });

  it('folds a long list of gaps and opens it on request', async () => {
    const many = Array.from({ length: 11 }, (_, index) => ({
      keyword: `Skill ${index}`,
      kind: 'other' as const,
    }));
    await show(
      detailOf({ fit: { ...FIT, gaps: many, total: 13 }, job: withJob({ has_keywords: true }) })
    );
    expect(screen.getAllByRole('button', { name: 'fit.haveThis' })).toHaveLength(8);
    fireEvent.click(screen.getByRole('button', { name: 'fit.showAll {"count":11}' }));
    expect(screen.getAllByRole('button', { name: 'fit.haveThis' })).toHaveLength(11);
    expect(screen.queryByRole('button', { name: /fit\.showAll/ })).toBeNull();
  });

  it("keeps the resume's keyword check out of the fit: one number, one meaning", async () => {
    await show(
      detailOf({
        fit: FIT,
        job: withJob({ has_keywords: true }),
        has_resume: true,
        resume_id: 't1',
        resume_title: 'Platform Engineer @ Acme',
        score: 86.4,
        status: 'applied',
        applied_at: '2026-01-05T10:00:00Z',
      })
    );
    // Two percentages side by side read as two verdicts on the same thing.
    const fit = screen.getByRole('region', { name: 'fit.title' });
    expect(within(fit).queryByText(/86/)).toBeNull();
    // The resume's number stays with the resume, named for what it checks.
    const documents = screen.getByRole('region', { name: 'applicationPage.documents.title' });
    expect(
      within(documents).getByText(/overview\.applications\.score \{"score":86\}/)
    ).toBeInTheDocument();
    expect(screen.getByText(/applicationPage\.appliedOn/)).toBeInTheDocument();
  });

  it('says a word match is only a word match', async () => {
    await show(detailOf({ fit: FIT, job: withJob({ has_keywords: true }) }));
    const fit = screen.getByRole('region', { name: 'fit.title' });
    expect(within(fit).getByText('fit.wordMatchNote')).toBeInTheDocument();
    expect(within(fit).queryByText('fit.judgedNote')).toBeNull();
    expect(within(fit).queryByText(/fit\.partlyTitle/)).toBeNull();
  });

  it("shows the agent's verdict on each requirement with the line of the CV behind it", async () => {
    await show(detailOf({ fit: JUDGED_FIT, job: withJob({ has_keywords: true }) }));
    const fit = screen.getByRole('region', { name: 'fit.title' });
    expect(within(fit).getByText('63%')).toBeInTheDocument();
    expect(within(fit).getByText('fit.judgedNote')).toBeInTheDocument();
    expect(within(fit).queryByText('fit.wordMatchNote')).toBeNull();
    expect(
      within(fit).getByText(
        /fit\.covered \{"covered":2,"total":4\} fit\.partlyCovered \{"count":1\}/
      )
    ).toBeInTheDocument();
    // What a word match called a gap: the posting's words, and the CV's own line.
    const shown = within(fit).getByText('Infrastructure-as-code').closest('li')!;
    expect(
      within(shown).getByText('Ran Terraform modules for three data centres on AWS and Azure')
    ).toBeInTheDocument();
    expect(within(shown).getByText('Terraform is infrastructure-as-code.')).toBeInTheDocument();
    // Nothing to add for a requirement the CV shows.
    expect(within(shown).queryByRole('button', { name: 'fit.haveThis' })).toBeNull();
    // In part: what is missing, and a way to say "I have the rest".
    expect(within(fit).getByText('fit.partlyTitle {"count":1}')).toBeInTheDocument();
    const partly = within(fit).getByText('Hybrid cloud').closest('li')!;
    const missingPart = within(partly).getByText('Two public clouds, no private one.');
    const add = within(partly).getByRole('button', { name: 'fit.haveThis' });
    // Read top to bottom: what the CV says comes before the way to add to it.
    expect(
      missingPart.compareDocumentPosition(add) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();
    // And the real gap stays a gap.
    const gap = within(fit).getByText('Private cloud on VMware').closest('li')!;
    expect(within(gap).getByRole('button', { name: 'fit.haveThis' })).toBeInTheDocument();
    expect(within(fit).getByText('fit.gapsTitle {"count":1}')).toBeInTheDocument();
  });

  it('counts experience added to a requirement shown in part', async () => {
    api.profile.mockResolvedValue({
      documents: [],
      counts: {},
      questions: [question({ topic: 'hybrid cloud', answer: 'Ran OpenStack for two years.' })],
    });
    await show(detailOf({ fit: JUDGED_FIT, job: withJob({ has_keywords: true }) }));
    expect(await screen.findByText('Ran OpenStack for two years.')).toBeInTheDocument();
    expect(screen.getByText('fit.addedNote {"count":1}')).toBeInTheDocument();
  });

  it('says so when nothing is missing outright', async () => {
    await show(
      detailOf({ fit: { ...JUDGED_FIT, gaps: [], total: 3 }, job: withJob({ has_keywords: true }) })
    );
    expect(screen.getByText('fit.gapsOnlyPartly')).toBeInTheDocument();
    expect(screen.queryByText('fit.gapsEmpty')).toBeNull();
  });

  it('folds a long list of what the CV shows', async () => {
    const many = Array.from({ length: 10 }, (_, index) => ({
      keyword: `Requirement ${index}`,
      kind: 'required' as const,
      evidence: `Line ${index} of the CV`,
    }));
    await show(
      detailOf({
        fit: { ...JUDGED_FIT, strong: many, total: 12 },
        job: withJob({ has_keywords: true }),
      })
    );
    expect(screen.getByText('Line 7 of the CV')).toBeInTheDocument();
    expect(screen.queryByText('Line 8 of the CV')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'fit.showAll {"count":10}' }));
    expect(screen.getByText('Line 9 of the CV')).toBeInTheDocument();
  });

  it('does not show a word match while the agent is still judging', async () => {
    await show(detailOf({ agent_run: runOf(), fit: FIT, job: withJob({ has_keywords: true }) }));
    const fit = screen.getByRole('region', { name: 'fit.title' });
    // The posting is read, the verdict is on its way: no number that will change.
    expect(within(fit).queryByText('67%')).toBeNull();
    expect(within(fit).getByText('fit.judgingTitle')).toBeInTheDocument();
    expect(within(fit).queryByText('fit.emptyTitle')).toBeNull();
  });

  it("shows the agent's verdict as soon as it is saved, while it writes the rest", async () => {
    await show(
      detailOf({ agent_run: runOf(), fit: JUDGED_FIT, job: withJob({ has_keywords: true }) })
    );
    const fit = screen.getByRole('region', { name: 'fit.title' });
    expect(within(fit).getByText('63%')).toBeInTheDocument();
    // And the progress list ticks it off.
    const progress = screen.getByRole('list', { name: 'agentRun.application.progress' });
    expect(
      within(progress).getByText('agentRun.application.steps.fit').closest('li')
    ).toHaveTextContent('agentRun.application.written');
  });

  it('falls back to the word match when a run ended without a verdict', async () => {
    await show(
      detailOf({
        agent_run: runOf({ status: 'failed', error: 'The run took too long.' }),
        fit: FIT,
        job: withJob({ has_keywords: true }),
      })
    );
    const fit = screen.getByRole('region', { name: 'fit.title' });
    expect(within(fit).getByText('67%')).toBeInTheDocument();
    expect(within(fit).getByText('fit.wordMatchNote')).toBeInTheDocument();
  });

  it('shows no applied date and no second score on a job that is only saved', async () => {
    await show(
      detailOf({
        fit: FIT,
        job: withJob({ has_keywords: true }),
        applied_at: '2026-01-05T10:00:00Z',
      })
    );
    expect(screen.queryByText(/fit\.tailoredNote/)).toBeNull();
    expect(screen.queryByText(/applicationPage\.appliedOn/)).toBeNull();
  });

  it('says the posting has not been read when there is no fit yet', async () => {
    await show(detailOf());
    const fit = screen.getByRole('region', { name: 'fit.title' });
    expect(within(fit).getByText('fit.emptyTitle')).toBeInTheDocument();
    expect(within(fit).getByText('fit.emptyAgent')).toBeInTheDocument();
  });
});

describe('the posting', () => {
  it('offers an English version of a posting in another language', async () => {
    api.agentMode = false;
    api.translate.mockResolvedValue(
      detailOf({ job: withJob({ translation: 'We are looking for a person.' }) })
    );
    await show(detailOf());
    expect(
      screen.getByText('applicationPage.posting.foreign {"language":"German"}')
    ).toBeInTheDocument();
    expect(screen.getByText('Wir suchen eine Person.')).toHaveAttribute('lang', 'de');
    fireEvent.click(screen.getByRole('button', { name: 'applicationPage.posting.translate' }));
    expect(api.translate).toHaveBeenCalledWith('a1');
    expect(await screen.findByText('We are looking for a person.')).toHaveAttribute('lang', 'en');
  });

  it('opens in English when a translation exists and switches to the original', async () => {
    await show(detailOf({ job: withJob({ translation: 'We are looking for a person.' }) }));
    expect(screen.getByText('We are looking for a person.')).toBeInTheDocument();
    expect(screen.queryByText('Wir suchen eine Person.')).toBeNull();
    expect(screen.queryByText(/applicationPage\.posting\.foreign /)).toBeNull();
    fireEvent.click(
      screen.getByRole('radio', {
        name: 'applicationPage.posting.originalIn {"language":"German"}',
      })
    );
    expect(screen.getByText('Wir suchen eine Person.')).toBeInTheDocument();
  });

  it('links to the page the posting came from, in a new tab', async () => {
    await show(detailOf());
    const link = screen.getByRole('link', { name: 'applicationPage.openPosting' });
    expect(link).toHaveAttribute('href', 'https://jobs.example.com/1');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
  });
});

describe('activity', () => {
  const pasted = 'We regret to inform you that we chose another candidate.';

  it('says where a pasted reply moved the card, shows why, and undoes it', async () => {
    api.addEvent.mockResolvedValue({
      event: event({ kind: 'reply', signal: 'rejection' }),
      application: { status: 'rejected' },
      moved: true,
      previous_status: 'applied',
      signal: 'rejection',
      suggested_status: null,
      evidence: 'we regret to inform you',
    });
    await show(detailOf({ status: 'applied', has_resume: true, resume_id: 't1' }));
    const box = screen.getByLabelText('activity.label');
    expect(screen.getByRole('button', { name: 'activity.add' })).toBeDisabled();
    fireEvent.change(box, { target: { value: pasted } });
    fireEvent.click(screen.getByRole('button', { name: 'activity.add' }));
    await waitFor(() => expect(api.addEvent).toHaveBeenCalledWith('a1', pasted, 'auto'));
    expect(
      await screen.findByText('activity.moved {"status":"tracker.columns.rejected"}')
    ).toBeInTheDocument();
    expect(screen.getByText('“we regret to inform you”')).toBeInTheDocument();
    expect(box).toHaveValue('');
    // The page reloads to show the card in its new stage.
    expect(api.detail).toHaveBeenCalledTimes(2);

    fireEvent.click(screen.getByRole('button', { name: 'activity.undo' }));
    await waitFor(() => expect(api.update).toHaveBeenCalledWith('a1', { status: 'applied' }));
    expect(
      await screen.findByText('activity.undone {"status":"tracker.columns.applied"}')
    ).toBeInTheDocument();
  });

  it('offers the move instead of making it when the reply only hints', async () => {
    api.addEvent.mockResolvedValue({
      event: event({ kind: 'reply', signal: 'rejection' }),
      application: { status: 'applied' },
      moved: false,
      previous_status: null,
      signal: 'rejection',
      suggested_status: 'rejected',
      evidence: 'unfortunately the slot is taken',
    });
    await show(detailOf({ status: 'applied', has_resume: true, resume_id: 't1' }));
    fireEvent.change(screen.getByLabelText('activity.label'), { target: { value: 'x' } });
    fireEvent.click(screen.getByRole('button', { name: 'activity.add' }));
    expect(
      await screen.findByText('activity.suggested {"status":"tracker.columns.rejected"}')
    ).toBeInTheDocument();
    expect(api.update).not.toHaveBeenCalled();
    fireEvent.click(
      screen.getByRole('button', {
        name: 'activity.moveThere {"status":"tracker.columns.rejected"}',
      })
    );
    await waitFor(() => expect(api.update).toHaveBeenCalledWith('a1', { status: 'rejected' }));
  });

  it("saves the user's own words as a note that is never read as a reply", async () => {
    api.addEvent.mockResolvedValue({
      event: event({}),
      application: { status: 'applied' },
      moved: false,
      previous_status: null,
      signal: null,
      suggested_status: null,
      evidence: null,
    });
    await show(detailOf({ status: 'applied' }));
    fireEvent.change(screen.getByLabelText('activity.label'), {
      target: { value: 'I fear a rejection.' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'activity.addNote' }));
    await waitFor(() =>
      expect(api.addEvent).toHaveBeenCalledWith('a1', 'I fear a rejection.', 'note')
    );
    expect(await screen.findByText('activity.saved')).toBeInTheDocument();
  });

  it('keeps the text and says so when saving fails', async () => {
    api.addEvent.mockRejectedValue(new Error('down'));
    vi.spyOn(console, 'error').mockImplementation(() => undefined);
    await show(detailOf({ status: 'applied' }));
    const box = screen.getByLabelText('activity.label');
    fireEvent.change(box, { target: { value: pasted } });
    fireEvent.click(screen.getByRole('button', { name: 'activity.add' }));
    expect(await screen.findByText('activity.failed')).toBeInTheDocument();
    expect(box).toHaveValue(pasted);
  });

  it('lists the history newest first and lets notes and replies be deleted, not moves', async () => {
    api.deleteEvent.mockResolvedValue(undefined);
    await show(
      detailOf({
        status: 'interview',
        events: [
          event({ event_id: 'e1', kind: 'status', from_status: 'saved', to_status: 'applied' }),
          event({ event_id: 'e2', kind: 'reply', signal: 'interview', body: 'Come in Monday.' }),
          event({ event_id: 'e3', kind: 'note', body: 'Sam leads the panel.' }),
        ],
      })
    );
    // The timeline is the page's ordered list.
    const timeline = screen
      .getAllByRole('listitem')
      .filter((item) => item.parentElement?.tagName === 'OL')
      .filter((item) => /activity\.(note|signals|movedFromTo)/.test(item.textContent ?? ''));
    expect(timeline.map((item) => item.textContent)).toEqual([
      expect.stringContaining('activity.note'),
      expect.stringContaining('activity.signals.interview'),
      expect.stringContaining(
        'activity.movedFromTo {"from":"tracker.columns.saved","to":"tracker.columns.applied"}'
      ),
    ]);
    const deletes = screen.getAllByRole('button', { name: 'activity.delete' });
    expect(deletes).toHaveLength(2);
    fireEvent.click(deletes[0]);
    await waitFor(() => expect(api.deleteEvent).toHaveBeenCalledWith('a1', 'e3'));
  });
});

describe('a rejection', () => {
  it('shows the stage it ended at with what to work on, and saves the lessons', async () => {
    await show(
      detailOf({
        status: 'rejected',
        rejection_stage: 'interview',
        rejection_reason: 'Chose another candidate.',
        has_resume: true,
        resume_id: 't1',
      })
    );
    // No "next step": the rejection panel is what there is to do.
    expect(screen.queryByText('applicationPage.next.label')).toBeNull();
    expect(screen.getByRole('radio', { name: 'rejection.stages.interview' })).toBeChecked();
    expect(screen.getByText('rejection.guide.interview.1')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('radio', { name: 'rejection.stages.offer' }));
    expect(screen.getByText('rejection.guide.offer.3')).toBeInTheDocument();
    expect(screen.queryByText('rejection.guide.interview.1')).toBeNull();

    fireEvent.change(screen.getByLabelText('rejection.lessonsLabel'), {
      target: { value: ' State my range in the first call. ' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'rejection.save' }));
    await waitFor(() =>
      expect(api.update).toHaveBeenCalledWith('a1', {
        rejection_stage: 'offer',
        rejection_reason: 'Chose another candidate.',
        lessons: 'State my range in the first call.',
      })
    );
    expect(await screen.findByText('rejection.saved')).toBeInTheDocument();
  });

  it('has the rejection reviewed through the queue, with nothing to copy', async () => {
    await show(detailOf({ status: 'rejected', rejection_stage: 'resume' }));
    expect(api.detail).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole('button', { name: 'rejection.review' }));

    // This application, by its id; then the page reloads to show who has the review.
    await waitFor(() => expect(api.startReview).toHaveBeenCalledWith('a1'));
    await waitFor(() => expect(api.detail).toHaveBeenCalledTimes(2));
    expect(api.startRun).not.toHaveBeenCalled();
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('says where the review is, and holds the button while it runs', async () => {
    await show(
      detailOf({
        status: 'rejected',
        rejection_stage: 'resume',
        rejection_run: reviewRun({ status: 'running', worker: 'app' }),
      })
    );
    expect(screen.getByText('agentRun.rejection.running')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'rejection.reviewRunning' })).toBeDisabled();
    // Saving by hand stays possible meanwhile.
    expect(screen.getByRole('button', { name: 'rejection.save' })).toBeEnabled();
  });

  it('shows what the review found and the text it saved to the fields', async () => {
    api.detail.mockResolvedValue(
      detailOf({ status: 'rejected', rejection_stage: 'resume', lessons: null })
    );
    render(<ApplicationView applicationId="a1" />);
    await screen.findByRole('button', { name: 'rejection.review' });
    expect(screen.getByLabelText('rejection.lessonsLabel')).toHaveValue('');

    // The agent finishes while the page is open: its report and its lessons appear.
    api.detail.mockResolvedValue(
      // The stage is the one the card had: only the finished review is new.
      detailOf({
        status: 'rejected',
        rejection_stage: 'resume',
        lessons: 'Quote a monthly range in AED.',
        rejection_run: reviewRun({
          status: 'done',
          summary: 'It most likely ended on pay.\nYou can be fairly sure.',
        }),
      })
    );
    fireEvent.click(screen.getByRole('button', { name: 'rejection.review' }));
    const report = (await screen.findByText('agentRun.rejection.done')).closest(
      '[role="status"]'
    ) as HTMLElement;
    expect(within(report).getByText(/It most likely ended on pay\./)).toBeInTheDocument();
    expect(screen.getByLabelText('rejection.lessonsLabel')).toHaveValue(
      'Quote a monthly range in AED.'
    );
  });

  it('gives a failed review its reason and a way to start again', async () => {
    await show(
      detailOf({
        status: 'rejected',
        rejection_stage: 'resume',
        rejection_run: reviewRun({ status: 'failed', error: 'The run took too long.' }),
      })
    );
    const failed = screen
      .getByText('agentRun.rejection.failed')
      .closest('[role="alert"]') as HTMLElement;
    expect(within(failed).getByText('The run took too long.')).toBeInTheDocument();
    fireEvent.click(within(failed).getByRole('button', { name: 'agentRun.failed.retry' }));
    await waitFor(() => expect(api.startReview).toHaveBeenCalledWith('a1'));
  });

  it('offers no review without an agent: the user writes it down themselves', async () => {
    api.agentMode = false;
    await show(detailOf({ status: 'rejected', rejection_stage: 'resume' }));
    expect(screen.getByRole('button', { name: 'rejection.save' })).toBeEnabled();
    expect(screen.queryByRole('button', { name: 'rejection.review' })).toBeNull();
  });
});

describe('documents and stage', () => {
  it('links the resume, the cover letter and the answers once they exist', async () => {
    await show(
      detailOf({
        status: 'applied',
        has_resume: true,
        resume_id: 't1',
        resume_title: 'Platform Engineer @ Acme',
        score: 86.4,
        cover_letter: 'Dear Hiring Manager',
        answers: { total: 6, ready: 3, draft: 1, needs_input: 2 },
      })
    );
    const documents = screen.getByRole('region', { name: 'applicationPage.documents.title' });
    const links = within(documents).getAllByRole('link', {
      name: 'applicationPage.documents.open',
    });
    expect(links.map((link) => link.getAttribute('href'))).toEqual([
      '/builder?id=t1',
      '/builder?id=t1&tab=cover-letter',
      '/answers?resume=t1',
    ]);
    expect(within(documents).getByText('Dear Hiring Manager')).toBeInTheDocument();
    expect(
      within(documents).getByText('overview.applications.answersCount {"ready":3,"total":6}')
    ).toBeInTheDocument();
  });

  it('has a cover letter that is not written yet written through the queue', async () => {
    await show(detailOf({ status: 'applied', has_resume: true, resume_id: 't1' }));
    const documents = screen.getByRole('region', { name: 'applicationPage.documents.title' });
    // The letter and the interview preparation: neither is written.
    expect(within(documents).getAllByText('applicationPage.documents.notWritten')).toHaveLength(2);

    fireEvent.click(
      within(documents).getByRole('button', { name: 'applicationPage.documents.write' })
    );

    // The task that prepares an application does only what is missing.
    await waitFor(() => expect(api.startRun).toHaveBeenCalledWith('a1'));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('has a missing interview preparation written from where it is asked for', async () => {
    await show(detailOf({ status: 'interview', has_resume: true, resume_id: 't1' }));
    const next = screen.getByRole('region', { name: 'applicationPage.next.interview.title' });
    const prep = screen.getByRole('region', { name: 'applicationPage.prep.title' });
    expect(within(prep).getByText('applicationPage.prep.empty')).toBeInTheDocument();
    // The next step and the empty section offer the same thing.
    expect(within(prep).getByRole('button', { name: 'applicationPage.prep.write' })).toBeEnabled();

    fireEvent.click(within(next).getByRole('button', { name: 'applicationPage.prep.write' }));

    await waitFor(() => expect(api.startRun).toHaveBeenCalledWith('a1'));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('starts nothing for a missing document while the application is on the queue', async () => {
    await show(
      detailOf({
        status: 'applied',
        has_resume: true,
        resume_id: 't1',
        agent_run: { ...reviewRun({ status: 'running' }), task: 'prepare_application' },
      })
    );
    const documents = screen.getByRole('region', { name: 'applicationPage.documents.title' });
    expect(
      within(documents).getByRole('button', { name: 'applicationPage.documents.write' })
    ).toBeDisabled();
  });

  it('shows no document links while the job is only saved', async () => {
    await show(detailOf());
    const documents = screen.getByRole('region', { name: 'applicationPage.documents.title' });
    expect(within(documents).queryByRole('link')).toBeNull();
    expect(within(documents).getByText('applicationPage.documents.emptyTitle')).toBeInTheDocument();
  });

  it('moves the application when another stage is chosen', async () => {
    await show(detailOf({ status: 'applied' }));
    fireEvent.change(screen.getByLabelText('applicationPage.stage'), {
      target: { value: 'interview' },
    });
    await waitFor(() => expect(api.update).toHaveBeenCalledWith('a1', { status: 'interview' }));
  });

  it('shows saved interview preparation', async () => {
    await show(
      detailOf({
        status: 'interview',
        has_resume: true,
        resume_id: 't1',
        interview_prep: {
          role_fit_analysis: ['Ran platforms at this scale.'],
          resume_questions: [
            { question: 'Tell me about the migration.', suggested_answer_points: ['Scope'] },
          ],
          project_follow_ups: [],
          skill_gaps: [
            {
              skill: 'Go',
              why_it_matters: 'Core language.',
              preparation_suggestion: 'Take the tour.',
            },
          ],
          talking_points: ['The outage story.'],
        },
      })
    );
    const prep = screen.getByRole('region', { name: 'applicationPage.prep.title' });
    expect(within(prep).getByText('Tell me about the migration.')).toBeInTheDocument();
    expect(within(prep).getByText('The outage story.')).toBeInTheDocument();
  });

  it('says so when the application cannot be loaded, and retries', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => undefined);
    api.detail.mockRejectedValueOnce(new Error('gone'));
    render(<ApplicationView applicationId="a1" />);
    expect(await screen.findByText('tracker.modal.loadFailed')).toBeInTheDocument();
    api.detail.mockResolvedValue(detailOf());
    fireEvent.click(screen.getByRole('button', { name: 'common.retry' }));
    expect(
      await screen.findByRole('heading', { level: 1, name: 'Platform Engineer' })
    ).toBeInTheDocument();
  });
});

describe('the agent on an application', () => {
  it('says the agent is writing, and what is done so far', async () => {
    await show(
      detailOf({
        agent_run: runOf(),
        fit: FIT,
        job: withJob({ has_keywords: true }),
        has_resume: true,
        resume_id: 't1',
        // The resume is saved; the letter is not written yet, the answers are.
        cover_letter: null,
        answers: { total: 3, ready: 1, draft: 2, needs_input: 0 },
      })
    );
    expect(screen.getByText('agentRun.application.running')).toBeInTheDocument();
    const progress = screen.getByRole('list', { name: 'agentRun.application.progress' });
    const state = within(progress)
      .getAllByRole('listitem')
      .map((item) => item.textContent);
    expect(state).toEqual([
      'agentRun.application.steps.posting agentRun.application.written',
      // The posting is read, but this fit is still only the word match.
      'agentRun.application.steps.fit agentRun.application.pending',
      'agentRun.application.steps.resume agentRun.application.written',
      'agentRun.application.steps.coverLetter agentRun.application.pending',
      'agentRun.application.steps.answers agentRun.application.written',
      'agentRun.application.steps.prep agentRun.application.pending',
    ]);
    // Nothing to press while it works.
    expect(screen.queryByRole('button', { name: 'agentRun.application.start' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'agentRun.failed.retry' })).toBeNull();
  });

  it('counts nothing as written before the posting is read', async () => {
    await show(detailOf({ agent_run: runOf() }));
    const progress = screen.getByRole('list', { name: 'agentRun.application.progress' });
    expect(within(progress).queryByText(/agentRun\.application\.written/)).toBeNull();
    // The next-step card is the agent's status: there is no second one.
    expect(screen.queryByText('applicationPage.next.label')).toBeNull();
  });

  it('says an open agent session is picking the posting up', async () => {
    api.agentState.mockResolvedValue({ ...AGENT, listening: true });
    await show(detailOf({ agent_run: runOf({ status: 'queued', worker: null }) }));
    expect(await screen.findByText('agentRun.queued.pickingUp')).toBeInTheDocument();
    expect(screen.queryByText('agentRun.queued.title')).toBeNull();
  });

  it('says the posting waits when no agent is open, and what to do', async () => {
    await show(detailOf({ agent_run: runOf({ status: 'queued', worker: null }) }));
    expect(screen.getByText('agentRun.queued.title')).toBeInTheDocument();
    expect(screen.getByText('agentRun.application.queued')).toBeInTheDocument();
    // This computer cannot start Claude Code itself: there is no button that would.
    expect(screen.queryByRole('button', { name: 'agentRun.startApp' })).toBeNull();
  });

  it('starts Claude Code for a waiting posting where the app can', async () => {
    api.agentState.mockResolvedValue({ ...AGENT, available: true });
    await show(detailOf({ agent_run: runOf({ status: 'queued', worker: null }) }));
    fireEvent.click(await screen.findByRole('button', { name: 'agentRun.startApp' }));
    await waitFor(() => expect(api.startRun).toHaveBeenCalledWith('a1'));
    // A button is enough here: the page does not send the user off to open a session.
    expect(screen.getByText('agentRun.application.queuedStart')).toBeInTheDocument();
    expect(screen.queryByText('agentRun.application.queued')).toBeNull();
  });

  it('gives the reason a run failed and starts it again', async () => {
    await show(
      detailOf({ agent_run: runOf({ status: 'failed', error: 'The run took too long.' }) })
    );
    expect(screen.getByText('agentRun.application.failed')).toBeInTheDocument();
    expect(screen.getByText('The run took too long.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'agentRun.failed.retry' }));
    await waitFor(() => expect(api.startRun).toHaveBeenCalledWith('a1'));
  });

  it('says why an application could not be handed over', async () => {
    api.startRun.mockRejectedValue(new Error('Upload your master CV first.'));
    await show(detailOf());
    fireEvent.click(screen.getByRole('button', { name: 'agentRun.application.start' }));
    expect(await screen.findByText('Upload your master CV first.')).toBeInTheDocument();
  });

  it("shows the agent's report beside the next step, until it is hidden", async () => {
    const done = detailOf({
      agent_run: runOf({ status: 'done', summary: 'Fit 71%.\nSalary is a draft.' }),
      has_resume: true,
      resume_id: 't1',
      fit: FIT,
      job: withJob({ has_keywords: true }),
    });
    await show(done);
    expect(screen.getByText('agentRun.application.done')).toBeInTheDocument();
    expect(screen.getByText(/Fit 71%/)).toBeInTheDocument();
    // The documents are written and nothing was sent: the user's move.
    expect(
      screen.getByRole('region', { name: 'applicationPage.next.send.title' })
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'agentRun.done.hide' }));
    expect(screen.queryByText('agentRun.application.done')).toBeNull();
    // It stays hidden on the next visit; a later run would show again.
    expect(window.localStorage.getItem('resume-story:hidden-application-run')).toBe('r1');
  });

  it('offers the agent again when a finished run left no resume', async () => {
    await show(detailOf({ agent_run: runOf({ status: 'done', summary: 'No web access.' }) }));
    expect(screen.getByText('No web access.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'agentRun.application.start' })).toBeInTheDocument();
  });

  it("stays out of the way with the app's own model", async () => {
    api.agentMode = false;
    await show(detailOf({ agent_run: runOf() }));
    expect(screen.queryByText('agentRun.application.running')).toBeNull();
    expect(api.agentState).not.toHaveBeenCalled();
    expect(
      screen.getByRole('region', { name: 'applicationPage.next.read.title' })
    ).toBeInTheDocument();
  });

  it('leaves a posting in another language to the agent', async () => {
    await show(detailOf({ agent_run: runOf() }));
    const posting = screen.getByRole('region', { name: 'applicationPage.posting.title' });
    expect(within(posting).getByText('applicationPage.posting.foreignAgent')).toBeInTheDocument();
    expect(within(posting).queryByRole('button')).toBeNull();
    // And the fit says the agent fills it in: there is nothing to press there either.
    const fit = screen.getByRole('region', { name: 'fit.title' });
    expect(within(fit).queryByRole('button')).toBeNull();
  });
});

describe('interview preparation', () => {
  // A script address written to look like a page on a site: its host parses.
  const UNSAFE_SOURCE = 'javascript://example.org/%0Aalert(1)';
  const prepared = (prep: Partial<NonNullable<ApplicationDetail['interview_prep']>> = {}) =>
    detailOf({
      has_resume: true,
      resume_id: 't1',
      interview_prep: {
        role_fit_analysis: ['Ran platforms at this scale.'],
        company_research: [
          { note: 'Moved booking to the cloud in 2025.', source: 'https://www.example.com/news' },
          { note: 'Hiring for a new platform unit.', source: UNSAFE_SOURCE },
        ],
        resume_questions: [
          {
            question: 'Tell me about the migration.',
            answer: 'I led the move of 40 services in nine months.',
            suggested_answer_points: ['40 services', 'Nine months'],
          },
          { question: 'How do you handle on-call?', suggested_answer_points: ['Rotation of 6'] },
        ],
        project_follow_ups: [{ question: 'Why us?', suggested_answer_points: [] }],
        skill_gaps: [],
        talking_points: ['The outage story.'],
        questions_to_ask: ['How is the platform team split?'],
        ...prep,
      },
    });

  it('is one of the documents, with a way to it', async () => {
    await show(prepared());
    const documents = screen.getByRole('region', { name: 'applicationPage.documents.title' });
    expect(
      within(documents).getByText('applicationPage.documents.prepSummary {"questions":3,"notes":2}')
    ).toBeInTheDocument();
    expect(
      within(documents).getByRole('link', { name: 'applicationPage.documents.read' })
    ).toHaveAttribute('href', '#application-prep');
    // It is on the page before any interview is in sight.
    expect(screen.getByRole('heading', { name: 'applicationPage.prep.title' })).toHaveAttribute(
      'id',
      'application-prep'
    );
  });

  it('shows what was read about the employer, each note with its page', async () => {
    await show(prepared());
    const prep = screen.getByRole('region', { name: 'applicationPage.prep.title' });
    expect(within(prep).getByText('Moved booking to the cloud in 2025.')).toBeInTheDocument();
    const source = within(prep).getByRole('link', { name: 'example.com' });
    expect(source).toHaveAttribute('href', 'https://www.example.com/news');
    expect(source).toHaveAttribute('rel', 'noopener noreferrer');
    // An address that is not a web page is text, never a link.
    expect(within(prep).getByText(UNSAFE_SOURCE).closest('a')).toBeNull();
    expect(within(prep).getAllByRole('link')).toHaveLength(1);
  });

  it('says so when nothing was read about the employer', async () => {
    await show(prepared({ company_research: [] }));
    const prep = screen.getByRole('region', { name: 'applicationPage.prep.title' });
    expect(within(prep).getByText('applicationPage.prep.researchNone')).toBeInTheDocument();
  });

  it('keeps each answer folded away until the user opens the question', async () => {
    await show(prepared());
    const prep = screen.getByRole('region', { name: 'applicationPage.prep.title' });
    expect(within(prep).getByText('applicationPage.prep.practiseHint')).toBeInTheDocument();
    const answer = within(prep).getByText('I led the move of 40 services in nine months.');
    const fold = answer.closest('details');
    expect(fold).not.toBeNull();
    expect(fold).not.toHaveAttribute('open');
    // The question itself is what opens it.
    expect(within(fold!.querySelector('summary')!).getByText('Tell me about the migration.')).toBe(
      fold!.querySelector('summary span')
    );
    expect(within(fold!).getByText('40 services')).toBeInTheDocument();
  });

  it('says when the master CV has no answer for a question', async () => {
    await show(prepared());
    const prep = screen.getByRole('region', { name: 'applicationPage.prep.title' });
    const onCall = within(prep).getByText('How do you handle on-call?').closest('details');
    expect(within(onCall!).getByText('applicationPage.prep.noAnswer')).toBeInTheDocument();
    // Its fold does not promise an answer that is not there.
    expect(within(onCall!).getByText('applicationPage.prep.showPoints')).toBeInTheDocument();
    expect(within(onCall!).queryByText('applicationPage.prep.showAnswer')).toBeNull();
    expect(within(onCall!).getByText('Rotation of 6')).toBeInTheDocument();
    // A question with nothing behind it has nothing to open.
    expect(within(prep).getByText('Why us?').closest('details')).toBeNull();
  });

  it('lists what to ask them', async () => {
    await show(prepared());
    const prep = screen.getByRole('region', { name: 'applicationPage.prep.title' });
    expect(within(prep).getByText('applicationPage.prep.toAsk')).toBeInTheDocument();
    expect(within(prep).getByText('How is the platform team split?')).toBeInTheDocument();
  });

  it('points to the preparation when an interview is next', async () => {
    await show({ ...prepared(), status: 'interview' });
    const next = screen.getByRole('region', { name: 'applicationPage.next.interview.title' });
    expect(within(next).getByRole('link', { name: 'applicationPage.prep.open' })).toHaveAttribute(
      'href',
      '#application-prep'
    );
    // It is written already, so there is nothing to have written.
    expect(within(next).queryByRole('button', { name: 'applicationPage.prep.write' })).toBeNull();
  });
});

describe('SectionNav', () => {
  it('links the five places and marks the current one', () => {
    render(<SectionNav current="career" />);
    const nav = screen.getByRole('navigation', { name: 'sections.label' });
    expect(
      within(nav)
        .getAllByRole('link')
        .map((link) => link.getAttribute('href'))
    ).toEqual(['/dashboard', '/tracker', '/profile', '/answers', '/settings']);
    expect(within(nav).getByRole('link', { name: 'sections.career' })).toHaveAttribute(
      'aria-current',
      'page'
    );
    expect(within(nav).getByRole('link', { name: 'sections.board' })).not.toHaveAttribute(
      'aria-current'
    );
  });
});
