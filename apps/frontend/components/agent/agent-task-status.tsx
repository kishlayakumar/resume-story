'use client';

import { useEffect, useState } from 'react';
import { SpinnerGap } from '@phosphor-icons/react';
import { Alert } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import type { AgentRun, AgentState } from '@/lib/api/agent';
import { useTranslations } from '@/lib/i18n';

/** The message keys of one task: what it is called in each state. */
export interface AgentTaskText {
  /** Title while an agent has it. */
  running: string;
  /** What is being done, and how long it usually takes. */
  body: string;
  /** Waiting, and nothing on this computer can start it. */
  queued: string;
  /** Waiting, and the app can start Claude Code for it. */
  queuedStart: string;
  /** Title of the agent's report. */
  done: string;
  /** Title above the reason it failed. */
  failed: string;
}

function readHidden(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

/**
 * Hand a task to the queue from a button. `start` resolves once the server has the
 * task; `onStarted` then reloads the page's data, which shows who has it.
 */
export function useAgentStart(run: () => Promise<unknown>, onStarted: () => void) {
  const { t } = useTranslations();
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const start = async () => {
    if (starting) return;
    setStarting(true);
    setError(null);
    try {
      await run();
      onStarted();
    } catch (err) {
      setError(err instanceof Error && err.message ? err.message : t('agentRun.startFailed'));
    } finally {
      setStarting(false);
    }
  };

  return { start, starting, error };
}

/**
 * Where a task the user started with a button is: waiting, being picked up, being
 * done, failed with the reason and a way to start it again, or done with what the
 * agent reported. Renders nothing when there is nothing to say.
 *
 * The app is a connector to the agent, so nothing here is copied or pasted: the work
 * is on a queue, and this shows who has it.
 */
export function AgentTaskStatus({
  run,
  agent,
  text,
  onStart,
  starting,
  startError,
  hiddenKey,
  className,
}: {
  /** The last hand-over of this task, if any. */
  run: AgentRun | null;
  /** Null while unknown, or when the agent's status could not be loaded. */
  agent: AgentState | null;
  text: AgentTaskText;
  /** Hand the task over again: after a failure, or to start a waiting one here. */
  onStart: () => void;
  starting: boolean;
  startError: string | null;
  /** localStorage key that remembers the report the user hid. */
  hiddenKey: string;
  className?: string;
}) {
  const { t } = useTranslations();
  const [hiddenRun, setHiddenRun] = useState<string | null>(null);
  useEffect(() => {
    setHiddenRun(readHidden(hiddenKey));
  }, [hiddenKey]);

  const hide = (runId: string) => {
    setHiddenRun(runId);
    try {
      window.localStorage.setItem(hiddenKey, runId);
    } catch {
      // Hidden for this visit only.
    }
  };

  const startButton = (label: string) => (
    <>
      <Button type="button" size="sm" className="mt-3" disabled={starting} onClick={onStart}>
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

  if (!run) {
    // The button that starts it is the page's own; only its failure is said here.
    return startError ? (
      <Alert tone="error" className={className}>
        {startError}
      </Alert>
    ) : null;
  }

  if (run.status === 'running') {
    return (
      <Alert tone="info" className={className} title={busyTitle(t(text.running))}>
        <p>{t(text.body)}</p>
      </Alert>
    );
  }

  if (run.status === 'queued') {
    // A session is waiting for work: it takes this within a second or two.
    if (agent?.listening) {
      return (
        <Alert tone="info" className={className} title={busyTitle(t('agentRun.queued.pickingUp'))}>
          <p>{t(text.body)}</p>
        </Alert>
      );
    }
    return (
      <Alert tone="info" className={className} title={t('agentRun.queued.title')}>
        {/* With Claude Code on this computer a button is enough: no session to open. */}
        <p>{t(agent?.available ? text.queuedStart : text.queued)}</p>
        {agent?.available && startButton(t('agentRun.startApp'))}
      </Alert>
    );
  }

  if (run.status === 'failed') {
    return (
      <Alert tone="error" className={className} title={t(text.failed)}>
        <p>{run.error}</p>
        {startButton(t('agentRun.failed.retry'))}
      </Alert>
    );
  }

  // Done. Starting it again is the page's own button, so a failure to start is said here.
  const failedStart = startError ? <Alert tone="error">{startError}</Alert> : null;
  if (run.run_id === hiddenRun) {
    return failedStart ? <div className={className}>{failedStart}</div> : null;
  }
  return (
    <div className={className}>
      <div className="space-y-4">
        {failedStart}
        <Alert tone="success" title={t(text.done)}>
          {/* The agent's own words, as text. */}
          {run.summary && <p className="whitespace-pre-line">{run.summary}</p>}
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="mt-3"
            onClick={() => hide(run.run_id)}
          >
            {t('agentRun.done.hide')}
          </Button>
        </Alert>
      </div>
    </div>
  );
}
