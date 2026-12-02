'use client';

import React, { useState } from 'react';
import { Check, SpinnerGap } from '@phosphor-icons/react';
import {
  AgentTaskStatus,
  useAgentStart,
  type AgentTaskText,
} from '@/components/agent/agent-task-status';
import { Alert } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { SegmentedControl } from '@/components/ui/segmented-control';
import { Textarea } from '@/components/ui/textarea';
import { startRejectionReview, type AgentState } from '@/lib/api/agent';
import {
  REJECTION_STAGES,
  updateApplication,
  type ApplicationDetail,
  type RejectionStage,
} from '@/lib/api/tracker';
import { useTranslations } from '@/lib/i18n';

/** How many "what to work on" lines each stage has in the messages. */
const GUIDE_STEPS = 3;

/** What the review of a rejection is called in each state. */
const REVIEW_TASK: AgentTaskText = {
  running: 'agentRun.rejection.running',
  body: 'agentRun.rejection.body',
  queued: 'agentRun.rejection.queued',
  queuedStart: 'agentRun.rejection.queuedStart',
  done: 'agentRun.rejection.done',
  failed: 'agentRun.rejection.failed',
};
/** The report the user hid. A convenience of this browser only. */
const HIDDEN_RUN_KEY = 'resume-story:hidden-rejection-run';

/**
 * What a rejection is for. The stage it happened at says what to work on (the resume,
 * the first call, the interview, the offer talk), the employer's words are kept beside
 * it, and the user writes down what they will change. Those notes come back on the home
 * page and to the agent before the next application.
 *
 * In agent mode one button has the rejection reviewed: the work goes on the agent's
 * queue, the result is saved to these fields, and what the agent found is shown here.
 */
export function RejectionPanel({
  application,
  onSaved,
  agentMode = false,
  agent = null,
}: {
  application: ApplicationDetail;
  onSaved: () => void;
  /** True when the user's agent does the AI work: the review can be handed to it. */
  agentMode?: boolean;
  /** Who can take the work right now; null while unknown. */
  agent?: AgentState | null;
}) {
  const { t } = useTranslations();
  const [stage, setStage] = useState<RejectionStage>(application.rejection_stage ?? 'resume');
  const [reason, setReason] = useState(application.rejection_reason ?? '');
  const [lessons, setLessons] = useState(application.lessons ?? '');
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState(false);
  const run = application.rejection_run ?? null;
  const review = useAgentStart(() => startRejectionReview(application.application_id), onSaved);
  const reviewOpen = run?.status === 'queued' || run?.status === 'running';

  const save = async () => {
    setSaving(true);
    setError(false);
    setSaved(false);
    try {
      await updateApplication(application.application_id, {
        rejection_stage: stage,
        rejection_reason: reason.trim() || null,
        lessons: lessons.trim() || null,
      });
      setSaved(true);
      onSaved();
    } catch (err) {
      console.error('Failed to save the rejection details:', err);
      setError(true);
    } finally {
      setSaving(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter') e.stopPropagation();
  };

  return (
    <div className="space-y-6">
      {agentMode && (
        <AgentTaskStatus
          run={run}
          agent={agent}
          text={REVIEW_TASK}
          onStart={() => void review.start()}
          starting={review.starting}
          startError={review.error}
          hiddenKey={`${HIDDEN_RUN_KEY}:${application.application_id}`}
        />
      )}
      <div className="space-y-2">
        <p id="rejection-stage-label" className="font-sans text-sm font-medium text-ink">
          {t('rejection.stageLabel')}
        </p>
        <SegmentedControl
          aria-labelledby="rejection-stage-label"
          size="sm"
          value={stage}
          onChange={(next) => {
            setStage(next);
            setSaved(false);
          }}
          items={REJECTION_STAGES.map((value) => ({
            value,
            label: t(`rejection.stages.${value}`),
          }))}
        />
        <p className="text-sm text-ink-soft">{t(`rejection.stageHints.${stage}`)}</p>
      </div>

      <div className="rounded-lg border border-ink bg-paper p-4">
        <h3 className="font-sans text-sm font-semibold text-ink">{t('rejection.guideTitle')}</h3>
        <ul className="mt-2 list-disc space-y-1 pl-4 text-sm text-ink-soft">
          {Array.from({ length: GUIDE_STEPS }, (_, index) => (
            <li key={index}>{t(`rejection.guide.${stage}.${index + 1}`)}</li>
          ))}
        </ul>
      </div>

      <div className="space-y-1">
        <Label htmlFor="rejection-reason">{t('rejection.reasonLabel')}</Label>
        <Textarea
          id="rejection-reason"
          value={reason}
          onChange={(e) => {
            setReason(e.target.value);
            setSaved(false);
          }}
          onKeyDown={handleKeyDown}
          placeholder={t('rejection.reasonPlaceholder')}
          rows={2}
          className="[field-sizing:content] max-h-60"
        />
      </div>
      <div className="space-y-1">
        <Label htmlFor="rejection-lessons">{t('rejection.lessonsLabel')}</Label>
        <p id="rejection-lessons-hint" className="text-sm text-ink-soft">
          {t('rejection.lessonsHint')}
        </p>
        <Textarea
          id="rejection-lessons"
          aria-describedby="rejection-lessons-hint"
          value={lessons}
          onChange={(e) => {
            setLessons(e.target.value);
            setSaved(false);
          }}
          onKeyDown={handleKeyDown}
          placeholder={t('rejection.lessonsPlaceholder')}
          rows={3}
          className="[field-sizing:content] max-h-60"
        />
      </div>

      {error && <Alert tone="error">{t('rejection.saveFailed')}</Alert>}
      <div className="flex flex-wrap items-center gap-3">
        <Button type="button" onClick={() => void save()} disabled={saving}>
          {saving ? (
            <SpinnerGap aria-hidden="true" className="animate-spin" />
          ) : (
            <Check aria-hidden="true" />
          )}
          {t('rejection.save')}
        </Button>
        {agentMode && (
          <Button
            type="button"
            variant="outline"
            disabled={reviewOpen || review.starting}
            onClick={() => void review.start()}
          >
            {(run?.status === 'running' || review.starting) && (
              <SpinnerGap aria-hidden="true" className="animate-spin" />
            )}
            {t(
              run?.status === 'running'
                ? 'rejection.reviewRunning'
                : run?.status === 'queued'
                  ? 'agentRun.queued.short'
                  : 'rejection.review'
            )}
          </Button>
        )}
        {saved && (
          <p role="status" className="text-sm text-ink-soft">
            {t('rejection.saved')}
          </p>
        )}
      </div>
    </div>
  );
}
