import { beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { AgentTaskStatus } from '@/components/agent/agent-task-status';
import type { AgentRun, AgentState } from '@/lib/api/agent';
import DashboardPage from '@/app/(default)/dashboard/page';
import type { Overview, OverviewApplication } from '@/lib/api/answers';
import type { MasterCvSummary } from '@/lib/api/profile';
import type { ResumeListItem } from '@/lib/api/resume';
import type { Insights } from '@/lib/api/tracker';
import { AGENT_REFRESH_INTERVAL_MS } from '@/hooks/use-agent-refresh';

const state = vi.hoisted(() => ({
  list: vi.fn(),
  get: vi.fn(),
  push: vi.fn(),
  overview: vi.fn(),
  profile: vi.fn(),
  uploadMaster: vi.fn(),
  insights: vi.fn(),
  agent: vi.fn(),
  startReview: vi.fn(),
  agentMode: true,
  llmConfigured: false,
  maxMasters: undefined as number | undefined,
  statusLoading: false,
}));

vi.mock('next/navigation', () => ({ useRouter: () => ({ push: state.push }) }));
// Shows each key with its parameters, so a test can see what the prompt holds.
vi.mock('@/lib/i18n', () => ({
  useTranslations: () => ({
    t: (key: string, params?: Record<string, string>) =>
      params ? `${key} ${JSON.stringify(params)}` : key,
    locale: 'en',
  }),
}));
vi.mock('@/lib/context/status-cache', () => ({
  useStatusCache: () => ({
    status: state.statusLoading
      ? null
      : {
          llm_configured: state.llmConfigured,
          agent_mode: state.agentMode,
          max_master_resumes: state.maxMasters,
        },
    isLoading: state.statusLoading,
    incrementResumes: vi.fn(),
    decrementResumes: vi.fn(),
    setHasMasterResume: vi.fn(),
  }),
}));
vi.mock('@/lib/api/resume', () => ({
  MAX_MASTER_RESUMES: 5,
  fetchResumeList: (...args: unknown[]) => state.list(...args),
  fetchResume: (...args: unknown[]) => state.get(...args),
  setDefaultMasterResume: vi.fn(),
  deleteResume: vi.fn(),
  retryProcessing: vi.fn(),
  fetchJobDescription: vi.fn().mockResolvedValue(null),
}));
vi.mock('@/lib/api/answers', () => ({
  fetchOverview: (...args: unknown[]) => state.overview(...args),
}));
vi.mock('@/lib/api/profile', async (original) => ({
  ...(await original<typeof import('@/lib/api/profile')>()),
  fetchProfile: (...args: unknown[]) => state.profile(...args),
  uploadMasterCv: (...args: unknown[]) => state.uploadMaster(...args),
}));
vi.mock('@/lib/api/tracker', () => ({
  fetchInsights: (...args: unknown[]) => state.insights(...args),
}));
vi.mock('@/lib/api/agent', () => ({
  fetchAgentState: (...args: unknown[]) => state.agent(...args),
  startMasterReview: (...args: unknown[]) => state.startReview(...args),
  startQuestionRound: vi.fn(),
  setAutoStart: vi.fn(),
}));
vi.mock('@/components/dashboard/resume-upload-dialog', () => ({ ResumeUploadDialog: () => null }));
vi.mock('@/components/dashboard/master-resume-choice-dialog', () => ({
  MasterResumeChoiceDialog: ({ open }: { open: boolean }) =>
    open ? <div>choice dialog open</div> : null,
}));

const master: ResumeListItem = {
  resume_id: 'm1',
  title: 'Master',
  filename: 'm1.pdf',
  is_master: true,
  is_default_master: true,
  processing_status: 'ready',
  created_at: '2026-01-01',
  updated_at: '2026-01-01',
  parent_id: null,
};

const application: OverviewApplication = {
  resume_id: 't1',
  title: 'Platform Engineer @ Acme',
  processing_status: 'ready',
  created_at: '2026-01-02',
  updated_at: '2026-01-02',
  job_id: 'j1',
  company: 'Acme',
  role: 'Platform Engineer',
  country: 'Germany',
  country_code: 'DE',
  location: 'Berlin',
  application_id: 'a1',
  status: 'saved',
  score: 86.4,
  answers: { total: 6, ready: 3, draft: 1, needs_input: 2 },
};

const MASTER_SUMMARY: MasterCvSummary = {
  resume_id: 'm1',
  title: 'Master',
  filename: 'master.md',
  characters: 30485,
  updated_at: '2026-01-01',
  has_document: true,
  has_base: true,
};

const profileOf = (master: MasterCvSummary | null = MASTER_SUMMARY) => ({
  master,
  documents: [],
  questions: [],
  counts: { documents: 3, questions: 4, open: 2, answered: 0, merged: 2 },
});

const NO_INSIGHTS: Insights = {
  total: 0,
  by_status: {},
  sent: 0,
  replies: 0,
  reply_rate: null,
  interviews: 0,
  offers: 0,
  rejections: 0,
  rejections_by_stage: {},
  focus: null,
  waiting: [],
  top_gaps: [],
  lessons: [],
};

const overviewOf = (...applications: OverviewApplication[]): Overview => ({
  max_master_resumes: 1,
  faq: { total: 9, ready: 4, draft: 0, needs_input: 5 },
  applications,
});

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  state.agentMode = true;
  state.llmConfigured = false;
  state.maxMasters = undefined;
  state.statusLoading = false;
  state.overview.mockResolvedValue(overviewOf());
  state.profile.mockResolvedValue(profileOf());
  state.insights.mockResolvedValue({ ...NO_INSIGHTS });
  // By default no agent session is listening and the app cannot start one itself.
  state.agent.mockResolvedValue({
    listening: false,
    available: false,
    auto_start: true,
    run: null,
  });
  state.get.mockResolvedValue({
    resume_id: 'm1',
    processed_resume: { personalInfo: { name: 'Ada' } },
    raw_resume: {
      id: 1,
      content: 'Ada',
      content_type: 'md',
      created_at: '',
      processing_status: 'ready',
    },
  });
});

const TASK_TEXT = {
  running: 'task.running',
  body: 'task.body',
  queued: 'task.queued',
  queuedStart: 'task.queuedStart',
  done: 'task.done',
  failed: 'task.failed',
};

const runOf = (overrides: Partial<AgentRun>): AgentRun => ({
  run_id: 'run-1',
  task: 'write_answers',
  subject_id: 'reusable',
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

const agentOf = (overrides: Partial<AgentState> = {}): AgentState => ({
  listening: false,
  available: false,
  auto_start: true,
  run: null,
  ...overrides,
});

function taskStatus(
  run: AgentRun | null,
  agent: AgentState | null,
  extra: { onStart?: () => void; startError?: string | null } = {}
) {
  return (
    <AgentTaskStatus
      run={run}
      agent={agent}
      text={TASK_TEXT}
      onStart={extra.onStart ?? vi.fn()}
      starting={false}
      startError={extra.startError ?? null}
      hiddenKey="test:hidden-run"
    />
  );
}

describe('AgentTaskStatus: a task started with a button', () => {
  it('says nothing before the task was ever handed over, except why it could not start', () => {
    const { container, rerender } = render(taskStatus(null, agentOf()));
    expect(container).toBeEmptyDOMElement();

    rerender(taskStatus(null, agentOf(), { startError: 'Upload your master CV first.' }));
    expect(screen.getByRole('alert')).toHaveTextContent('Upload your master CV first.');
  });

  it('says who has a waiting task, and starts it here only where the app can', () => {
    const onStart = vi.fn();
    const queued = runOf({ status: 'queued' });

    // An open session takes it within a second or two.
    const { rerender } = render(taskStatus(queued, agentOf({ listening: true })));
    expect(screen.getByText('agentRun.queued.pickingUp')).toBeInTheDocument();
    expect(screen.queryByRole('button')).toBeNull();

    // Nobody is there and nothing on this computer can start it: it waits.
    rerender(taskStatus(queued, agentOf(), { onStart }));
    expect(screen.getByText('agentRun.queued.title')).toBeInTheDocument();
    expect(screen.getByText('task.queued')).toBeInTheDocument();
    expect(screen.queryByRole('button')).toBeNull();

    // With Claude Code on this computer a button is enough.
    rerender(taskStatus(queued, agentOf({ available: true }), { onStart }));
    expect(screen.getByText('task.queuedStart')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'agentRun.startApp' }));
    expect(onStart).toHaveBeenCalledTimes(1);
  });

  it('shows the work in flight, then the reason it failed with a way to start again', () => {
    const onStart = vi.fn();
    const { rerender } = render(taskStatus(runOf({ status: 'running', worker: 'app' }), null));
    expect(screen.getByText('task.running')).toBeInTheDocument();
    expect(screen.getByText('task.body')).toBeInTheDocument();
    expect(screen.queryByRole('button')).toBeNull();

    rerender(
      taskStatus(runOf({ status: 'failed', error: 'The run took too long.' }), null, { onStart })
    );
    const failed = screen.getByText('task.failed').closest('[role="alert"]') as HTMLElement;
    expect(within(failed).getByText('The run took too long.')).toBeInTheDocument();
    fireEvent.click(within(failed).getByRole('button', { name: 'agentRun.failed.retry' }));
    expect(onStart).toHaveBeenCalledTimes(1);
  });

  it("shows the agent's report as text, and keeps it hidden once hidden", () => {
    const done = runOf({ status: 'done', summary: 'Wrote 6 answers.\nTwo wait for you.' });
    const { unmount } = render(taskStatus(done, null));
    const report = screen.getByText('task.done').closest('[role="status"]') as HTMLElement;
    expect(within(report).getByText(/Wrote 6 answers\./)).toBeInTheDocument();
    fireEvent.click(within(report).getByRole('button', { name: 'agentRun.done.hide' }));
    expect(screen.queryByText('task.done')).toBeNull();
    unmount();

    // The same report stays hidden on the next visit; a newer one shows.
    const again = render(taskStatus(done, null));
    expect(screen.queryByText('task.done')).toBeNull();
    again.rerender(taskStatus({ ...done, run_id: 'run-2' }, null));
    expect(screen.getByText('task.done')).toBeInTheDocument();

    // Starting it again from the page's button can fail: the reason shows beside the report.
    again.rerender(
      taskStatus({ ...done, run_id: 'run-2' }, null, { startError: 'Agent mode is off.' })
    );
    expect(screen.getByRole('alert')).toHaveTextContent('Agent mode is off.');
    expect(screen.getByText('task.done')).toBeInTheDocument();
    // And it shows when the report itself was hidden.
    again.rerender(taskStatus(done, null, { startError: 'Agent mode is off.' }));
    expect(screen.queryByText('task.done')).toBeNull();
    expect(screen.getByRole('alert')).toHaveTextContent('Agent mode is off.');
  });

  it('never offers a prompt to copy: the work is on the queue', () => {
    for (const run of [
      runOf({ status: 'queued' }),
      runOf({ status: 'running' }),
      runOf({ status: 'failed', error: 'No.' }),
      runOf({ status: 'done', summary: 'Done.' }),
    ]) {
      const { unmount } = render(taskStatus(run, agentOf({ available: true })));
      expect(screen.queryByRole('dialog')).toBeNull();
      expect(screen.queryByRole('button', { name: /prompt/i })).toBeNull();
      unmount();
    }
  });
});

describe('home in agent mode', () => {
  it('uploads a master CV from the home page and says what happened', async () => {
    state.list.mockResolvedValue([]);
    state.profile.mockResolvedValue(profileOf(null));
    state.uploadMaster.mockResolvedValue({
      master: { ...MASTER_SUMMARY, has_base: false },
      replaced: false,
      questions_added: 7,
    });
    render(<DashboardPage />);
    await screen.findByText('overview.master.emptyTitle');
    const file = new File(['# Master CV'], 'master.md', { type: 'text/markdown' });
    const input = screen.getByLabelText('career.document.upload', { selector: 'input' });
    expect(input).toHaveAttribute('accept', '.pdf,.docx,.md,.markdown,.txt');
    fireEvent.change(input, { target: { files: [file] } });
    await waitFor(() => expect(state.uploadMaster).toHaveBeenCalledWith(file));
    expect(
      await screen.findByText('career.document.uploaded career.document.questionsFound {"count":7}')
    ).toBeInTheDocument();
    // The page reloads to show it.
    expect(state.overview).toHaveBeenCalledTimes(2);
  });

  it('shows the reason when a master CV cannot be read', async () => {
    state.list.mockResolvedValue([]);
    state.profile.mockResolvedValue(profileOf(null));
    state.uploadMaster.mockRejectedValue(new Error('No text was found in this file.'));
    render(<DashboardPage />);
    await screen.findByText('overview.master.emptyTitle');
    fireEvent.change(screen.getByLabelText('career.document.upload', { selector: 'input' }), {
      target: { files: [new File([''], 'scan.pdf', { type: 'application/pdf' })] },
    });
    expect(await screen.findByText('No text was found in this file.')).toBeInTheDocument();
  });

  it('hands an uploaded master CV to the agent and says it is being read', async () => {
    const run = {
      run_id: 'r1',
      task: 'review_master_cv',
      status: 'running',
      worker: 'app',
      created_at: '2026-11-28T10:00:00Z',
      started_at: '2026-11-28T10:00:00Z',
      finished_at: null,
      summary: null,
      error: null,
      cost_usd: null,
    };
    state.list.mockResolvedValue([{ ...master, processing_status: 'pending' }]);
    state.profile.mockResolvedValue(profileOf({ ...MASTER_SUMMARY, has_base: false }));
    state.agent
      .mockResolvedValueOnce({ listening: false, available: true, auto_start: true, run: null })
      .mockResolvedValue({ listening: false, available: true, auto_start: true, run });
    state.uploadMaster.mockResolvedValue({
      master: { ...MASTER_SUMMARY, has_base: false },
      replaced: true,
      questions_added: 0,
      review_started: true,
    });
    render(<DashboardPage />);
    // Before the upload: not read, and the app can start the agent itself.
    expect(await screen.findByRole('button', { name: 'agentRun.start' })).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('career.document.replace', { selector: 'input' }), {
      target: { files: [new File(['# v2'], 'master.md', { type: 'text/markdown' })] },
    });

    expect(await screen.findByText('agentRun.running.title')).toBeInTheDocument();
    // No prompt box, and no second "not read" note while it reads.
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.queryByText('overview.master.notRead')).toBeNull();
    expect(screen.queryByRole('button', { name: 'agentRun.start' })).toBeNull();
  });

  it('shows what the agent reported, and the reason when it could not finish', async () => {
    const done = {
      run_id: 'r2',
      task: 'review_master_cv',
      status: 'done',
      worker: 'session',
      created_at: '2026-11-28T10:00:00Z',
      started_at: '2026-11-28T10:00:00Z',
      finished_at: '2026-11-28T10:01:00Z',
      summary: 'Covers 3 roles since 2011.\nAsked 14 questions.',
      error: null,
      cost_usd: 0.09,
    };
    state.list.mockResolvedValue([master]);
    state.agent.mockResolvedValue({
      listening: false,
      available: true,
      auto_start: true,
      run: done,
    });
    const { unmount } = render(<DashboardPage />);
    const report = (await screen.findByText('agentRun.done.title')).closest(
      '[role="status"]'
    ) as HTMLElement;
    expect(within(report).getByText(/Covers 3 roles since 2011\./)).toBeInTheDocument();
    fireEvent.click(within(report).getByRole('button', { name: 'agentRun.done.hide' }));
    expect(screen.queryByText('agentRun.done.title')).toBeNull();
    unmount();

    // Hidden stays hidden for that run on the next visit.
    const again = render(<DashboardPage />);
    await screen.findByText('overview.master.heading');
    await waitFor(() => expect(state.agent).toHaveBeenCalledTimes(2));
    expect(screen.queryByText('agentRun.done.title')).toBeNull();
    again.unmount();

    state.agent.mockResolvedValue({
      listening: false,
      available: true,
      auto_start: true,
      run: {
        ...done,
        run_id: 'r3',
        status: 'failed',
        summary: null,
        error: 'The run reached its spending limit before it finished.',
      },
    });
    state.startReview.mockResolvedValue({
      listening: false,
      available: true,
      auto_start: true,
      run: null,
    });
    render(<DashboardPage />);
    const failed = (await screen.findByText('agentRun.failed.title')).closest(
      '[role="alert"]'
    ) as HTMLElement;
    expect(
      within(failed).getByText('The run reached its spending limit before it finished.')
    ).toBeInTheDocument();
    fireEvent.click(within(failed).getByRole('button', { name: 'agentRun.failed.retry' }));
    await waitFor(() => expect(state.startReview).toHaveBeenCalledTimes(1));
    // Starting it again is the only way on: there is no prompt to copy.
    expect(within(failed).getAllByRole('button')).toHaveLength(1);
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it("gives the server's reason when a read cannot be started", async () => {
    state.list.mockResolvedValue([{ ...master, processing_status: 'pending' }]);
    state.profile.mockResolvedValue(profileOf({ ...MASTER_SUMMARY, has_base: false }));
    state.agent.mockResolvedValue({
      listening: false,
      available: true,
      auto_start: true,
      run: null,
    });
    state.startReview.mockRejectedValue(new Error('Upload your master CV first.'));
    render(<DashboardPage />);

    fireEvent.click(await screen.findByRole('button', { name: 'agentRun.start' }));

    expect(await screen.findByText('Upload your master CV first.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'agentRun.start' })).toBeEnabled();
  });

  it('holds new applications until an uploaded master CV has been read', async () => {
    state.list.mockResolvedValue([{ ...master, processing_status: 'pending' }]);
    state.profile.mockResolvedValue(profileOf({ ...MASTER_SUMMARY, has_base: false }));
    render(<DashboardPage />);
    // It says what is left to do and why, with one button that does it.
    const note = (await screen.findByText('agentRun.notRead')).closest(
      '[role="status"]'
    ) as HTMLElement;
    expect(within(note).getByText('overview.master.notRead')).toBeInTheDocument();
    expect(within(note).getByRole('button', { name: 'agentRun.start' })).toBeEnabled();
    expect(within(note).getAllByRole('button')).toHaveLength(1);
    expect(screen.getByRole('button', { name: 'overview.apply.action' })).toBeDisabled();
    // It says why, which is not the same as having no master CV at all.
    expect(screen.getByText('overview.apply.needsBase')).toBeInTheDocument();
    expect(screen.queryByText('overview.apply.needsMaster')).toBeNull();
  });

  it('lists a saved job that has no resume yet, without resume or answers links', async () => {
    state.list.mockResolvedValue([master]);
    state.overview.mockResolvedValue(
      overviewOf({
        ...application,
        resume_id: null,
        title: null,
        score: null,
        answers: { total: 0, ready: 0, draft: 0, needs_input: 0 },
      })
    );
    render(<DashboardPage />);
    expect(await screen.findByText('Platform Engineer')).toBeInTheDocument();
    expect(screen.getByText('overview.applications.noResume')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'overview.applications.open' })).toHaveAttribute(
      'href',
      '/applications/a1'
    );
    expect(screen.queryByRole('link', { name: 'overview.applications.resume' })).toBeNull();
    expect(screen.queryByRole('link', { name: /overview\.applications\.answers/ })).toBeNull();
  });

  it('shows what the applications say once one has been sent, and nothing before', async () => {
    state.list.mockResolvedValue([master]);
    const { unmount } = render(<DashboardPage />);
    await screen.findByText('Master');
    expect(screen.queryByText('insights.heading')).toBeNull();
    unmount();

    state.insights.mockResolvedValue({
      ...NO_INSIGHTS,
      total: 6,
      sent: 5,
      replies: 2,
      reply_rate: 40,
      interviews: 1,
      rejections: 3,
      rejections_by_stage: { resume: 3 },
      focus: 'resume',
      top_gaps: [{ keyword: 'Go', count: 4 }],
      waiting: [{ application_id: 'a7', company: 'Globex', role: 'SRE', days: 21 }],
      lessons: [
        {
          application_id: 'a3',
          company: 'Initech',
          role: 'Lead',
          rejection_stage: 'resume',
          lessons: 'Lead with the migration.',
        },
      ],
    });
    render(<DashboardPage />);
    expect(await screen.findByText('insights.heading')).toBeInTheDocument();
    expect(screen.getByText('40%')).toBeInTheDocument();
    // The stage most rejections end at, with the first thing to work on there.
    expect(
      screen.getByText('insights.focusTitle {"count":3,"stage":"rejection.stages.resume"}')
    ).toBeInTheDocument();
    expect(screen.getByText('rejection.guide.resume.1')).toBeInTheDocument();
    expect(screen.getByText('Go')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'SRE, Globex' })).toHaveAttribute(
      'href',
      '/applications/a7'
    );
    expect(screen.getByText('Lead with the migration.')).toBeInTheDocument();
  });

  it('still shows the applications when the career file and insights cannot load', async () => {
    state.list.mockResolvedValue([master]);
    state.overview.mockResolvedValue(overviewOf(application));
    state.profile.mockRejectedValue(new Error('down'));
    state.insights.mockRejectedValue(new Error('down'));
    render(<DashboardPage />);
    expect(await screen.findByText('Platform Engineer @ Acme')).toBeInTheDocument();
    expect(screen.queryByText('overview.loadFailed')).toBeNull();
  });

  it('shows the three steps: one master CV, a new application, the results', async () => {
    state.list.mockResolvedValue([master]);
    state.overview.mockResolvedValue(overviewOf(application));
    render(<DashboardPage />);

    // 1. The one master CV, with no way to add a second.
    expect(await screen.findByText('Master')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'overview.master.open' })).toHaveAttribute(
      'href',
      '/profile'
    );
    // It is the record resumes are cut from: this card leads to its page, where it is
    // read, added to and downloaded. Nothing here exports it or opens the resume editor.
    const masterSection = screen.getByRole('region', { name: 'overview.master.heading' });
    expect(
      within(masterSection)
        .getAllByRole('link')
        .map((link) => link.getAttribute('href'))
    ).toEqual(['/profile']);
    expect(within(masterSection).queryByText(/download/i)).toBeNull();
    expect(
      within(masterSection).getByRole('button', { name: 'career.document.replace' })
    ).toBeEnabled();
    expect(screen.queryByRole('button', { name: 'dashboard.addMasterTrack' })).toBeNull();
    expect(screen.queryByText('dashboard.llmNotConfiguredTitle')).toBeNull();

    // What is waiting on the master CV page.
    expect(screen.getByText('career.questions.open {"count":2}')).toBeInTheDocument();

    // 2. A new application starts on the job-and-country page.
    expect(screen.getByRole('link', { name: 'overview.apply.action' })).toHaveAttribute(
      'href',
      '/apply'
    );

    // 3. Each application opens its own page and links to its resume and its answers.
    expect(screen.getByText('Platform Engineer @ Acme')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'overview.applications.open' })).toHaveAttribute(
      'href',
      '/applications/a1'
    );
    expect(screen.getByText(/Acme · Germany/)).toBeInTheDocument();
    // The destination stamp repeats the country, so assistive tech skips it.
    expect(screen.getByText('DE')).toHaveAttribute('aria-hidden', 'true');
    expect(screen.getByText('overview.applications.score {"score":86}')).toBeInTheDocument();
    expect(screen.getByText('tracker.columns.saved')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'overview.applications.resume' })).toHaveAttribute(
      'href',
      '/builder?id=t1'
    );
    expect(
      screen.getByRole('link', { name: 'overview.applications.answersCount {"ready":3,"total":6}' })
    ).toHaveAttribute('href', '/answers?resume=t1');
    expect(screen.getByText('overview.applications.waiting {"count":2}')).toBeInTheDocument();

    // The answers recruiters always ask for.
    expect(screen.getByRole('link', { name: 'overview.faq.open' })).toHaveAttribute(
      'href',
      '/answers'
    );
    expect(screen.getByText('answers.counts.ready {"count":4}')).toBeInTheDocument();
    expect(screen.getByText('answers.counts.needs_input {"count":5}')).toBeInTheDocument();
    expect(screen.queryByText(/answers\.counts\.draft/)).toBeNull();

    // The page ends there: no project branding, version or community links.
    expect(screen.queryByText('Resume Story')).toBeNull();
    expect(screen.queryByRole('link', { name: /community\./ })).toBeNull();
  });

  it('asks for the master CV first, and holds new applications until it exists', async () => {
    state.profile.mockResolvedValue(profileOf(null));
    state.list.mockResolvedValue([]);
    render(<DashboardPage />);

    expect(await screen.findByText('overview.master.emptyTitle')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'overview.apply.action' })).toBeDisabled();
    expect(screen.getByText('overview.apply.needsMaster')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'overview.apply.action' })).toBeNull();
    expect(screen.getByText('overview.applications.emptyTitle')).toBeInTheDocument();

    // Uploading a file is the one way in: nothing sends the user off to their agent.
    expect(screen.getByRole('button', { name: 'career.document.upload' })).toBeEnabled();
    expect(screen.queryByRole('button', { name: 'career.document.noFile' })).toBeNull();
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.queryByText('choice dialog open')).toBeNull();
    expect(screen.queryByText('dashboard.setupRequiredTitle')).toBeNull();
  });

  it('holds new applications while the master CV is still processing', async () => {
    state.profile.mockResolvedValue(profileOf({ ...MASTER_SUMMARY, has_base: false }));
    state.list.mockResolvedValue([{ ...master, processing_status: 'processing' }]);
    render(<DashboardPage />);

    expect(await screen.findByText('dashboard.status.processing')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'overview.apply.action' })).toBeDisabled();
  });

  it('shows applications the agent saves without a reload', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      state.list.mockResolvedValue([master]);
      render(<DashboardPage />);
      await screen.findByText('overview.applications.emptyTitle');
      expect(screen.queryByText('Platform Engineer @ Acme')).toBeNull();

      state.overview.mockResolvedValue(overviewOf(application));
      await act(async () => {
        await vi.advanceTimersByTimeAsync(AGENT_REFRESH_INTERVAL_MS);
      });
      expect(await screen.findByText('Platform Engineer @ Acme')).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it('offers a retry when the applications cannot be loaded', async () => {
    state.list.mockResolvedValue([master]);
    state.overview.mockRejectedValueOnce(new Error('offline'));
    const logged = vi.spyOn(console, 'error').mockImplementation(() => {});
    render(<DashboardPage />);

    expect(await screen.findByText('overview.loadFailed')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'common.retry' }));
    expect(await screen.findByText('Master')).toBeInTheDocument();
    expect(screen.queryByText('overview.loadFailed')).toBeNull();
    logged.mockRestore();
  });

  it('keeps the classic grid, and its setup notice, outside agent mode', async () => {
    state.agentMode = false;
    state.list.mockResolvedValue([]);
    render(<DashboardPage />);

    expect(await screen.findByText('dashboard.setupRequiredTitle')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'dashboard.initializeMasterResume' })).toBeNull();
    expect(screen.queryByText('overview.master.heading')).toBeNull();
  });
});

describe('which home shows before the status has loaded', () => {
  it('reopens the layout shown last time, so a reload does not flash the other one', async () => {
    state.list.mockResolvedValue([master]);
    const first = render(<DashboardPage />);
    await screen.findByText('overview.master.heading');
    first.unmount();

    state.statusLoading = true;
    render(<DashboardPage />);
    expect(await screen.findByText('overview.master.heading')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'dashboard.createResume' })).toBeNull();
  });

  it('shows the classic grid on a first visit while the status loads', async () => {
    state.statusLoading = true;
    state.list.mockResolvedValue([master]);
    render(<DashboardPage />);

    expect(
      await screen.findByRole('button', { name: 'dashboard.createResume' })
    ).toBeInTheDocument();
    expect(screen.queryByText('overview.master.heading')).toBeNull();
  });
});

describe('master resume limit on the classic grid', () => {
  it('offers no second master track when the server keeps one', async () => {
    state.agentMode = false;
    state.llmConfigured = true;
    state.maxMasters = 1;
    state.list.mockResolvedValue([master]);
    render(<DashboardPage />);

    await screen.findByRole('link', { name: 'Master' });
    expect(screen.queryByRole('button', { name: 'dashboard.addMasterTrack' })).toBeNull();
  });

  it('offers another track up to the limit the server reports', async () => {
    state.agentMode = false;
    state.llmConfigured = true;
    state.maxMasters = 3;
    state.list.mockResolvedValue([master]);
    render(<DashboardPage />);

    const add = await screen.findByRole('button', { name: 'dashboard.addMasterTrack' });
    expect(add).toHaveTextContent('dashboard.masterLimitReached {"max":3}');
  });
});
