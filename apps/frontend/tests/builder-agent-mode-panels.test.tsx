import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { GeneratePrompt } from '@/components/builder/generate-prompt';
import { WritingPanel } from '@/components/builder/writing-panel';
import type { ResumeData } from '@/components/dashboard/resume-component';

const api = vi.hoisted(() => ({
  checkWriting: vi.fn(),
  improveWriting: vi.fn(),
}));

vi.mock('@/lib/i18n', () => ({
  useTranslations: () => ({
    t: (key: string, params?: Record<string, string | number>) =>
      params ? `${key} ${JSON.stringify(params)}` : key,
    locale: 'en',
  }),
}));
vi.mock('@/lib/context/status-cache', () => ({
  useOptionalStatusCache: () => ({ status: { llm_configured: true }, isLoading: false }),
}));
vi.mock('@/lib/api/writing', async (original) => ({
  ...(await original<typeof import('@/lib/api/writing')>()),
  checkWriting: (...args: unknown[]) => api.checkWriting(...args),
  improveWriting: (...args: unknown[]) => api.improveWriting(...args),
}));

const RESUME = { personalInfo: { name: 'Ada Lovelace' }, summary: 'Engineer.' } as ResumeData;

/**
 * With the user's agent the builder generates nothing itself, and it never hands the
 * user a prompt to carry to their agent: a document that is missing is written from
 * the application's page, through the queue.
 */
describe("the builder with the user's agent", () => {
  it.each(['cover-letter', 'outreach', 'interview-prep'] as const)(
    'says where a missing %s is written, with no generate button',
    (type) => {
      const onGenerate = vi.fn();
      render(
        <GeneratePrompt
          type={type}
          isGenerating={false}
          onGenerate={onGenerate}
          isTailoredResume
          agentMode
        />
      );
      expect(screen.getByText(/^builder\.generatePrompt\.agentTitle /)).toBeInTheDocument();
      expect(screen.getByText('builder.generatePrompt.agentDescription')).toBeInTheDocument();
      expect(screen.queryByRole('button')).toBeNull();
      expect(onGenerate).not.toHaveBeenCalled();
    }
  );

  it("keeps the generate button with the app's own model", () => {
    const onGenerate = vi.fn();
    render(
      <GeneratePrompt
        type="cover-letter"
        isGenerating={false}
        onGenerate={onGenerate}
        isTailoredResume
      />
    );
    fireEvent.click(screen.getByRole('button'));
    expect(onGenerate).toHaveBeenCalledTimes(1);
    expect(screen.queryByText('builder.generatePrompt.agentDescription')).toBeNull();
  });

  it('scores the writing but starts no rewrite', async () => {
    api.checkWriting.mockResolvedValue(null);
    const agent = render(<WritingPanel resumeData={RESUME} onApply={vi.fn()} agentMode />);
    expect(screen.getByText('builder.writing.agentDescription')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'builder.writing.improve' })).toBeNull();
    agent.unmount();

    render(<WritingPanel resumeData={RESUME} onApply={vi.fn()} agentMode={false} />);
    expect(screen.getByText('builder.writing.aboutDescription')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'builder.writing.improve' })).toBeInTheDocument();
    expect(api.improveWriting).not.toHaveBeenCalled();
  });
});
