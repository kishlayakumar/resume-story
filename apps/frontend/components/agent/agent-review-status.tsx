'use client';

import { useEffect, useState } from 'react';
import { SpinnerGap } from '@phosphor-icons/react';
import { Alert } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { ToggleSwitch } from '@/components/ui/toggle-switch';
import {
  setAutoStart,
  startMasterReview,
  startQuestionRound,
  type AgentState,
  type AgentTask,
} from '@/lib/api/agent';
import { useTranslations } from '@/lib/i18n';

/** The finished run the user chose to hide, per task. A convenience of this browser only. */
const HIDDEN_RUN_KEY: Record<AgentTask, string> = {
  review_master_cv: 'resume-story:hidden-agent-run',
  ask_questions: 'resume-story:hidden-agent-round',
};

/** What each task is called while it runs and when it has ended. */
const TASK_TEXT: Record<
  AgentTask,
  { running: string; body: string; done: string; failed: string }
> = {
  review_master_cv: {
    running: 'agentRun.running.title',
    body: 'agentRun.running.body',
    done: 'agentRun.done.title',
    failed: 'agentRun.failed.title',
  },
  ask_questions: {
    running: 'agentRun.ask.running',
    body: 'agentRun.ask.body',
    done: 'agentRun.ask.done',
    failed: 'agentRun.ask.failed',
  },
};

function readHiddenRun(task: AgentTask): string | null {
  try {
    return window.localStorage.getItem(HIDDEN_RUN_KEY[task]);
  } catch {
    return null;
  }
}

/**
 * Hand the master CV to the agent by hand. `start` resolves once the server has
 * the task; `onStarted` then reloads the page's data, which shows who has it.
 */
export function useMasterReview(onStarted: () => void, task: AgentTask = 'review_master_cv') {
  const { t } = useTranslations();
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const start = async () => {
    if (starting) return;
    setStarting(true);
    setError(null);
    try {
      await (task === 'ask_questions' ? startQuestionRound() : startMasterReview());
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
 * What the user's agent is doing with the master CV, in agent mode.
 *
 * The app is a connector to the agent: an uploaded master CV goes on a queue. An
 * agent session the user has open takes it; with none open the app starts Claude
 * Code where it can. This says where the task is (waiting, being read), shows what
 * the agent reported, and gives the reason and a way on when it failed. Nothing is
 * copied or pasted: the work is on the queue.
 */
export function AgentReviewStatus({
  agent,
  task = 'review_master_cv',
  notRead,
  onChanged,
  className,
}: {
  /** Null while unknown, or when the status could not be loaded. */
  agent: AgentState | null;
  /** Which task this shows: the read of the master CV, or a round of questions. */
  task?: AgentTask;
  /** True when the master CV is uploaded and nothing has read it yet. */
  notRead: boolean;
  /** Reload the page's data: a task was handed over. */
  onChanged: () => void;
  className?: string;
}) {
  const { t } = useTranslations();
  const { start, starting, error: startError } = useMasterReview(onChanged, task);
  const text = TASK_TEXT[task];
  const [hiddenRun, setHiddenRun] = useState<string | null>(null);
  useEffect(() => {
    setHiddenRun(readHiddenRun(task));
  }, [task]);

  const run = (task === 'ask_questions' ? agent?.asking : agent?.run) ?? null;

  const hide = (runId: string) => {
    setHiddenRun(runId);
    try {
      window.localStorage.setItem(HIDDEN_RUN_KEY[task], runId);
    } catch {
      // Hidden for this visit only.
    }
  };

  /** `startLabel` null: the app can start nothing here, and the task waits in the queue. */
  const actions = (startLabel: string | null) => (
    <>
      {startLabel && (
        <Button
          type="button"
          size="sm"
          className="mt-3"
          disabled={starting}
          onClick={() => void start()}
        >
          {starting && <SpinnerGap aria-hidden="true" className="animate-spin" />}
          {startLabel}
        </Button>
      )}
      {startError && (
        <p role="alert" className="mt-2 text-sm text-destructive">
          {startError}
        </p>
      )}
    </>
  );

  const busy = (title: string, body: string) => (
    <Alert
      tone="info"
      className={className}
      title={
        <span className="inline-flex items-center gap-2">
          <SpinnerGap aria-hidden="true" className="size-4 animate-spin" />
          {title}
        </span>
      }
    >
      <p>{body}</p>
    </Alert>
  );

  if (run?.status === 'running') {
    return busy(t(text.running), t(text.body));
  }

  if (run?.status === 'queued') {
    // A session is waiting for work: it takes this within a second or two.
    if (agent?.listening) {
      return busy(t('agentRun.queued.pickingUp'), t(text.body));
    }
    return (
      <Alert tone="info" className={className} title={t('agentRun.queued.title')}>
        <p>{t('agentRun.queued.body')}</p>
        {actions(agent?.available ? t('agentRun.startApp') : null)}
      </Alert>
    );
  }

  if (run?.status === 'failed') {
    return (
      <Alert tone="error" className={className} title={t(text.failed)}>
        <p>{run.error}</p>
        {actions(t('agentRun.failed.retry'))}
      </Alert>
    );
  }

  const report = run?.status === 'done' && run.run_id !== hiddenRun ? run : null;
  if (!report && !notRead) return null;

  return (
    <div className={className}>
      <div className="space-y-4">
        {report && (
          <Alert tone="success" title={t(text.done)}>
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
        {notRead && (
          <Alert tone="info" title={t('overview.master.notRead')}>
            <p>{t('agentRun.notRead')}</p>
            {actions(t('agentRun.start'))}
          </Alert>
        )}
      </div>
    </div>
  );
}

/** The switch for letting the app start Claude Code itself when no agent session is open. */
export function AutoStartSwitch({
  agent,
  onChanged,
}: {
  agent: AgentState;
  onChanged: () => void;
}) {
  const { t } = useTranslations();
  // What the user just chose, shown until the server's answer arrives.
  const [chosen, setChosen] = useState<boolean | null>(null);
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);

  const change = async (next: boolean) => {
    if (saving) return;
    setChosen(next);
    setSaving(true);
    setFailed(false);
    try {
      await setAutoStart(next);
      onChanged();
    } catch (err) {
      console.error('Failed to save the automatic start setting:', err);
      setChosen(null);
      setFailed(true);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div>
      <ToggleSwitch
        variant="inline"
        checked={chosen ?? agent.auto_start}
        onCheckedChange={(next) => void change(next)}
        label={t('agentRun.auto.label')}
        description={t('agentRun.auto.description')}
        disabled={saving}
      />
      {failed && (
        <p role="alert" className="mt-2 text-sm text-destructive">
          {t('agentRun.auto.saveFailed')}
        </p>
      )}
    </div>
  );
}
