import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { NewApplicationView } from '@/components/apply/new-application-view';

const api = vi.hoisted(() => ({
  create: vi.fn(),
  fetchPosting: vi.fn(),
  countries: vi.fn(),
  push: vi.fn(),
  agentState: vi.fn(),
  agentMode: false,
}));

vi.mock('next/navigation', () => ({ useRouter: () => ({ push: api.push }) }));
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
vi.mock('@/lib/api/tracker', () => ({
  createApplication: (...args: unknown[]) => api.create(...args),
  fetchJobPosting: (...args: unknown[]) => api.fetchPosting(...args),
}));
vi.mock('@/lib/api/agent', () => ({
  fetchAgentState: (...args: unknown[]) => api.agentState(...args),
}));
vi.mock('@/lib/api/answers', () => ({
  fetchCountries: (...args: unknown[]) => api.countries(...args),
  matchCountry: () => undefined,
}));

const POSTING = 'We are looking for a platform engineer to run our Kubernetes fleet.';

beforeEach(() => {
  vi.clearAllMocks();
  api.agentMode = false;
  api.countries.mockResolvedValue([]);
  api.create.mockResolvedValue({ application_id: 'a9' });
  // Claude Code is on this computer and may be started: saving starts the work.
  api.agentState.mockResolvedValue({
    listening: false,
    available: true,
    auto_start: true,
    run: null,
  });
});

describe('a new application', () => {
  it('says what saving does: the fit first, or the whole application from the agent', async () => {
    const { unmount } = render(<NewApplicationView />);
    // The app's own model writes nothing until the user asks.
    expect(screen.getByText('apply.subtitle')).toBeInTheDocument();
    expect(screen.getByText('apply.saveHint')).toBeInTheDocument();
    unmount();

    api.agentMode = true;
    render(<NewApplicationView />);
    // In agent mode saving starts the agent, so the page must not promise otherwise.
    expect(screen.getByText('apply.subtitleAgent')).toBeInTheDocument();
    expect(await screen.findByText('apply.saveHintAgent')).toBeInTheDocument();
    expect(screen.queryByText('apply.saveHint')).toBeNull();
  });

  it('is one button that saves and prepares, with no agent session open', async () => {
    api.agentMode = true;
    render(<NewApplicationView />);
    // Nobody is listening, and the app may start Claude Code itself: that is enough.
    const save = await screen.findByRole('button', { name: 'apply.saveAndPrepare' });
    expect(screen.queryByRole('button', { name: 'apply.save' })).toBeNull();
    fireEvent.change(screen.getByLabelText('apply.postingLabel'), { target: { value: POSTING } });
    fireEvent.click(save);
    await waitFor(() => expect(api.push).toHaveBeenCalledWith('/applications/a9'));
    expect(api.create).toHaveBeenCalledTimes(1);
  });

  it.each([
    ['an agent session is listening', { listening: true, available: false, auto_start: false }],
    ['the app may start Claude Code', { listening: false, available: true, auto_start: true }],
  ])('promises to prepare the application when %s', async (_case, state) => {
    api.agentMode = true;
    api.agentState.mockResolvedValue({ ...state, run: null });
    render(<NewApplicationView />);
    expect(await screen.findByRole('button', { name: 'apply.saveAndPrepare' })).toBeInTheDocument();
  });

  it.each([
    [
      'Claude Code is not on this computer',
      { listening: false, available: false, auto_start: true },
    ],
    [
      'the user switched automatic start off',
      { listening: false, available: true, auto_start: false },
    ],
  ])('only promises to save when %s', async (_case, state) => {
    api.agentMode = true;
    api.agentState.mockResolvedValue({ ...state, run: null });
    render(<NewApplicationView />);
    // The posting will wait: the page says so instead of promising work nobody starts.
    expect(await screen.findByText('apply.saveHintQueued')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'apply.save' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'apply.saveAndPrepare' })).toBeNull();
  });

  it('stays a plain save when the agent cannot be asked', async () => {
    api.agentMode = true;
    api.agentState.mockRejectedValue(new Error('offline'));
    render(<NewApplicationView />);
    expect(await screen.findByText('apply.saveHintQueued')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'apply.save' })).toBeInTheDocument();
  });

  it('saves a pasted posting with its country to the board and opens its page', async () => {
    render(<NewApplicationView />);
    const save = screen.getByRole('button', { name: 'apply.save' });
    expect(save).toBeDisabled();
    fireEvent.change(screen.getByLabelText('apply.postingLabel'), {
      target: { value: `  ${POSTING}  ` },
    });
    fireEvent.change(screen.getByLabelText('tailor.countryLabel'), {
      target: { value: 'Germany' },
    });
    fireEvent.change(screen.getByLabelText('apply.locationLabel'), {
      target: { value: 'Berlin' },
    });
    fireEvent.click(save);
    await waitFor(() =>
      expect(api.create).toHaveBeenCalledWith({
        job_description: POSTING,
        // Saved, not applied: nothing has been written or sent.
        status: 'saved',
        role: undefined,
        company: undefined,
        country: 'Germany',
        location: 'Berlin',
        source_url: undefined,
      })
    );
    await waitFor(() => expect(api.push).toHaveBeenCalledWith('/applications/a9'));
  });

  it('reads a posting from its link and fills what the user left empty', async () => {
    api.fetchPosting.mockResolvedValue({
      url: 'https://jobs.example.com/1',
      content: POSTING,
      role: 'Platform Engineer',
      company: 'Acme',
      location: 'Berlin',
      country: 'Germany',
      language: 'en',
      source: 'structured',
    });
    render(<NewApplicationView />);
    // What the user typed is kept over what the page says.
    fireEvent.change(screen.getByLabelText('apply.companyLabel'), {
      target: { value: 'Acme GmbH' },
    });
    const read = screen.getByRole('button', { name: 'apply.linkRead_action' });
    expect(read).toBeDisabled();
    fireEvent.change(screen.getByLabelText('apply.linkLabel'), {
      target: { value: ' jobs.example.com/1 ' },
    });
    fireEvent.click(read);
    await waitFor(() => expect(api.fetchPosting).toHaveBeenCalledWith('jobs.example.com/1'));
    await waitFor(() => expect(screen.getByLabelText('apply.postingLabel')).toHaveValue(POSTING));
    expect(screen.getByLabelText('apply.roleLabel')).toHaveValue('Platform Engineer');
    expect(screen.getByLabelText('apply.companyLabel')).toHaveValue('Acme GmbH');
    expect(screen.getByLabelText('tailor.countryLabel')).toHaveValue('Germany');
    expect(screen.getByText(`apply.linkRead {"count":${POSTING.length}}`)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'apply.save' }));
    await waitFor(() =>
      expect(api.create).toHaveBeenCalledWith(
        expect.objectContaining({
          job_description: POSTING,
          company: 'Acme GmbH',
          role: 'Platform Engineer',
          source_url: 'https://jobs.example.com/1',
        })
      )
    );
  });

  it('pressing Enter in the link field reads the link instead of saving', async () => {
    api.fetchPosting.mockResolvedValue({ url: 'https://x.example', content: POSTING });
    render(<NewApplicationView />);
    const link = screen.getByLabelText('apply.linkLabel');
    fireEvent.change(link, { target: { value: 'x.example' } });
    fireEvent.keyDown(link, { key: 'Enter' });
    await waitFor(() => expect(api.fetchPosting).toHaveBeenCalledTimes(1));
    expect(api.create).not.toHaveBeenCalled();
  });

  it('shows why a link could not be read and leaves the form usable', async () => {
    api.fetchPosting.mockRejectedValue(
      new Error('That site refused to show the posting to this app.')
    );
    render(<NewApplicationView />);
    fireEvent.change(screen.getByLabelText('apply.linkLabel'), {
      target: { value: 'https://blocked.example/job' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'apply.linkRead_action' }));
    expect(
      await screen.findByText('That site refused to show the posting to this app.')
    ).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('apply.postingLabel'), { target: { value: POSTING } });
    expect(screen.getByRole('button', { name: 'apply.save' })).toBeEnabled();
  });

  it('refuses a posting longer than the server accepts', () => {
    render(<NewApplicationView />);
    fireEvent.change(screen.getByLabelText('apply.postingLabel'), {
      target: { value: 'x'.repeat(100_001) },
    });
    expect(screen.getByText('apply.tooLong')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'apply.save' })).toBeDisabled();
  });

  it('keeps the form and shows the reason when saving fails', async () => {
    api.create.mockRejectedValue(new Error('Add your master CV first.'));
    render(<NewApplicationView />);
    fireEvent.change(screen.getByLabelText('apply.postingLabel'), { target: { value: POSTING } });
    fireEvent.click(screen.getByRole('button', { name: 'apply.save' }));
    expect(await screen.findByText('Add your master CV first.')).toBeInTheDocument();
    expect(api.push).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'apply.save' })).toBeEnabled();
  });
});
