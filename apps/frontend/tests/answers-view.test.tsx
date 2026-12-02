import { beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { AnswersView } from '@/components/answers/answers-view';
import type { Answer } from '@/lib/api/answers';
import { AGENT_REFRESH_INTERVAL_MS } from '@/hooks/use-agent-refresh';

const api = vi.hoisted(() => ({
  fetchAnswers: vi.fn(),
  fetchOverview: vi.fn(),
  createAnswer: vi.fn(),
  updateAnswer: vi.fn(),
  deleteAnswer: vi.fn(),
  fetchAgentState: vi.fn(),
  startAnswersRun: vi.fn(),
  toastSuccess: vi.fn(),
  toastError: vi.fn(),
  agentMode: true,
}));

const TRANSLATED: Record<string, string> = {
  'answers.questions.salary_expectation': '¿Cuáles son tus expectativas salariales?',
  'answers.questions.why_role': '¿Por qué quieres este puesto, en esta empresa?',
};
vi.mock('@/lib/i18n', () => ({
  useTranslations: () => ({
    // Translates one standard question, and shows every other key with its parameters.
    t: (key: string, params?: Record<string, string | number>) =>
      TRANSLATED[key] ?? (params ? `${key} ${JSON.stringify(params)}` : key),
    locale: 'es',
  }),
}));
vi.mock('@/lib/context/status-cache', () => ({
  useStatusCache: () => ({ status: { agent_mode: api.agentMode }, isLoading: false }),
}));
vi.mock('@/lib/api/answers', async (original) => ({
  ...(await original<typeof import('@/lib/api/answers')>()),
  fetchAnswers: (...args: unknown[]) => api.fetchAnswers(...args),
  fetchOverview: (...args: unknown[]) => api.fetchOverview(...args),
  createAnswer: (...args: unknown[]) => api.createAnswer(...args),
  updateAnswer: (...args: unknown[]) => api.updateAnswer(...args),
  deleteAnswer: (...args: unknown[]) => api.deleteAnswer(...args),
}));
vi.mock('@/lib/api/agent', () => ({
  fetchAgentState: (...args: unknown[]) => api.fetchAgentState(...args),
  startAnswersRun: (...args: unknown[]) => api.startAnswersRun(...args),
}));
vi.mock('@/components/ui/toaster', () => ({
  toast: { success: api.toastSuccess, error: api.toastError },
}));

function answer(overrides: Partial<Answer>): Answer {
  return {
    answer_id: 'a1',
    resume_id: null,
    key: null,
    question: 'Question?',
    answer: '',
    status: 'needs_input',
    position: 0,
    updated_at: '2026-01-01',
    ...overrides,
  };
}

const salary = answer({
  answer_id: 'salary',
  key: 'salary_expectation',
  question: 'What are your salary expectations?',
});
const management = answer({
  answer_id: 'mgmt',
  key: 'management_experience',
  question: 'Briefly describe your managerial experience.',
  answer: 'Built a team of 9.',
  status: 'draft',
  position: 1,
});
const licence = answer({
  answer_id: 'own',
  question: 'Do you hold a driving licence?',
  answer: 'Yes.',
  status: 'ready',
  position: 2,
});

/** Claude Code is on this computer and nobody is listening: a button is enough. */
const AGENT = { listening: false, available: true, auto_start: true, run: null };

const writing = (overrides: Record<string, unknown>) => ({
  run_id: 'run-1',
  task: 'write_answers',
  subject_id: 'reusable',
  status: 'queued',
  worker: null,
  created_at: '2026-12-01T10:00:00Z',
  started_at: null,
  // After every stored answer of these tests was last changed.
  finished_at: overrides.status === 'done' ? '2026-12-01T10:05:00Z' : null,
  summary: null,
  error: null,
  cost_usd: null,
  ...overrides,
});

const card = (question: string) => screen.getByRole('heading', { name: question }).closest('li')!;
const field = (question: string) =>
  screen.getByRole('textbox', { name: `answers.answerLabel ${JSON.stringify({ question })}` });

beforeEach(() => {
  vi.clearAllMocks();
  api.agentMode = true;
  api.fetchAnswers.mockResolvedValue({ resume_id: null, items: [salary, management, licence] });
  api.fetchOverview.mockResolvedValue({ max_master_resumes: 1, faq: {}, applications: [] });
  api.fetchAgentState.mockResolvedValue(AGENT);
  api.startAnswersRun.mockResolvedValue(AGENT);
  window.localStorage.clear();
});

describe('reusable recruiter answers', () => {
  it('lists every question with its state, translating the standard ones', async () => {
    render(<AnswersView resumeId={null} />);

    // A standard question shows in the interface language; one without a translation
    // and the user's own keep their stored wording.
    expect(
      await screen.findByRole('heading', { name: '¿Cuáles son tus expectativas salariales?' })
    ).toBeInTheDocument();
    expect(
      screen.getByRole('heading', { name: 'Briefly describe your managerial experience.' })
    ).toBeInTheDocument();
    expect(
      screen.getByRole('heading', { name: 'Do you hold a driving licence?' })
    ).toBeInTheDocument();
    expect(api.fetchAnswers).toHaveBeenCalledWith(null);
    expect(api.fetchOverview).not.toHaveBeenCalled();

    expect(screen.getByRole('heading', { level: 1, name: 'answers.title' })).toBeInTheDocument();
    expect(screen.getByText('answers.counts.ready {"count":1}')).toBeInTheDocument();
    expect(screen.getByText('answers.counts.draft {"count":1}')).toBeInTheDocument();
    expect(screen.getByText('answers.counts.needs_input {"count":1}')).toBeInTheDocument();

    const waiting = card('¿Cuáles son tus expectativas salariales?');
    expect(within(waiting).getByText('answers.status.needs_input')).toBeInTheDocument();
    expect(within(waiting).queryByText('answers.draftHint')).toBeNull();
    const draft = card('Briefly describe your managerial experience.');
    expect(within(draft).getByText('answers.status.draft')).toBeInTheDocument();
    expect(within(draft).getByText('answers.draftHint')).toBeInTheDocument();
    const ready = card('Do you hold a driving licence?');
    expect(within(ready).getByText('answers.status.ready')).toBeInTheDocument();
    expect(within(ready).queryByText(/Hint/)).toBeNull();
  });

  it('saves an edited answer and shows the state the server returns', async () => {
    api.updateAnswer.mockResolvedValue({ ...salary, answer: 'EUR 150,000', status: 'ready' });
    render(<AnswersView resumeId={null} />);
    const question = '¿Cuáles son tus expectativas salariales?';
    await screen.findByRole('heading', { name: question });

    const save = within(card(question)).getByRole('button', { name: 'answers.save' });
    expect(save).toBeDisabled();
    fireEvent.change(field(question), { target: { value: 'EUR 150,000' } });
    expect(save).toBeEnabled();
    await act(async () => save.click());

    expect(api.updateAnswer).toHaveBeenCalledWith('salary', { answer: 'EUR 150,000' });
    expect(within(card(question)).getByText('answers.status.ready')).toBeInTheDocument();
    expect(field(question)).toHaveValue('EUR 150,000');
    expect(within(card(question)).getByRole('button', { name: 'answers.save' })).toBeDisabled();
    expect(api.toastSuccess).toHaveBeenCalledWith('answers.saved');
  });

  it('keeps the typed text and says so when a save fails', async () => {
    api.updateAnswer.mockRejectedValue(new Error('offline'));
    const logged = vi.spyOn(console, 'error').mockImplementation(() => {});
    render(<AnswersView resumeId={null} />);
    const question = 'Do you hold a driving licence?';
    await screen.findByRole('heading', { name: question });

    fireEvent.change(field(question), { target: { value: 'Yes, category B.' } });
    await act(async () =>
      within(card(question)).getByRole('button', { name: 'answers.save' }).click()
    );

    expect(api.toastError).toHaveBeenCalledWith('answers.saveFailed');
    expect(field(question)).toHaveValue('Yes, category B.');
    expect(within(card(question)).getByRole('button', { name: 'answers.save' })).toBeEnabled();
    logged.mockRestore();
  });

  it('marks an unchanged draft ready, and offers that only for drafts', async () => {
    api.updateAnswer.mockResolvedValue({ ...management, status: 'ready' });
    render(<AnswersView resumeId={null} />);
    const question = 'Briefly describe your managerial experience.';
    await screen.findByRole('heading', { name: question });
    expect(screen.getAllByRole('button', { name: 'answers.confirm' })).toHaveLength(1);

    await act(async () =>
      within(card(question)).getByRole('button', { name: 'answers.confirm' }).click()
    );
    expect(api.updateAnswer).toHaveBeenCalledWith('mgmt', { status: 'ready' });
    expect(within(card(question)).getByText('answers.status.ready')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'answers.confirm' })).toBeNull();
  });

  it('copies an answer as it reads on screen, and has nothing to copy for an empty one', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText } });
    render(<AnswersView resumeId={null} />);
    await screen.findByRole('heading', { name: 'Do you hold a driving licence?' });

    expect(
      within(card('¿Cuáles son tus expectativas salariales?')).getByRole('button', {
        name: 'answers.copy',
      })
    ).toBeDisabled();
    await act(async () =>
      within(card('Do you hold a driving licence?'))
        .getByRole('button', { name: 'answers.copy' })
        .click()
    );
    expect(writeText).toHaveBeenCalledWith('Yes.');
    expect(api.toastSuccess).toHaveBeenCalledWith('answers.copied');
  });

  it('adds a question the user types', async () => {
    const created = answer({ answer_id: 'new', question: 'Are you open to travel?', position: 3 });
    api.createAnswer.mockResolvedValue(created);
    render(<AnswersView resumeId={null} />);
    await screen.findByRole('heading', { name: 'Do you hold a driving licence?' });

    const add = screen.getByRole('button', { name: 'answers.add' });
    expect(add).toBeDisabled();
    fireEvent.change(screen.getByRole('textbox', { name: 'answers.addLabel' }), {
      target: { value: '  Are you open to travel?  ' },
    });
    await act(async () => add.click());

    expect(api.createAnswer).toHaveBeenCalledWith('Are you open to travel?', null);
    expect(screen.getByRole('heading', { name: 'Are you open to travel?' })).toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: 'answers.addLabel' })).toHaveValue('');
  });

  it('deletes a question only after the user confirms', async () => {
    api.deleteAnswer.mockResolvedValue(undefined);
    render(<AnswersView resumeId={null} />);
    const question = 'Do you hold a driving licence?';
    await screen.findByRole('heading', { name: question });

    fireEvent.click(within(card(question)).getByRole('button', { name: 'answers.delete' }));
    const dialog = screen.getByRole('dialog', { name: 'answers.deleteTitle' });
    expect(api.deleteAnswer).not.toHaveBeenCalled();
    await act(async () => within(dialog).getByRole('button', { name: 'answers.delete' }).click());

    expect(api.deleteAnswer).toHaveBeenCalledWith('own');
    await waitFor(() => expect(screen.queryByRole('heading', { name: question })).toBeNull());
    expect(api.toastSuccess).toHaveBeenCalledWith('answers.deleted');
  });

  it('shows what the agent saves without a reload, and never over text being typed', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      render(<AnswersView resumeId={null} />);
      const question = '¿Cuáles son tus expectativas salariales?';
      await screen.findByRole('heading', { name: question });
      fireEvent.change(field(question), { target: { value: 'My own number' } });

      api.fetchAnswers.mockResolvedValue({
        resume_id: null,
        items: [
          { ...salary, answer: 'EUR 60,000 to 70,000', status: 'draft' },
          { ...management, answer: 'Built and led a team of 9.' },
          licence,
        ],
      });
      await act(async () => {
        await vi.advanceTimersByTimeAsync(AGENT_REFRESH_INTERVAL_MS);
      });

      expect(field('Briefly describe your managerial experience.')).toHaveValue(
        'Built and led a team of 9.'
      );
      expect(field(question)).toHaveValue('My own number');
      expect(within(card(question)).getByText('answers.status.draft')).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it('has the empty answers written through the queue, with nothing to copy', async () => {
    render(<AnswersView resumeId={null} />);
    await screen.findByRole('heading', { name: 'Do you hold a driving licence?' });
    expect(api.fetchAnswers).toHaveBeenCalledTimes(1);

    // One answer is empty, so there is something to fill in.
    fireEvent.click(screen.getByRole('button', { name: 'answers.fill' }));

    // The reusable list, not one application's; then the page reloads to show who has it.
    await waitFor(() => expect(api.startAnswersRun).toHaveBeenCalledWith(null));
    await waitFor(() => expect(api.fetchAnswers).toHaveBeenCalledTimes(2));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.queryByRole('button', { name: /prompt/i })).toBeNull();
  });

  it('offers the button in agent mode only, and only while an answer is empty', async () => {
    api.fetchAnswers.mockResolvedValue({ resume_id: null, items: [management, licence] });
    const full = render(<AnswersView resumeId={null} />);
    await screen.findByRole('heading', { name: 'Do you hold a driving licence?' });
    expect(screen.queryByRole('button', { name: 'answers.fill' })).toBeNull();
    full.unmount();

    api.agentMode = false;
    api.fetchAnswers.mockResolvedValue({ resume_id: null, items: [salary, management, licence] });
    render(<AnswersView resumeId={null} />);
    await screen.findByRole('heading', { name: 'Do you hold a driving licence?' });
    expect(screen.queryByRole('button', { name: 'answers.fill' })).toBeNull();
    // Without an agent nobody is asked who could take the work.
    expect(api.fetchAgentState).toHaveBeenCalledTimes(1);
  });

  it('says where the writing is, and holds the button while it is open', async () => {
    api.fetchAnswers.mockResolvedValue({
      resume_id: null,
      items: [salary, management, licence],
      agent_run: writing({ status: 'running', worker: 'app' }),
    });
    const running = render(<AnswersView resumeId={null} />);
    expect(await screen.findByText('agentRun.answers.running')).toBeInTheDocument();
    expect(screen.getByText('agentRun.answers.body')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'answers.fillRunning' })).toBeDisabled();
    running.unmount();

    // Waiting with Claude Code on this computer: it can be started from here.
    api.fetchAnswers.mockResolvedValue({
      resume_id: null,
      items: [salary, management, licence],
      agent_run: writing({ status: 'queued' }),
    });
    render(<AnswersView resumeId={null} />);
    expect(await screen.findByText('agentRun.answers.queuedStart')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'agentRun.queued.short' })).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: 'agentRun.startApp' }));
    await waitFor(() => expect(api.startAnswersRun).toHaveBeenCalledWith(null));
  });

  it("shows the agent's report, and the reason with a retry when it failed", async () => {
    api.fetchAnswers.mockResolvedValue({
      resume_id: null,
      items: [salary, management, licence],
      agent_run: writing({ status: 'done', summary: 'Wrote 5 answers.\nOne waits for you.' }),
    });
    const done = render(<AnswersView resumeId={null} />);
    const report = (await screen.findByText('agentRun.answers.done')).closest(
      '[role="status"]'
    ) as HTMLElement;
    expect(within(report).getByText(/Wrote 5 answers\./)).toBeInTheDocument();
    // The answer it left empty is one only the user can give: it is not offered again.
    expect(screen.queryByRole('button', { name: 'answers.fill' })).toBeNull();
    done.unmount();

    // A question added after that run is new work, so the button is back.
    api.fetchAnswers.mockResolvedValue({
      resume_id: null,
      items: [
        salary,
        management,
        licence,
        answer({ answer_id: 'new', question: 'Why now?', updated_at: '2026-12-02T09:00:00Z' }),
      ],
      agent_run: writing({ status: 'done', summary: 'Wrote 5 answers.' }),
    });
    const later = render(<AnswersView resumeId={null} />);
    await screen.findByRole('heading', { name: 'Why now?' });
    expect(screen.getByRole('button', { name: 'answers.fill' })).toBeEnabled();
    later.unmount();

    api.fetchAnswers.mockResolvedValue({
      resume_id: null,
      items: [salary, management, licence],
      agent_run: writing({ status: 'failed', error: 'The run reached its spending limit.' }),
    });
    render(<AnswersView resumeId={null} />);
    const failed = (await screen.findByText('agentRun.answers.failed')).closest(
      '[role="alert"]'
    ) as HTMLElement;
    expect(within(failed).getByText('The run reached its spending limit.')).toBeInTheDocument();
    fireEvent.click(within(failed).getByRole('button', { name: 'agentRun.failed.retry' }));
    await waitFor(() => expect(api.startAnswersRun).toHaveBeenCalledTimes(1));
  });

  it("gives the server's reason when the writing cannot be started", async () => {
    api.startAnswersRun.mockRejectedValue(new Error('Upload your master CV first.'));
    render(<AnswersView resumeId={null} />);
    await screen.findByRole('heading', { name: 'Do you hold a driving licence?' });

    fireEvent.click(screen.getByRole('button', { name: 'answers.fill' }));

    expect(await screen.findByText('Upload your master CV first.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'answers.fill' })).toBeEnabled();
  });

  it('offers a retry when the answers cannot be loaded', async () => {
    api.fetchAnswers.mockRejectedValueOnce(new Error('offline'));
    const logged = vi.spyOn(console, 'error').mockImplementation(() => {});
    render(<AnswersView resumeId={null} />);

    expect(await screen.findByText('answers.loadFailed')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'common.retry' }));
    expect(
      await screen.findByRole('heading', { name: 'Do you hold a driving licence?' })
    ).toBeInTheDocument();
    expect(screen.queryByText('answers.loadFailed')).toBeNull();
    logged.mockRestore();
  });
});

describe('answers of one application', () => {
  it("has one application's empty answers written for its own resume", async () => {
    const why = answer({
      answer_id: 'w1',
      resume_id: 't1',
      key: 'why_country',
      question: 'Why do you want to move to the country of this job?',
    });
    api.fetchAnswers.mockResolvedValue({ resume_id: 't1', items: [why] });
    render(<AnswersView resumeId="t1" />);
    await screen.findByRole('heading', {
      name: 'Why do you want to move to the country of this job?',
    });

    fireEvent.click(screen.getByRole('button', { name: 'answers.fill' }));

    await waitFor(() => expect(api.startAnswersRun).toHaveBeenCalledWith('t1'));
  });

  it('loads that application, names it and links to its resume', async () => {
    const forJob = answer({
      answer_id: 'j1',
      resume_id: 't1',
      key: 'salary_expectation',
      question: 'Which yearly salary do you expect, in EUR?',
      answer: 'EUR 60,000 to 70,000',
      status: 'draft',
    });
    api.fetchAnswers.mockResolvedValue({ resume_id: 't1', items: [forJob] });
    api.fetchOverview.mockResolvedValue({
      max_master_resumes: 1,
      faq: {},
      applications: [
        {
          resume_id: 't1',
          title: 'Platform Engineer @ Acme',
          role: 'Platform Engineer',
          country: 'Germany',
        },
      ],
    });
    render(<AnswersView resumeId="t1" />);

    // The wording the recruiter used is kept, even for a standard question.
    expect(
      await screen.findByRole('heading', {
        name: 'Which yearly salary do you expect, in EUR?',
      })
    ).toBeInTheDocument();
    expect(api.fetchAnswers).toHaveBeenCalledWith('t1');
    expect(
      screen.getByRole('heading', { level: 1, name: 'answers.applicationTitle' })
    ).toBeInTheDocument();
    expect(await screen.findByText(/Platform Engineer @ Acme · Germany/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'answers.openResume' })).toHaveAttribute(
      'href',
      '/builder?id=t1'
    );

    api.createAnswer.mockResolvedValue(
      answer({ answer_id: 'j2', resume_id: 't1', question: 'Why us?' })
    );
    fireEvent.change(screen.getByRole('textbox', { name: 'answers.addLabel' }), {
      target: { value: 'Why us?' },
    });
    await act(async () => screen.getByRole('button', { name: 'answers.add' }).click());
    expect(api.createAnswer).toHaveBeenCalledWith('Why us?', 't1');
  });

  it('says so when the application has no answers yet', async () => {
    api.fetchAnswers.mockResolvedValue({ resume_id: 't1', items: [] });
    render(<AnswersView resumeId="t1" />);

    expect(await screen.findByText('answers.emptyTitle')).toBeInTheDocument();
    expect(screen.getByText(/answers\.applicationSubtitle/)).toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: 'answers.addLabel' })).toBeInTheDocument();
  });

  it('translates a standard question it started with, and keeps a reworded one as written', async () => {
    api.fetchAnswers.mockResolvedValue({
      resume_id: 't1',
      items: [
        answer({
          answer_id: 'j1',
          resume_id: 't1',
          key: 'why_role',
          question: 'Why do you want this role, at this company?',
          status: 'needs_input',
        }),
        answer({
          answer_id: 'j2',
          resume_id: 't1',
          key: 'work_authorization',
          question: 'Do you need a Blue Card to work in Germany?',
          status: 'needs_input',
        }),
      ],
    });
    api.fetchOverview.mockResolvedValue({ max_master_resumes: 1, faq: {}, applications: [] });
    render(<AnswersView resumeId="t1" />);
    expect(
      await screen.findByRole('heading', { name: '¿Por qué quieres este puesto, en esta empresa?' })
    ).toBeInTheDocument();
    expect(
      screen.getByRole('heading', { name: 'Do you need a Blue Card to work in Germany?' })
    ).toBeInTheDocument();
  });

  it('shows a fact about the user from the master CV instead of asking for it again', async () => {
    api.fetchAnswers.mockResolvedValue({
      resume_id: 't1',
      items: [
        answer({
          answer_id: 'j1',
          resume_id: 't1',
          key: 'notice_period',
          question: 'When can you start?',
          answer: 'Two months',
          status: 'ready',
          from_master: true,
        }),
      ],
      about_you: [
        { key: 'languages', question: 'Which languages?', answer: 'English (native)' },
        { key: 'current_compensation', question: 'Current pay?', answer: '' },
      ],
    });
    api.fetchOverview.mockResolvedValue({ max_master_resumes: 1, faq: {}, applications: [] });
    render(<AnswersView resumeId="t1" />);

    // A question this application's form asked, answered from the master CV.
    const row = (await screen.findByRole('heading', { name: 'When can you start?' })).closest(
      'li'
    ) as HTMLElement;
    expect(within(row).getByText('answers.fromMaster')).toBeInTheDocument();
    expect(within(row).getByText('answers.fromMasterHint')).toBeInTheDocument();
    expect(within(row).getByRole('textbox')).toHaveValue('Two months');

    // The other facts a recruiter asks for, read-only, with the way to change them.
    const block = screen.getByRole('region', { name: 'answers.aboutYou.title' });
    expect(within(block).getByText('career.about.languages')).toBeInTheDocument();
    expect(within(block).getByText('English (native)')).toBeInTheDocument();
    expect(within(block).getByText('answers.aboutYou.missing')).toBeInTheDocument();
    expect(within(block).queryByRole('textbox')).toBeNull();
    // Only an answered fact can be copied.
    expect(within(block).getAllByRole('button', { name: 'answers.copy' })).toHaveLength(1);
    expect(within(block).getByRole('link', { name: 'answers.aboutYou.edit' })).toHaveAttribute(
      'href',
      '/profile'
    );
  });
});

describe('where the other questions live', () => {
  it('says on the reusable list that salary is per job and facts are in the master CV', async () => {
    api.fetchAnswers.mockResolvedValue({ resume_id: null, items: [] });
    render(<AnswersView resumeId={null} />);
    expect(await screen.findByText('answers.elsewhere')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'answers.elsewhereLink' })).toHaveAttribute(
      'href',
      '/profile'
    );
    // The block of facts belongs to an application, not to this list.
    expect(screen.queryByRole('region', { name: 'answers.aboutYou.title' })).toBeNull();
  });
});
