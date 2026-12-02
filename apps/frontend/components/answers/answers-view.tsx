'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { ArrowsClockwise, Check, Copy, Plus, SpinnerGap } from '@phosphor-icons/react';
import {
  AgentTaskStatus,
  useAgentStart,
  type AgentTaskText,
} from '@/components/agent/agent-task-status';
import { AnswerCountLine } from '@/components/dashboard/applications-home';
import { Alert } from '@/components/ui/alert';
import { Button, buttonClass } from '@/components/ui/button';
import { ConfirmDialog } from '@/components/ui/confirm-dialog';
import { EmptyState } from '@/components/ui/empty-state';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { PageFrame } from '@/components/ui/page-frame';
import { PageHeader } from '@/components/ui/page-header';
import { StatusIndicator, type StatusTone } from '@/components/ui/status-indicator';
import { Textarea } from '@/components/ui/textarea';
import { toast } from '@/components/ui/toaster';
import { useAgentRefresh } from '@/hooks/use-agent-refresh';
import { fetchAgentState, startAnswersRun, type AgentRun, type AgentState } from '@/lib/api/agent';
import {
  createAnswer,
  deleteAnswer,
  fetchAnswers,
  fetchOverview,
  updateAnswer,
  JOB_QUESTION_TEXT,
  type AboutYouFact,
  type Answer,
  type AnswerCounts,
  type AnswerStatus,
  type OverviewApplication,
} from '@/lib/api/answers';
import { useStatusCache } from '@/lib/context/status-cache';
import { useTranslations } from '@/lib/i18n';
import { SectionNav } from '@/components/common/section-nav';

const STATUS_TONE: Record<AnswerStatus, StatusTone> = {
  ready: 'ready',
  draft: 'warning',
  needs_input: 'active',
};

/** What the writing of the answers is called in each state. */
const ANSWERS_TASK: AgentTaskText = {
  running: 'agentRun.answers.running',
  body: 'agentRun.answers.body',
  queued: 'agentRun.answers.queued',
  queuedStart: 'agentRun.answers.queuedStart',
  done: 'agentRun.answers.done',
  failed: 'agentRun.answers.failed',
};
/** The report the user hid. A convenience of this browser only. */
const HIDDEN_RUN_KEY = 'resume-story:hidden-answers-run';

function countAnswers(items: Answer[]): AnswerCounts {
  const counts: AnswerCounts = { total: items.length, ready: 0, draft: 0, needs_input: 0 };
  for (const item of items) counts[item.status] += 1;
  return counts;
}

/**
 * Answers to the questions recruiters ask. Without `resumeId` these are the reusable
 * ones (salary target, notice period, right to work), which every application draws on.
 * With it they are the answers written for that application's job and country. Each
 * answer is edited in place and copied with one click into a form or an email.
 *
 * In agent mode one button has the empty answers written: the work goes on the agent's
 * queue and the page says where it is. Nothing is copied or pasted anywhere.
 */
export function AnswersView({ resumeId }: { resumeId: string | null }) {
  const { t } = useTranslations();
  const { status: systemStatus } = useStatusCache();
  const agentMode = Boolean(systemStatus?.agent_mode);
  const [items, setItems] = useState<Answer[] | null>(null);
  const [loadError, setLoadError] = useState(false);
  // Text the user is typing, by answer id. A refresh never overwrites it.
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [busyId, setBusyId] = useState<string | null>(null);
  const [newQuestion, setNewQuestion] = useState('');
  const [adding, setAdding] = useState(false);
  const [pendingDelete, setPendingDelete] = useState<Answer | null>(null);
  const [run, setRun] = useState<AgentRun | null>(null);
  const [agent, setAgent] = useState<AgentState | null>(null);
  const [application, setApplication] = useState<OverviewApplication | null>(null);
  const [aboutYou, setAboutYou] = useState<AboutYouFact[]>([]);
  const requestRef = useRef(0);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const load = useCallback(async () => {
    const requestId = ++requestRef.current;
    const isCurrent = () => mountedRef.current && requestId === requestRef.current;
    try {
      // Who can take the work is only a status line: the answers load without it.
      const [list, agentState] = await Promise.all([
        fetchAnswers(resumeId),
        agentMode ? fetchAgentState().catch(() => null) : Promise.resolve(null),
      ]);
      if (!isCurrent()) return;
      setItems(list.items);
      setAboutYou(list.about_you ?? []);
      setRun(list.agent_run ?? null);
      setAgent(agentState);
      setLoadError(false);
    } catch (err) {
      if (!isCurrent()) return;
      console.error('Failed to load answers:', err);
      setLoadError(true);
    }
  }, [resumeId, agentMode]);

  useEffect(() => {
    void load();
  }, [load]);
  // Answers the agent saves appear without a reload.
  useAgentRefresh(agentMode, load);
  const writing = useAgentStart(
    () => startAnswersRun(resumeId),
    () => void load()
  );
  const runOpen = run?.status === 'queued' || run?.status === 'running';
  // What there is to write: the empty answers, an answer shown from the master CV
  // counting as filled. An answer the last finished run already saw and left empty is
  // one only the user can give, so it is not offered to the agent a second time.
  const lastDone = run?.status === 'done' && run.finished_at ? Date.parse(run.finished_at) : null;
  const emptyAnswers = (items ?? []).filter(
    (item) => !item.answer.trim() && (lastDone === null || Date.parse(item.updated_at) > lastDone)
  ).length;

  // The application's title and country, for the page header.
  useEffect(() => {
    if (!resumeId) return;
    let current = true;
    fetchOverview()
      .then((overview) => {
        if (!current) return;
        setApplication(overview.applications.find((a) => a.resume_id === resumeId) ?? null);
      })
      .catch((err) => console.error('Failed to load the application:', err));
    return () => {
      current = false;
    };
  }, [resumeId]);

  // Standard questions are stored in English and translated by key; the wording of an
  // application's own questions is kept as written.
  const questionText = (item: Answer): string => {
    if (!item.key) return item.question;
    // On an application, only a standard question still in its stored wording is translated.
    if (item.resume_id !== null && item.question !== JOB_QUESTION_TEXT[item.key]) {
      return item.question;
    }
    const path = `answers.questions.${item.key}`;
    const translated = t(path);
    return translated === path ? item.question : translated;
  };

  const replaceItem = (updated: Answer) =>
    setItems((current) =>
      current
        ? current.map((item) => (item.answer_id === updated.answer_id ? updated : item))
        : current
    );

  const clearEdit = (answerId: string) => setEdits(({ [answerId]: _dropped, ...rest }) => rest);

  const save = async (item: Answer, changes: { answer?: string; status?: AnswerStatus }) => {
    setBusyId(item.answer_id);
    try {
      const updated = await updateAnswer(item.answer_id, changes);
      if (!mountedRef.current) return;
      replaceItem(updated);
      clearEdit(item.answer_id);
      toast.success(t('answers.saved'));
    } catch (err) {
      console.error('Failed to save the answer:', err);
      if (mountedRef.current) toast.error(t('answers.saveFailed'));
    } finally {
      if (mountedRef.current) setBusyId(null);
    }
  };

  const copy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      toast.success(t('answers.copied'));
    } catch (err) {
      console.error('Failed to copy:', err);
    }
  };

  const add = async (event: React.FormEvent) => {
    event.preventDefault();
    const question = newQuestion.trim();
    if (!question || adding) return;
    setAdding(true);
    try {
      const created = await createAnswer(question, resumeId);
      if (!mountedRef.current) return;
      setItems((current) => {
        const rest = (current ?? []).filter((item) => item.answer_id !== created.answer_id);
        return [...rest, created];
      });
      setNewQuestion('');
    } catch (err) {
      console.error('Failed to add the question:', err);
      if (mountedRef.current) toast.error(t('answers.addFailed'));
    } finally {
      if (mountedRef.current) setAdding(false);
    }
  };

  const confirmDelete = async () => {
    const target = pendingDelete;
    if (!target) return;
    try {
      await deleteAnswer(target.answer_id);
      if (!mountedRef.current) return;
      setItems((current) =>
        current ? current.filter((item) => item.answer_id !== target.answer_id) : current
      );
      clearEdit(target.answer_id);
      toast.success(t('answers.deleted'));
    } catch (err) {
      console.error('Failed to delete the question:', err);
      if (mountedRef.current) toast.error(t('answers.deleteFailed'));
    }
  };

  const subtitle = resumeId
    ? [application?.title || application?.role, application?.country || application?.location]
        .filter(Boolean)
        .join(' · ') || t('answers.applicationSubtitle')
    : t('answers.subtitle');

  return (
    <PageFrame width="narrow">
      <PageHeader>
        <SectionNav current="answers" />
        <PageHeader.Title>
          {resumeId ? t('answers.applicationTitle') : t('answers.title')}
        </PageHeader.Title>
        <PageHeader.Subtitle>{subtitle}</PageHeader.Subtitle>
        {((agentMode && emptyAnswers > 0) || resumeId) && (
          <PageHeader.Actions>
            {agentMode && emptyAnswers > 0 && (
              <Button
                type="button"
                disabled={runOpen || writing.starting}
                onClick={() => void writing.start()}
              >
                {(run?.status === 'running' || writing.starting) && (
                  <SpinnerGap aria-hidden="true" className="animate-spin" />
                )}
                {t(
                  run?.status === 'running'
                    ? 'answers.fillRunning'
                    : run?.status === 'queued'
                      ? 'agentRun.queued.short'
                      : 'answers.fill'
                )}
              </Button>
            )}
            {resumeId && (
              <Link
                href={`/builder?id=${resumeId}`}
                className={buttonClass({ variant: 'outline' })}
              >
                {t('answers.openResume')}
              </Link>
            )}
          </PageHeader.Actions>
        )}
      </PageHeader>

      <div className="space-y-6 px-4 py-8 md:p-12">
        {loadError && (
          <Alert tone="error" title={t('answers.loadFailed')}>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="mt-3"
              onClick={() => void load()}
            >
              <ArrowsClockwise aria-hidden="true" />
              {t('common.retry')}
            </Button>
          </Alert>
        )}

        {agentMode && (
          <AgentTaskStatus
            run={run}
            agent={agent}
            text={ANSWERS_TASK}
            onStart={() => void writing.start()}
            starting={writing.starting}
            startError={writing.error}
            hiddenKey={`${HIDDEN_RUN_KEY}:${resumeId ?? 'reusable'}`}
          />
        )}

        {items === null ? (
          !loadError && (
            <p className="flex items-center gap-2 font-mono text-xs font-bold text-steel">
              <SpinnerGap aria-hidden="true" className="size-4 animate-spin" />
              {t('common.loading')}
            </p>
          )
        ) : (
          <>
            {items.length === 0 ? (
              <EmptyState
                variant="framed"
                title={t('answers.emptyTitle')}
                description={t('answers.emptyDescription')}
              />
            ) : (
              <>
                <AnswerCountLine counts={countAnswers(items)} />
                <ul className="space-y-4">
                  {items.map((item) => {
                    const question = questionText(item);
                    const text = edits[item.answer_id] ?? item.answer;
                    const changed = text.trim() !== item.answer;
                    const busy = busyId === item.answer_id;
                    return (
                      <li
                        key={item.answer_id}
                        className="border border-ink bg-white p-4 rounded-lg shadow-sw-nested md:p-6"
                      >
                        <div className="flex flex-wrap items-start justify-between gap-3">
                          <h2 className="min-w-0 font-serif text-lg font-bold leading-tight break-words text-ink">
                            {question}
                          </h2>
                          <StatusIndicator tone={STATUS_TONE[item.status]} live={false}>
                            {t(
                              item.from_master
                                ? 'answers.fromMaster'
                                : `answers.status.${item.status}`
                            )}
                          </StatusIndicator>
                        </div>
                        {item.status === 'draft' && (
                          <p className="mt-2 text-sm text-ink-soft">{t('answers.draftHint')}</p>
                        )}
                        {item.from_master && (
                          <p className="mt-2 text-sm text-ink-soft">
                            {t('answers.fromMasterHint')}
                          </p>
                        )}
                        <Textarea
                          aria-label={t('answers.answerLabel', { question })}
                          placeholder={t('answers.placeholder')}
                          className="mt-3 min-h-24 p-3 [field-sizing:content]"
                          value={text}
                          onChange={(e) =>
                            setEdits((current) => ({
                              ...current,
                              [item.answer_id]: e.target.value,
                            }))
                          }
                          onKeyDown={(e) => {
                            if (e.key === 'Enter') e.stopPropagation();
                          }}
                        />
                        <div className="mt-3 flex flex-wrap gap-3">
                          <Button
                            type="button"
                            size="sm"
                            disabled={!changed || busy}
                            onClick={() => void save(item, { answer: text })}
                          >
                            {t('answers.save')}
                          </Button>
                          {item.status === 'draft' && !changed && (
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              disabled={busy}
                              onClick={() => void save(item, { status: 'ready' })}
                            >
                              <Check aria-hidden="true" />
                              {t('answers.confirm')}
                            </Button>
                          )}
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            disabled={!text.trim()}
                            onClick={() => void copy(text.trim())}
                          >
                            <Copy aria-hidden="true" />
                            {t('answers.copy')}
                          </Button>
                          <Button
                            type="button"
                            size="sm"
                            variant="ghost"
                            className="ml-auto"
                            disabled={busy}
                            onClick={() => setPendingDelete(item)}
                          >
                            {t('answers.delete')}
                          </Button>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              </>
            )}

            {resumeId && aboutYou.length > 0 && (
              <section
                aria-labelledby="answers-about-you"
                className="border border-ink bg-white p-4 rounded-lg shadow-sw-nested md:p-6"
              >
                <h2
                  id="answers-about-you"
                  className="font-serif text-lg font-semibold leading-tight text-ink"
                >
                  {t('answers.aboutYou.title')}
                </h2>
                <p className="mt-2 max-w-[65ch] text-sm text-ink-soft">
                  {t('answers.aboutYou.description')}
                </p>
                <dl className="mt-4 divide-y divide-ink border-t border-ink">
                  {aboutYou.map((fact) => (
                    <div
                      key={fact.key}
                      className="flex flex-wrap items-start justify-between gap-3 py-3"
                    >
                      <div className="min-w-0 space-y-1">
                        <dt className="font-sans text-sm font-medium text-ink">
                          {t(`career.about.${fact.key}`)}
                        </dt>
                        <dd className="whitespace-pre-wrap break-words text-sm text-ink-soft">
                          {fact.answer || t('answers.aboutYou.missing')}
                        </dd>
                      </div>
                      {fact.answer && (
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          onClick={() => void copy(fact.answer)}
                        >
                          <Copy aria-hidden="true" />
                          {t('answers.copy')}
                        </Button>
                      )}
                    </div>
                  ))}
                </dl>
                <Link
                  href="/profile"
                  className={buttonClass({ variant: 'outline', size: 'sm', className: 'mt-4' })}
                >
                  {t('answers.aboutYou.edit')}
                </Link>
              </section>
            )}

            {!resumeId && (
              <p className="max-w-[65ch] text-sm text-ink-soft">
                {t('answers.elsewhere')}{' '}
                <Link
                  href="/profile"
                  className="font-medium text-primary underline underline-offset-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                >
                  {t('answers.elsewhereLink')}
                </Link>
              </p>
            )}

            <form onSubmit={(event) => void add(event)} className="space-y-2">
              <Label htmlFor="new-question">{t('answers.addLabel')}</Label>
              <div className="flex flex-wrap gap-3">
                <Input
                  id="new-question"
                  className="min-w-0 flex-1"
                  placeholder={t('answers.addPlaceholder')}
                  value={newQuestion}
                  onChange={(e) => setNewQuestion(e.target.value)}
                  maxLength={500}
                  autoComplete="off"
                />
                <Button type="submit" variant="outline" disabled={!newQuestion.trim() || adding}>
                  <Plus aria-hidden="true" />
                  {t('answers.add')}
                </Button>
              </div>
            </form>
          </>
        )}
      </div>

      <ConfirmDialog
        open={pendingDelete !== null}
        onOpenChange={(open) => !open && setPendingDelete(null)}
        title={t('answers.deleteTitle')}
        description={t('answers.deleteDescription')}
        confirmLabel={t('answers.delete')}
        cancelLabel={t('common.cancel')}
        onConfirm={() => void confirmDelete()}
        variant="danger"
      />
    </PageFrame>
  );
}
