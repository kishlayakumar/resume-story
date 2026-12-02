'use client';

import { useEffect, useState } from 'react';
import { Check, Circle, SpinnerGap } from '@phosphor-icons/react';
import { Alert } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { startApplicationRun, type AgentState } from '@/lib/api/agent';
import type { ApplicationDetail } from '@/lib/api/tracker';
import { useTranslations } from '@/lib/i18n';

/** The finished run the user chose to hide. A convenience of this browser only. */
const HIDDEN_RUN_KEY = 'resume-story:hidden-application-run';

function readHiddenRun(): string | null {
  try {
    return window.localStorage.getItem(HIDDEN_RUN_KEY);
  } catch {
    return null;
  }
}

/** What an application is made of, in the order the agent writes it. */
function progressOf(detail: ApplicationDetail): { key: string; done: boolean }[] {
  return [
    { key: 'posting', done: Boolean(detail.job?.has_keywords) },
    // The agent's own verdict on each requirement, not the word match.
    { key: 'fit', done: Boolean(detail.fit.judged) },
    { key: 'resume', done: detail.has_resume },
    { key: 'coverLetter', done: detail.has_resume && Boolean(detail.cover_letter) },
    { key: 'answers', done: detail.has_resume && detail.answers.total > 0 },
    { key: 'prep', done: detail.has_resume && Boolean(detail.interview_prep) },
  ];
}

/**
 * What the user's agent is doing with this application, in agent mode.
 *
 * Saving a posting puts the whole application on the agent's queue: the posting is
 * read, then the resume, the cover letter, the recruiter answers and the interview
 * preparation are written. This says where that is (waiting, being written, done,
 * failed), shows what is there so far, and shows what the agent reported. A posting
 * that was never handed over gets the button that does it.
 */
export function ApplicationAgentStatus({
  detail,
  agent,
  offerStart,
  onChanged,
}: {
  detail: ApplicationDetail;
  /** Null while unknown, or when the agent's status could not be loaded. */
  agent: AgentState | null;
  /** True while nothing is written for this posting yet. */
  offerStart: boolean;
  /** Reload the page's data: the application was handed over. */
  onChanged: () => void;
}) {
  const { t } = useTranslations();
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);
  const [hiddenRun, setHiddenRun] = useState<string | null>(null);
  useEffect(() => {
    setHiddenRun(readHiddenRun());
  }, []);

  const run = detail.agent_run ?? null;

  const start = async () => {
    if (starting) return;
    setStarting(true);
    setStartError(null);
    try {
      await startApplicationRun(detail.application_id);
      onChanged();
    } catch (err) {
      setStartError(err instanceof Error && err.message ? err.message : t('agentRun.startFailed'));
    } finally {
      setStarting(false);
    }
  };

  const hide = (runId: string) => {
    setHiddenRun(runId);
    try {
      window.localStorage.setItem(HIDDEN_RUN_KEY, runId);
    } catch {
      // Hidden for this visit only.
    }
  };

  const startButton = (label: string) => (
    <>
      <Button
        type="button"
        size="sm"
        className="mt-3"
        disabled={starting}
        onClick={() => void start()}
      >
        {starting && <SpinnerGap aria-hidden="true" className="animate-spin" />}
        {label}
      </Button>
      {startError && (
        <p role="alert" className="mt-2 text-sm text-destructive">
          {startError}
        </p>
      )}
    </>
  );

  const busyTitle = (title: string) => (
    <span className="inline-flex items-center gap-2">
      <SpinnerGap aria-hidden="true" className="size-4 animate-spin" />
      {title}
    </span>
  );

  if (run?.status === 'running') {
    return (
      <Alert tone="info" title={busyTitle(t('agentRun.application.running'))}>
        <p>{t('agentRun.application.body')}</p>
        <ul
          aria-label={t('agentRun.application.progress')}
          className="mt-3 flex flex-wrap gap-x-6 gap-y-1"
        >
          {progressOf(detail).map((step) => (
            <li key={step.key} className="flex items-center gap-2">
              {step.done ? (
                <Check aria-hidden="true" weight="bold" className="size-4 shrink-0 text-success" />
              ) : (
                <Circle aria-hidden="true" className="size-4 shrink-0 text-steel" />
              )}
              <span className={step.done ? 'text-ink' : 'text-steel'}>
                {t(`agentRun.application.steps.${step.key}`)}
                <span className="sr-only">
                  {' '}
                  {t(step.done ? 'agentRun.application.written' : 'agentRun.application.pending')}
                </span>
              </span>
            </li>
          ))}
        </ul>
      </Alert>
    );
  }

  if (run?.status === 'queued') {
    // A session is waiting for work: it takes this within a second or two.
    if (agent?.listening) {
      return (
        <Alert tone="info" title={busyTitle(t('agentRun.queued.pickingUp'))}>
          <p>{t('agentRun.application.body')}</p>
        </Alert>
      );
    }
    return (
      <Alert tone="info" title={t('agentRun.queued.title')}>
        {/* With Claude Code on this computer a button is enough: no session to open. */}
        <p>
          {t(agent?.available ? 'agentRun.application.queuedStart' : 'agentRun.application.queued')}
        </p>
        {agent?.available && startButton(t('agentRun.startApp'))}
      </Alert>
    );
  }

  if (run?.status === 'failed') {
    return (
      <Alert tone="error" title={t('agentRun.application.failed')}>
        <p>{run.error}</p>
        {startButton(t('agentRun.failed.retry'))}
      </Alert>
    );
  }

  const report = run?.status === 'done' && run.run_id !== hiddenRun ? run : null;
  if (!report && !offerStart) return null;

  return (
    <div className="space-y-4">
      {report && (
        <Alert tone="success" title={t('agentRun.application.done')}>
          {/* The agent's own words, as text. */}
          {report.summary && <p className="whitespace-pre-line">{report.summary}</p>}
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="mt-3"
            onClick={() => hide(report.run_id)}
          >
            {t('agentRun.done.hide')}
          </Button>
        </Alert>
      )}
      {offerStart && (
        <section
          aria-labelledby="application-next"
          className="rounded-lg border border-ink bg-white p-6 shadow-sw-nested"
        >
          <p className="font-sans text-sm font-medium text-primary">
            {t('applicationPage.next.label')}
          </p>
          <h2
            id="application-next"
            className="mt-1 font-serif text-xl font-semibold leading-tight text-ink"
          >
            {t('applicationPage.next.prepare.title')}
          </h2>
          <p className="mt-2 max-w-[65ch] text-sm text-ink-soft">
            {t('applicationPage.next.prepare.description')}
          </p>
          {startButton(t('agentRun.application.start'))}
        </section>
      )}
    </div>
  );
}
