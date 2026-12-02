import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { CareerFileView } from '@/components/profile/career-file-view';
import type { AgentState } from '@/lib/api/agent';
import type { MasterCv, Profile, ProfileDocument, ProfileQuestion } from '@/lib/api/profile';

const api = vi.hoisted(() => ({
  profile: vi.fn(),
  master: vi.fn(),
  uploadMaster: vi.fn(),
  downloadPdf: vi.fn(),
  saveFile: vi.fn(),
  upload: vi.fn(),
  addText: vi.fn(),
  deleteDocument: vi.fn(),
  addQuestion: vi.fn(),
  updateQuestion: vi.fn(),
  deleteQuestion: vi.fn(),
  agent: vi.fn(),
  startReview: vi.fn(),
  startRound: vi.fn(),
  setAutoStart: vi.fn(),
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
vi.mock('@/lib/api/profile', async (original) => ({
  ...(await original<typeof import('@/lib/api/profile')>()),
  fetchProfile: (...args: unknown[]) => api.profile(...args),
  fetchMasterCv: (...args: unknown[]) => api.master(...args),
  uploadMasterCv: (...args: unknown[]) => api.uploadMaster(...args),
  downloadMasterCvPdf: (...args: unknown[]) => api.downloadPdf(...args),
  uploadProfileDocuments: (...args: unknown[]) => api.upload(...args),
  addProfileText: (...args: unknown[]) => api.addText(...args),
  deleteProfileDocument: (...args: unknown[]) => api.deleteDocument(...args),
  addProfileQuestion: (...args: unknown[]) => api.addQuestion(...args),
  updateProfileQuestion: (...args: unknown[]) => api.updateQuestion(...args),
  deleteProfileQuestion: (...args: unknown[]) => api.deleteQuestion(...args),
}));

vi.mock('@/lib/utils/download', async (original) => ({
  ...(await original<typeof import('@/lib/utils/download')>()),
  downloadBlobAsFile: (...args: unknown[]) => api.saveFile(...args),
}));

vi.mock('@/lib/api/agent', () => ({
  fetchAgentState: (...args: unknown[]) => api.agent(...args),
  startMasterReview: (...args: unknown[]) => api.startReview(...args),
  startQuestionRound: (...args: unknown[]) => api.startRound(...args),
  setAutoStart: (...args: unknown[]) => api.setAutoStart(...args),
}));

/** No agent session is listening, and the app cannot start one itself. */
const NO_RUNNER: AgentState = { listening: false, available: false, auto_start: true, run: null };
/** The app can start Claude Code itself. */
const RUNNER: AgentState = { ...NO_RUNNER, available: true };
const TASK: NonNullable<AgentState['run']> = {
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
const RUNNING: AgentState = { ...RUNNER, run: TASK };

const MASTER: MasterCv = {
  resume_id: 'm1',
  title: 'Ada Lovelace master CV',
  filename: 'master.md',
  characters: 30485,
  updated_at: '2026-11-28T09:00:00Z',
  has_document: true,
  has_base: true,
  content: '# Ada Lovelace\n\n## ROLES\n\nRan the platform team of 9.',
};

const doc = (overrides: Partial<ProfileDocument> = {}): ProfileDocument => ({
  document_id: 'd1',
  kind: 'resume',
  title: 'CV 2022',
  filename: 'cv-2022.pdf',
  characters: 4200,
  excerpt: 'Head of Platform at Acme.',
  created_at: '2026-01-01',
  ...overrides,
});

const question = (overrides: Partial<ProfileQuestion> = {}): ProfileQuestion => ({
  question_id: 'q1',
  topic: 'Security',
  question: 'What did you own in the warehouse move?',
  answer: '',
  status: 'open',
  source: 'agent',
  job_id: null,
  position: 0,
  updated_at: '2026-01-02',
  ...overrides,
});

const profileOf = (documents: ProfileDocument[], questions: ProfileQuestion[]): Profile => ({
  master: null,
  documents,
  questions,
  counts: {
    documents: documents.length,
    questions: questions.length,
    open: questions.filter((item) => item.status === 'open').length,
    answered: questions.filter((item) => item.status === 'answered').length,
    merged: questions.filter((item) => item.status === 'merged').length,
  },
});

beforeEach(() => {
  vi.clearAllMocks();
  api.agentMode = true;
  api.master.mockResolvedValue(MASTER);
  api.profile.mockResolvedValue(profileOf([], []));
  api.agent.mockResolvedValue(NO_RUNNER);
});

describe('the master CV document', () => {
  it('shows the document to read, and never opens it in the resume editor', async () => {
    render(<CareerFileView />);
    const view = await screen.findByRole('region', { name: 'career.document.viewLabel' });
    expect(within(view).getByRole('heading', { name: 'Ada Lovelace' })).toBeInTheDocument();
    expect(within(view).getByText('Ran the platform team of 9.')).toBeInTheDocument();
    expect(screen.getByText('Ada Lovelace master CV')).toBeInTheDocument();
    expect(screen.getByText('career.document.about')).toBeInTheDocument();
    // It is downloaded as it is: nothing leads to the editor, where a design is chosen.
    expect(
      screen
        .getAllByRole('link')
        .map((link) => link.getAttribute('href'))
        .filter((href) => /builder|resumes\/|pdf/.test(href ?? ''))
    ).toEqual([]);
  });

  it('downloads the document as a PDF named after it', async () => {
    const pdf = new Blob(['%PDF'], { type: 'application/pdf' });
    api.downloadPdf.mockResolvedValue(pdf);
    render(<CareerFileView />);

    fireEvent.click(await screen.findByRole('button', { name: 'career.document.downloadPdf' }));

    await waitFor(() =>
      expect(api.saveFile).toHaveBeenCalledWith(pdf, 'Ada Lovelace master CV.pdf')
    );
    expect(api.downloadPdf).toHaveBeenCalledTimes(1);
  });

  it('says so when the PDF cannot be made, and saves nothing', async () => {
    api.downloadPdf.mockRejectedValue(new Error('The print page failed to load.'));
    vi.spyOn(console, 'error').mockImplementation(() => {});
    render(<CareerFileView />);

    fireEvent.click(await screen.findByRole('button', { name: 'career.document.downloadPdf' }));

    expect(await screen.findByText('career.document.downloadFailed')).toBeInTheDocument();
    expect(api.saveFile).not.toHaveBeenCalled();
    // The button is ready for another try.
    expect(screen.getByRole('button', { name: 'career.document.downloadPdf' })).toBeEnabled();
  });

  it('downloads the document text as a file that can be uploaded again', async () => {
    render(<CareerFileView />);

    fireEvent.click(await screen.findByRole('button', { name: 'career.document.downloadText' }));

    expect(api.saveFile).toHaveBeenCalledTimes(1);
    const [file, name] = api.saveFile.mock.calls[0] as [Blob, string];
    expect(name).toBe('Ada Lovelace master CV.md');
    expect(file.type).toBe('text/markdown;charset=utf-8');
    expect(await file.text()).toBe(MASTER.content);
    // The text is already on the page: nothing is fetched for it.
    expect(api.downloadPdf).not.toHaveBeenCalled();
  });

  it('offers no download before there is a document', async () => {
    api.master.mockResolvedValue(null);
    render(<CareerFileView />);

    await screen.findByText('career.document.emptyTitle');
    expect(screen.queryByRole('button', { name: 'career.document.downloadPdf' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'career.document.downloadText' })).toBeNull();
  });

  it('opens the whole document and folds it again', async () => {
    render(<CareerFileView />);
    const view = await screen.findByRole('region', { name: 'career.document.viewLabel' });
    expect(view).toHaveClass('max-h-[32rem]');
    fireEvent.click(screen.getByRole('button', { name: 'career.document.showAll' }));
    expect(view).not.toHaveClass('max-h-[32rem]');
    fireEvent.click(screen.getByRole('button', { name: 'career.document.showLess' }));
    expect(view).toHaveClass('max-h-[32rem]');
  });

  it('takes a new version and says the earlier one was kept', async () => {
    api.uploadMaster.mockResolvedValue({ master: MASTER, replaced: true, questions_added: 3 });
    render(<CareerFileView />);
    await screen.findByRole('region', { name: 'career.document.viewLabel' });
    const file = new File(['# v2'], 'master-v2.md', { type: 'text/markdown' });
    fireEvent.change(screen.getByLabelText('career.document.replace', { selector: 'input' }), {
      target: { files: [file] },
    });
    await waitFor(() => expect(api.uploadMaster).toHaveBeenCalledWith(file));
    expect(await screen.findByText('career.document.replaced')).toBeInTheDocument();
    expect(screen.getByText('career.document.questionsFound {"count":3}')).toBeInTheDocument();
    // The resumes were cut from the earlier text, and the page says so.
    expect(screen.getByText('career.document.replacedAgent')).toBeInTheDocument();
    // The page reloads to show the new text.
    expect(api.master).toHaveBeenCalledTimes(2);
  });

  it('offers the upload when there is no master CV, and nothing that sends the user elsewhere', async () => {
    api.master.mockResolvedValue(null);
    api.uploadMaster.mockResolvedValue({ master: MASTER, replaced: false, questions_added: 0 });
    render(<CareerFileView />);
    expect(await screen.findByText('career.document.emptyTitle')).toBeInTheDocument();
    const input = screen.getByLabelText('career.document.upload', { selector: 'input' });
    expect(input).toHaveAttribute('accept', '.pdf,.docx,.md,.markdown,.txt');
    expect(input).not.toHaveAttribute('multiple');
    const file = new File(['x'], 'cv.pdf', { type: 'application/pdf' });
    fireEvent.change(input, { target: { files: [file] } });
    await waitFor(() => expect(api.uploadMaster).toHaveBeenCalledWith(file));

    // The upload is the one way in: no button opens a prompt for an agent.
    expect(screen.queryByRole('button', { name: 'career.document.noFile' })).toBeNull();
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it("shows the server's reason when a file cannot be read", async () => {
    api.master.mockResolvedValue(null);
    api.uploadMaster.mockRejectedValue(new Error('No text was found in this file.'));
    render(<CareerFileView />);
    await screen.findByText('career.document.emptyTitle');
    fireEvent.change(screen.getByLabelText('career.document.upload', { selector: 'input' }), {
      target: { files: [new File([''], 'scan.pdf')] },
    });
    expect(await screen.findByText('No text was found in this file.')).toBeInTheDocument();
  });

  it('says when the document has not been read into the resumes yet, and how to fix it', async () => {
    api.master.mockResolvedValue({ ...MASTER, has_base: false });
    const { unmount } = render(<CareerFileView />);
    // It is handed to the agent from here, with one button and nothing to copy.
    expect(await screen.findByText('overview.master.notRead')).toBeInTheDocument();
    expect(screen.getByText('agentRun.notRead')).toBeInTheDocument();
    const alert = screen.getByText('overview.master.notRead').closest('[role="status"]');
    expect(
      within(alert as HTMLElement).getByRole('button', { name: 'agentRun.start' })
    ).toBeEnabled();
    expect(within(alert as HTMLElement).getAllByRole('button')).toHaveLength(1);
    unmount();

    // Without an agent there is no prompt to hand over; the text says what to check.
    api.agentMode = false;
    render(<CareerFileView />);
    expect(await screen.findByText('career.document.needsBaseModel')).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.queryByRole('button', { name: 'agentRun.start' })).toBeNull();
  });

  it('says the agent is reading a new version instead of asking for a prompt', async () => {
    api.agent.mockResolvedValueOnce(RUNNER).mockResolvedValue(RUNNING);
    api.uploadMaster.mockResolvedValue({
      master: MASTER,
      replaced: true,
      questions_added: 0,
      review_started: true,
    });
    render(<CareerFileView />);
    await screen.findByRole('region', { name: 'career.document.viewLabel' });
    expect(screen.queryByText('agentRun.running.title')).toBeNull();

    fireEvent.change(screen.getByLabelText('career.document.replace', { selector: 'input' }), {
      target: { files: [new File(['# v2'], 'master-v2.md', { type: 'text/markdown' })] },
    });

    expect(await screen.findByText('agentRun.running.title')).toBeInTheDocument();
    expect(screen.getByText('agentRun.running.body')).toBeInTheDocument();
    // Nothing is left for the user to carry over by hand.
    expect(screen.queryByText('career.document.replacedAgent')).toBeNull();
    expect(screen.queryByRole('dialog')).toBeNull();
    // A second read cannot be started on top of the one under way.
    expect(screen.getByRole('button', { name: 'agentRun.running.short' })).toBeDisabled();
  });

  it('starts a read by hand, and switches the automatic one off', async () => {
    api.agent.mockResolvedValue(RUNNER);
    api.startReview.mockResolvedValue(RUNNING);
    api.setAutoStart.mockResolvedValue({ ...RUNNER, auto_start: false });
    render(<CareerFileView />);
    const step = (await screen.findByRole('heading', { name: 'career.master.heading' })).closest(
      'section'
    ) as HTMLElement;

    fireEvent.click(within(step).getByRole('button', { name: 'agentRun.start' }));
    await waitFor(() => expect(api.startReview).toHaveBeenCalledTimes(1));
    // The button is the whole hand-over: no prompt box opens beside it.
    expect(screen.queryByRole('dialog')).toBeNull();

    const toggle = within(step).getByRole('switch', { name: /agentRun\.auto\.label/ });
    expect(toggle).toBeChecked();
    fireEvent.click(toggle);
    await waitFor(() => expect(api.setAutoStart).toHaveBeenCalledWith(false));
    expect(toggle).not.toBeChecked();
  });

  it('keeps the switch as it was when the setting cannot be saved', async () => {
    api.agent.mockResolvedValue(RUNNER);
    api.setAutoStart.mockRejectedValue(new Error('offline'));
    const logged = vi.spyOn(console, 'error').mockImplementation(() => {});
    render(<CareerFileView />);
    const toggle = await screen.findByRole('switch', { name: /agentRun\.auto\.label/ });

    fireEvent.click(toggle);

    expect(await screen.findByText('agentRun.auto.saveFailed')).toBeInTheDocument();
    expect(toggle).toBeChecked();
    logged.mockRestore();
  });

  it('queues the read for an agent session where the app cannot start an agent itself', async () => {
    const queued: AgentState = {
      ...NO_RUNNER,
      run: { ...TASK, status: 'queued', worker: null, started_at: null },
    };
    api.agent.mockResolvedValueOnce(NO_RUNNER).mockResolvedValue(queued);
    api.startReview.mockResolvedValue(queued);
    render(<CareerFileView />);
    const step = (await screen.findByRole('heading', { name: 'career.master.heading' })).closest(
      'section'
    ) as HTMLElement;
    // Nothing to switch: there is no agent the app could start.
    expect(screen.queryByRole('switch', { name: /agentRun\.auto\.label/ })).toBeNull();

    fireEvent.click(within(step).getByRole('button', { name: 'agentRun.start' }));
    await waitFor(() => expect(api.startReview).toHaveBeenCalledTimes(1));

    // It waits for a session, and the page says what to do and that nothing is lost.
    const note = (await screen.findByText('agentRun.queued.title')).closest(
      '[role="status"]'
    ) as HTMLElement;
    expect(within(note).getByText('agentRun.queued.body')).toBeInTheDocument();
    expect(within(note).queryByRole('button', { name: 'agentRun.startApp' })).toBeNull();
    // Nothing here can start it, so the note has no button at all: it waits.
    expect(within(note).queryByRole('button')).toBeNull();
    expect(within(step).getByRole('button', { name: 'agentRun.queued.short' })).toBeDisabled();
  });

  it('says a listening agent session is picking the read up', async () => {
    api.agent.mockResolvedValue({
      ...NO_RUNNER,
      listening: true,
      run: { ...TASK, status: 'queued', worker: null, started_at: null },
    });
    render(<CareerFileView />);
    expect(await screen.findByText('agentRun.queued.pickingUp')).toBeInTheDocument();
    // No call to action: the session takes it on its own.
    expect(screen.queryByText('agentRun.queued.title')).toBeNull();
    expect(screen.queryByRole('button', { name: 'agentRun.startApp' })).toBeNull();
  });

  it('offers Claude Code for a queued read when no session is open', async () => {
    api.agent.mockResolvedValue({
      ...RUNNER,
      auto_start: false,
      run: { ...TASK, status: 'queued', worker: null, started_at: null },
    });
    api.startReview.mockResolvedValue(RUNNING);
    render(<CareerFileView />);
    const note = (await screen.findByText('agentRun.queued.title')).closest(
      '[role="status"]'
    ) as HTMLElement;
    fireEvent.click(within(note).getByRole('button', { name: 'agentRun.startApp' }));
    await waitFor(() => expect(api.startReview).toHaveBeenCalledTimes(1));
  });

  it('invites an upload for a master CV that was built in the app without a document', async () => {
    api.master.mockResolvedValue({ ...MASTER, has_document: false, content: '' });
    render(<CareerFileView />);
    expect(await screen.findByText('career.document.noDocumentTitle')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'career.document.upload' })).toBeEnabled();
    // It already exists, so the agent is not asked to create another.
    expect(screen.queryByRole('button', { name: 'career.document.noFile' })).toBeNull();
  });
});

describe('pending questions', () => {
  it('groups questions by topic with the open ones first, and an answer refreshes the document', async () => {
    api.profile.mockResolvedValue(
      profileOf(
        [],
        [
          question({ question_id: 'q0', status: 'merged', answer: 'Done.', question: 'Old one?' }),
          question(),
          question({ question_id: 'q2', topic: 'Projects', question: 'Proudest project?' }),
        ]
      )
    );
    api.updateQuestion.mockResolvedValue(question({ answer: 'x', status: 'answered' }));
    render(<CareerFileView />);
    expect(await screen.findByText('career.questions.addsHint')).toBeInTheDocument();
    const security = (await screen.findByRole('heading', { name: 'Security' })).parentElement!;
    const cards = within(security).getAllByRole('listitem');
    expect(within(cards[0]).getByText('career.questionStatus.open')).toBeInTheDocument();
    expect(within(cards[1]).getByText('career.questionStatus.merged')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Projects' })).toBeInTheDocument();
    expect(screen.getByText('career.questions.open {"count":2}')).toBeInTheDocument();

    const save = within(cards[0]).getByRole('button', { name: 'career.saveAnswer' });
    expect(save).toBeDisabled();
    fireEvent.change(within(cards[0]).getByLabelText('What did you own in the warehouse move?'), {
      target: { value: 'The floor plan and the stock count.' },
    });
    fireEvent.click(save);
    await waitFor(() =>
      expect(api.updateQuestion).toHaveBeenCalledWith('q1', {
        answer: 'The floor plan and the stock count.',
      })
    );
    // The answer is now part of the master CV, so the document is read again.
    await waitFor(() => expect(api.master).toHaveBeenCalledTimes(2));
  });

  it("asks for the facts every recruiter wants, in the reader's language, and says where an answer came from", async () => {
    api.profile.mockResolvedValue(
      profileOf(
        [],
        [
          question({
            question_id: 'f1',
            key: 'notice_period',
            topic: 'About you',
            question: 'What is your notice period, or when can you start?',
            answer: '1 month',
            status: 'merged',
            source: 'document',
          }),
          question({
            question_id: 'f2',
            key: 'current_compensation',
            topic: 'About you',
            question: 'What is your current compensation?',
            source: 'standard',
          }),
        ]
      )
    );
    render(<CareerFileView />);
    // The topic and both questions are shown through their translations, not the stored English.
    const group = (await screen.findByRole('heading', { name: 'career.aboutTopic' }))
      .parentElement!;
    expect(within(group).getByLabelText('career.about.current_compensation')).toHaveValue('');
    const notice = within(group).getByLabelText('career.about.notice_period');
    expect(notice).toHaveValue('1 month');
    // Read from the uploaded document, which already says it.
    expect(within(group).getByText('career.questionStatus.document')).toBeInTheDocument();
    expect(screen.queryByText('What is your current compensation?')).toBeNull();
  });

  it('skips or deletes a question', async () => {
    api.profile.mockResolvedValue(profileOf([], [question()]));
    api.updateQuestion.mockResolvedValue(question({ status: 'skipped' }));
    api.deleteQuestion.mockResolvedValue(undefined);
    render(<CareerFileView />);
    await screen.findByText('What did you own in the warehouse move?');
    fireEvent.click(screen.getByRole('button', { name: 'career.skip' }));
    await waitFor(() =>
      expect(api.updateQuestion).toHaveBeenCalledWith('q1', { status: 'skipped' })
    );
    fireEvent.click(screen.getByRole('button', { name: 'career.deleteQuestion' }));
    await waitFor(() => expect(api.deleteQuestion).toHaveBeenCalledWith('q1'));
  });

  it('adds something the master CV does not say yet', async () => {
    api.addQuestion.mockResolvedValue(question());
    render(<CareerFileView />);
    await screen.findByText('career.own.heading');
    fireEvent.change(screen.getByLabelText('career.own.topicLabel'), {
      target: { value: 'incident response' },
    });
    fireEvent.change(screen.getByLabelText('career.own.factLabel'), {
      target: { value: 'Led the 2023 outage review.' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'career.own.add' }));
    await waitFor(() =>
      expect(api.addQuestion).toHaveBeenCalledWith({
        topic: 'incident response',
        question: 'fit.gapQuestion {"keyword":"incident response"}',
        answer: 'Led the 2023 outage review.',
        source: 'user',
      })
    );
  });

  it('hands a round of questions to the agent, with no prompt to copy', async () => {
    const asking: AgentState = {
      ...RUNNER,
      asking: { ...TASK, run_id: 'a1', task: 'ask_questions', status: 'running' },
    };
    api.profile.mockResolvedValue(
      profileOf([doc()], [question({ status: 'answered', answer: 'Led it.' })])
    );
    api.agent.mockResolvedValueOnce(RUNNER).mockResolvedValue(asking);
    api.startRound.mockResolvedValue(asking);
    render(<CareerFileView />);

    fireEvent.click(await screen.findByRole('button', { name: 'career.questions.ask' }));

    await waitFor(() => expect(api.startRound).toHaveBeenCalledTimes(1));
    expect(api.startReview).not.toHaveBeenCalled();
    // It says what the agent is doing, and that a master CV gets full.
    expect(await screen.findByText('agentRun.ask.running')).toBeInTheDocument();
    expect(screen.getByText('agentRun.ask.body')).toBeInTheDocument();
    // No dialog with a prompt, and a second round cannot be started on top.
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.getByRole('button', { name: 'agentRun.ask.short' })).toBeDisabled();

    // One answer the resumes do not use yet: one button brings them up to date.
    expect(screen.getByText('career.master.waiting {"count":1}')).toBeInTheDocument();
    const step = screen
      .getByRole('heading', { name: 'career.master.heading' })
      .closest('section') as HTMLElement;
    expect(within(step).getByRole('button', { name: 'agentRun.start' })).toBeEnabled();
    expect(within(step).getAllByRole('button')).toHaveLength(1);
  });

  it('shows what the round found, including that the master CV is full', async () => {
    api.agent.mockResolvedValue({
      ...RUNNER,
      asking: {
        ...TASK,
        run_id: 'a2',
        task: 'ask_questions',
        status: 'done',
        worker: 'session',
        finished_at: '2026-11-30T10:01:00Z',
        summary: 'Your master CV has what a resume needs. I asked nothing.',
      },
    });
    render(<CareerFileView />);
    const report = (await screen.findByText('agentRun.ask.done')).closest(
      '[role="status"]'
    ) as HTMLElement;
    expect(
      within(report).getByText('Your master CV has what a resume needs. I asked nothing.')
    ).toBeInTheDocument();
    // The round is over: another can be asked for.
    expect(screen.getByRole('button', { name: 'career.questions.ask' })).toBeEnabled();
  });

  it('gives the reason when a round is refused because questions are still waiting', async () => {
    api.agent.mockResolvedValue(RUNNER);
    api.startRound.mockRejectedValue(
      new Error('5 questions are still waiting for you. Answer or skip them, then ask for more.')
    );
    render(<CareerFileView />);

    fireEvent.click(await screen.findByRole('button', { name: 'career.questions.ask' }));

    expect(
      await screen.findByText(
        '5 questions are still waiting for you. Answer or skip them, then ask for more.'
      )
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'career.questions.ask' })).toBeEnabled();
  });

  it('lets a round wait in the queue when no agent is open, with nothing to copy', async () => {
    api.agent.mockResolvedValue({
      ...NO_RUNNER,
      asking: {
        ...TASK,
        run_id: 'a3',
        task: 'ask_questions',
        status: 'queued',
        worker: null,
        started_at: null,
      },
    });
    render(<CareerFileView />);
    const note = (await screen.findByText('agentRun.queued.title')).closest(
      '[role="status"]'
    ) as HTMLElement;
    expect(within(note).getByText('agentRun.queued.body')).toBeInTheDocument();
    expect(within(note).queryByRole('button')).toBeNull();
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.getByRole('button', { name: 'agentRun.queued.short' })).toBeDisabled();
  });

  it('shows under a question which line of the resume its answer is for', async () => {
    api.profile.mockResolvedValue(
      profileOf(
        [],
        [
          question({
            question_id: 'q1',
            question: 'How many people reported to you?',
            purpose: 'Led a team of __ engineers',
          }),
          // Asked before questions carried a purpose: nothing is shown for it.
          question({ question_id: 'q2', question: 'An older question?' }),
        ]
      )
    );
    render(<CareerFileView />);
    const card = (await screen.findByText('How many people reported to you?')).closest(
      'li'
    ) as HTMLElement;
    expect(
      within(card).getByText('career.questionPurpose {"line":"Led a team of __ engineers"}')
    ).toBeInTheDocument();
    const older = screen.getByText('An older question?').closest('li') as HTMLElement;
    expect(within(older).queryByText(/career\.questionPurpose/)).toBeNull();
  });

  it('puts every waiting question aside in one go, and leaves the others alone', async () => {
    api.profile.mockResolvedValue(
      profileOf(
        [],
        [
          question({ question_id: 'q1' }),
          question({ question_id: 'q2', question: 'How many offices?' }),
          question({ question_id: 'q3', question: 'Budget?' }),
          // Not asks of the agent: a fact every recruiter asks for, a gap of a job,
          // and one already answered.
          question({ question_id: 'q4', question: 'Notice period?', source: 'standard' }),
          question({ question_id: 'q5', question: 'Kubernetes?', source: 'gap', job_id: 'j1' }),
          question({ question_id: 'q6', question: 'Team size?', status: 'merged', answer: '12' }),
        ]
      )
    );
    api.updateQuestion.mockResolvedValue(question({ status: 'skipped' }));
    render(<CareerFileView />);

    fireEvent.click(
      await screen.findByRole('button', { name: 'career.questions.skipAll {"count":3}' })
    );

    await waitFor(() => expect(api.updateQuestion).toHaveBeenCalledTimes(3));
    expect(api.updateQuestion.mock.calls.map((call) => call[0]).sort()).toEqual(['q1', 'q2', 'q3']);
    for (const call of api.updateQuestion.mock.calls) {
      expect(call[1]).toEqual({ status: 'skipped' });
    }
  });

  it('offers no skip-all for a single waiting question', async () => {
    api.profile.mockResolvedValue(profileOf([], [question()]));
    render(<CareerFileView />);
    await screen.findByText('What did you own in the warehouse move?');
    expect(screen.queryByRole('button', { name: /career\.questions\.skipAll/ })).toBeNull();
  });

  it('without an agent shows no agent buttons and still takes answers and documents', async () => {
    api.agentMode = false;
    render(<CareerFileView />);
    expect(await screen.findByText('career.questions.noAgent')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'career.questions.ask' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'agentRun.start' })).toBeNull();
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.getByRole('button', { name: 'career.sources.upload' })).toBeEnabled();
  });
});

describe('other documents', () => {
  it('uploads several files at once as the chosen kind, and names the ones that failed', async () => {
    api.upload.mockResolvedValue({
      added: [doc()],
      failed: [{ filename: 'scan.pdf', reason: 'No text was found in this file.' }],
    });
    render(<CareerFileView />);
    await screen.findByText('career.sources.description');
    fireEvent.click(screen.getByRole('radio', { name: 'career.kinds.cover_letter' }));
    const files = [
      new File(['a'], 'letter-1.pdf', { type: 'application/pdf' }),
      new File(['b'], 'scan.pdf', { type: 'application/pdf' }),
    ];
    const input = screen.getByLabelText('career.sources.upload', { selector: 'input' });
    expect(input).toHaveAttribute('multiple');
    fireEvent.change(input, { target: { files } });
    await waitFor(() => expect(api.upload).toHaveBeenCalledWith(files, 'cover_letter'));
    expect(await screen.findByText('career.sources.added {"count":1}')).toBeInTheDocument();
    expect(screen.getByText('scan.pdf: No text was found in this file.')).toBeInTheDocument();
  });

  it('adds pasted text and lists every document with a way to remove it', async () => {
    api.profile.mockResolvedValue(
      profileOf([doc(), doc({ document_id: 'd2', kind: 'notes', title: 'Stock count story' })], [])
    );
    api.addText.mockResolvedValue(doc());
    api.deleteDocument.mockResolvedValue(undefined);
    render(<CareerFileView />);
    expect(await screen.findByText('CV 2022')).toBeInTheDocument();
    expect(screen.getAllByText('Head of Platform at Acme.')).toHaveLength(2);

    const add = screen.getByRole('button', { name: 'career.sources.pasteAdd' });
    expect(add).toBeDisabled();
    fireEvent.change(screen.getByLabelText('career.sources.pasteLabel'), {
      target: { value: ' Ran the yearly stock count. ' },
    });
    fireEvent.click(add);
    await waitFor(() =>
      expect(api.addText).toHaveBeenCalledWith('resume', 'Ran the yearly stock count.')
    );

    fireEvent.click(
      screen.getByRole('button', { name: 'career.sources.remove {"title":"Stock count story"}' })
    );
    await waitFor(() => expect(api.deleteDocument).toHaveBeenCalledWith('d2'));
  });
});

describe('loading', () => {
  it('says so when the page cannot load, and retries', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => undefined);
    api.profile.mockRejectedValueOnce(new Error('down'));
    render(<CareerFileView />);
    expect(await screen.findByText('career.loadFailed')).toBeInTheDocument();
    api.profile.mockResolvedValue(profileOf([doc()], []));
    fireEvent.click(screen.getByRole('button', { name: 'common.retry' }));
    expect(await screen.findByText('CV 2022')).toBeInTheDocument();
  });
});
