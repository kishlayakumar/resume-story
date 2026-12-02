'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { ArrowSquareOut, ArrowsClockwise, SpinnerGap } from '@phosphor-icons/react';
import { useAgentStart } from '@/components/agent/agent-task-status';
import { ApplicationAgentStatus } from '@/components/application/application-agent-status';
import { FitPanel } from '@/components/application/fit-panel';
import { PrepView } from '@/components/application/prep-view';
import { RejectionPanel } from '@/components/application/rejection-panel';
import { ReplyBox } from '@/components/application/reply-box';
import { Timeline } from '@/components/application/timeline';
import { SectionNav } from '@/components/common/section-nav';
import { Alert } from '@/components/ui/alert';
import { Button, buttonClass } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { PageFrame } from '@/components/ui/page-frame';
import { PageHeader } from '@/components/ui/page-header';
import { PanelHeader } from '@/components/ui/panel-header';
import { SegmentedControl } from '@/components/ui/segmented-control';
import { StatusIndicator } from '@/components/ui/status-indicator';
import { useAgentRefresh } from '@/hooks/use-agent-refresh';
import { fetchAgentState, startApplicationRun, type AgentState } from '@/lib/api/agent';
import { fetchProfile, type ProfileQuestion } from '@/lib/api/profile';
import {
  APPLICATION_STATUS_ORDER,
  analyseJob,
  getApplicationDetail,
  translateJob,
  updateApplication,
  type ApplicationDetail,
  type ApplicationStatus,
} from '@/lib/api/tracker';
import { useStatusCache } from '@/lib/context/status-cache';
import { formatDate } from '@/lib/format-date';
import { useTranslations } from '@/lib/i18n';

const CARD = 'border border-ink bg-white p-6 rounded-lg shadow-sw-nested';
const SELECT =
  'h-10 rounded-md border border-field bg-white px-3 text-sm text-ink focus-visible:outline-none focus-visible:border-primary focus-visible:ring-1 focus-visible:ring-primary disabled:opacity-50';

/** The one thing to do next on an application, from where it stands. */
type Step = 'read' | 'make' | 'send' | 'wait' | 'reply' | 'interview' | 'offer';

function nextStep(detail: ApplicationDetail): Step | null {
  if (detail.status === 'rejected') return null;
  if (!detail.has_resume) return detail.job?.has_keywords ? 'make' : 'read';
  if (detail.status === 'saved') return 'send';
  if (detail.status === 'response') return 'reply';
  if (detail.status === 'interview') return 'interview';
  if (detail.status === 'accepted') return 'offer';
  return 'wait';
}

/**
 * One application from saved to settled. Top to bottom: what to do next, how the master
 * CV fits the job, the posting itself (in English when it was not), the documents, and
 * the interview preparation. The right column is the application's history, with the
 * box where a pasted reply moves the card.
 *
 * In agent mode a saved posting is on the agent's queue: the page says where that is
 * and fills in as the agent writes. With the app's own model the user starts each step.
 */
export function ApplicationView({ applicationId }: { applicationId: string }) {
  const { t, locale } = useTranslations();
  const { status: systemStatus, isLoading: statusLoading } = useStatusCache();
  const agentMode = !statusLoading && Boolean(systemStatus?.agent_mode);
  const [detail, setDetail] = useState<ApplicationDetail | null>(null);
  const [onFile, setOnFile] = useState<ProfileQuestion[]>([]);
  const [agent, setAgent] = useState<AgentState | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [loadError, setLoadError] = useState(false);
  const [version, setVersion] = useState<'english' | 'original'>('english');
  const [working, setWorking] = useState<'analyse' | 'translate' | 'move' | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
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
      const [next, profile, agentState] = await Promise.all([
        getApplicationDetail(applicationId),
        // The page works without the career file; only the "on file" marks are missing.
        fetchProfile().catch(() => null),
        // Who is there to take work. Without it the page still shows the task itself.
        agentMode ? fetchAgentState().catch(() => null) : null,
      ]);
      if (!isCurrent()) return;
      setDetail(next);
      setAgent(agentState);
      if (profile) {
        setOnFile(profile.questions.filter((item) => item.job_id === next.job_id && item.answer));
      }
      setLoadError(false);
    } catch (err) {
      if (!isCurrent()) return;
      console.error('Failed to load the application:', err);
      setLoadError(true);
    } finally {
      if (isCurrent()) setLoaded(true);
    }
  }, [applicationId, agentMode]);

  useEffect(() => {
    void load();
  }, [load]);
  // The agent saves the translation, the resume and the answers from outside the app.
  useAgentRefresh(agentMode, load);
  // A document that is missing is written by the same task that prepares an
  // application: it does only the steps whose result is not there yet.
  const writeMissing = useAgentStart(
    () => startApplicationRun(applicationId),
    () => void load()
  );

  const runModel = async (kind: 'analyse' | 'translate') => {
    if (working) return;
    setWorking(kind);
    setActionError(null);
    try {
      setDetail(await (kind === 'analyse' ? analyseJob : translateJob)(applicationId));
    } catch (err) {
      console.error(`Failed to ${kind} the posting:`, err);
      setActionError(t(`applicationPage.errors.${kind}`));
    } finally {
      setWorking(null);
    }
  };

  const moveTo = async (status: ApplicationStatus) => {
    if (working || !detail || status === detail.status) return;
    setWorking('move');
    setActionError(null);
    try {
      await updateApplication(applicationId, { status });
      await load();
    } catch (err) {
      console.error('Failed to move the application:', err);
      setActionError(t('tracker.errors.moveFailed'));
    } finally {
      setWorking(null);
    }
  };

  if (!loaded) {
    return (
      <PageFrame>
        <p className="flex items-center gap-2 p-12 font-sans text-sm text-steel">
          <SpinnerGap aria-hidden="true" className="size-4 animate-spin" />
          {t('common.loading')}
        </p>
      </PageFrame>
    );
  }

  if (!detail) {
    return (
      <PageFrame>
        <PageHeader>
          <SectionNav current="applications" />
          <PageHeader.Title>{t('applicationPage.notFoundTitle')}</PageHeader.Title>
        </PageHeader>
        <div className="px-4 py-8 md:p-12">
          <Alert tone="error" title={t('tracker.modal.loadFailed')}>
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
        </div>
      </PageFrame>
    );
  }

  const job = detail.job;
  const step = nextStep(detail);
  const foreign = Boolean(job?.language && job.language !== 'en');
  const showingEnglish = Boolean(job?.translation) && version === 'english';
  const prep = detail.interview_prep;
  const showPrep = Boolean(prep) || ['response', 'interview'].includes(detail.status);
  // In agent mode the agent reads the posting and writes the documents on its own.
  const agentWrites = agentMode && (step === 'read' || step === 'make');
  // While the application is on the queue nothing else is started for it. And while
  // the agent is at work its own verdict is on the way: the word match, which reads
  // low for a CV in other words, is not shown in the meantime.
  const runOpen = ['queued', 'running'].includes(detail.agent_run?.status ?? '');
  const showFit = detail.fit.available && (Boolean(detail.fit.judged) || !(agentMode && runOpen));
  const meta = [
    detail.company || t('tracker.card.companyUnknown'),
    job?.country || job?.location,
    job?.country && job.location ? job.location : null,
  ]
    .filter(Boolean)
    .join(' · ');

  return (
    <PageFrame>
      <PageHeader>
        <SectionNav current="applications" />
        <PageHeader.Title>{detail.role || t('tracker.card.roleUnknown')}</PageHeader.Title>
        <PageHeader.Subtitle>{meta}</PageHeader.Subtitle>
        <PageHeader.Actions>
          <label className="flex items-center gap-2 font-sans text-sm font-medium text-ink">
            {t('applicationPage.stage')}
            <select
              className={SELECT}
              value={detail.status}
              disabled={working === 'move'}
              onChange={(e) => void moveTo(e.target.value as ApplicationStatus)}
            >
              {APPLICATION_STATUS_ORDER.map((status) => (
                <option key={status} value={status}>
                  {t(`tracker.columns.${status}`)}
                </option>
              ))}
            </select>
          </label>
          {detail.applied_at && detail.status !== 'saved' && (
            <span className="font-sans text-sm tabular-nums text-steel">
              {t('applicationPage.appliedOn', {
                date: formatDate(detail.applied_at, locale, {
                  month: 'short',
                  day: '2-digit',
                  year: 'numeric',
                }),
              })}
            </span>
          )}
          {job?.source_url && (
            <a
              href={job.source_url}
              target="_blank"
              rel="noopener noreferrer"
              className={buttonClass({ variant: 'outline' })}
            >
              <ArrowSquareOut aria-hidden="true" />
              {t('applicationPage.openPosting')}
            </a>
          )}
        </PageHeader.Actions>
      </PageHeader>

      <div className="grid gap-12 px-4 py-8 md:p-12 lg:grid-cols-3">
        <div className="min-w-0 space-y-12 lg:col-span-2">
          {loadError && <Alert tone="error">{t('applicationPage.refreshFailed')}</Alert>}
          {actionError && <Alert tone="error">{actionError}</Alert>}
          {writeMissing.error && <Alert tone="error">{writeMissing.error}</Alert>}

          {agentMode && (
            <ApplicationAgentStatus
              detail={detail}
              agent={agent}
              offerStart={agentWrites}
              onChanged={() => void load()}
            />
          )}

          {step && !agentWrites && (
            <section aria-labelledby="application-next" className={CARD}>
              <p className="font-sans text-sm font-medium text-primary">
                {t('applicationPage.next.label')}
              </p>
              <h2
                id="application-next"
                className="mt-1 font-serif text-xl font-semibold leading-tight text-ink"
              >
                {t(`applicationPage.next.${step}.title`)}
              </h2>
              <p className="mt-2 max-w-[65ch] text-sm text-ink-soft">
                {t(`applicationPage.next.${step}.description`)}
              </p>
              <div className="mt-4 flex flex-wrap gap-3">
                {step === 'read' && (
                  <Button
                    type="button"
                    onClick={() => void runModel('analyse')}
                    disabled={working === 'analyse'}
                  >
                    {working === 'analyse' && (
                      <SpinnerGap aria-hidden="true" className="animate-spin" />
                    )}
                    {t('applicationPage.analyse')}
                  </Button>
                )}
                {step === 'make' && (
                  <Link
                    href={`/tailor?application=${detail.application_id}`}
                    className={buttonClass()}
                  >
                    {t('applicationPage.tailorHere')}
                  </Link>
                )}
                {step === 'send' && (
                  <Button type="button" onClick={() => void moveTo('applied')}>
                    {t('applicationPage.markApplied')}
                  </Button>
                )}
                {(step === 'reply' || step === 'interview') &&
                  (prep ? (
                    <a href="#application-prep" className={buttonClass()}>
                      {t('applicationPage.prep.open')}
                    </a>
                  ) : (
                    agentMode &&
                    detail.has_resume && (
                      <Button
                        type="button"
                        disabled={runOpen || writeMissing.starting}
                        onClick={() => void writeMissing.start()}
                      >
                        {t('applicationPage.prep.write')}
                      </Button>
                    )
                  ))}
                {step === 'offer' && detail.has_resume && (
                  <Link href={`/answers?resume=${detail.resume_id}`} className={buttonClass()}>
                    {t('applicationPage.documents.answers')}
                  </Link>
                )}
              </div>
            </section>
          )}

          {detail.status === 'rejected' && (
            <section aria-labelledby="application-rejection">
              <PanelHeader title={t('rejection.title')} titleId="application-rejection" />
              <div className={CARD}>
                <RejectionPanel
                  // A finished review saved new text to these fields: show it.
                  key={`${detail.application_id}:${detail.rejection_stage ?? ''}:${
                    detail.rejection_run?.status === 'done' ? detail.rejection_run.run_id : ''
                  }`}
                  application={detail}
                  onSaved={() => void load()}
                  agentMode={agentMode}
                  agent={agent}
                />
              </div>
            </section>
          )}

          <section aria-labelledby="application-fit">
            <PanelHeader tone="input" title={t('fit.title')} titleId="application-fit" />
            <div className={CARD}>
              {job && showFit ? (
                <FitPanel
                  fit={detail.fit}
                  jobId={job.job_id}
                  onFile={onFile}
                  onSaved={() => void load()}
                />
              ) : (
                <EmptyState
                  title={t(detail.fit.available ? 'fit.judgingTitle' : 'fit.emptyTitle')}
                  description={t(agentMode ? 'fit.emptyAgent' : 'fit.emptyModel')}
                  action={
                    // In agent mode the agent reads it on its own: see the status above.
                    agentMode ? undefined : (
                      <Button
                        type="button"
                        variant="outline"
                        onClick={() => void runModel('analyse')}
                        disabled={working === 'analyse'}
                      >
                        {t('applicationPage.analyse')}
                      </Button>
                    )
                  }
                />
              )}
            </div>
          </section>

          <section aria-labelledby="application-posting">
            <PanelHeader
              tone="input"
              title={t('applicationPage.posting.title')}
              titleId="application-posting"
            >
              {job?.translation && (
                <SegmentedControl
                  aria-label={t('applicationPage.posting.version')}
                  size="sm"
                  value={version}
                  onChange={setVersion}
                  items={[
                    { value: 'english', label: t('applicationPage.posting.english') },
                    {
                      value: 'original',
                      label: job.language_name
                        ? t('applicationPage.posting.originalIn', { language: job.language_name })
                        : t('applicationPage.posting.original'),
                    },
                  ]}
                />
              )}
            </PanelHeader>
            <div className={`${CARD} space-y-4`}>
              {foreign && !job?.translation && (
                <Alert
                  tone="info"
                  title={t('applicationPage.posting.foreign', {
                    language: job?.language_name ?? '',
                  })}
                >
                  {agentMode ? (
                    <p>{t('applicationPage.posting.foreignAgent')}</p>
                  ) : (
                    <>
                      <p>{t('applicationPage.posting.foreignHint')}</p>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        className="mt-3"
                        disabled={working === 'translate'}
                        onClick={() => void runModel('translate')}
                      >
                        {working === 'translate' && (
                          <SpinnerGap aria-hidden="true" className="animate-spin" />
                        )}
                        {t('applicationPage.posting.translate')}
                      </Button>
                    </>
                  )}
                </Alert>
              )}
              <div
                // Read aloud in the language it is written in.
                lang={showingEnglish ? 'en' : (job?.language ?? undefined)}
                tabIndex={0}
                className="max-h-96 overflow-y-auto whitespace-pre-wrap break-words rounded-md bg-paper p-4 text-sm text-ink-soft focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
              >
                {(showingEnglish ? job?.translation : job?.content) ||
                  t('tracker.modal.noJobDescription')}
              </div>
            </div>
          </section>

          <section aria-labelledby="application-documents">
            <PanelHeader
              tone="output"
              title={t('applicationPage.documents.title')}
              titleId="application-documents"
            />
            {detail.has_resume ? (
              <ul className={`${CARD} divide-y divide-ink p-0`}>
                <li className="flex flex-wrap items-center justify-between gap-4 p-6">
                  <div className="min-w-0 space-y-1">
                    <p className="font-sans text-sm font-semibold text-ink">
                      {t('applicationPage.documents.resume')}
                    </p>
                    <p className="break-words text-sm text-ink-soft">
                      {detail.resume_title || t('overview.applications.untitled')}
                      {detail.score !== null &&
                        ` · ${t('overview.applications.score', { score: Math.round(detail.score) })}`}
                    </p>
                  </div>
                  <Link
                    href={`/builder?id=${detail.resume_id}`}
                    className={buttonClass({ variant: 'outline', size: 'sm' })}
                  >
                    {t('applicationPage.documents.open')}
                  </Link>
                </li>
                <li className="flex flex-wrap items-center justify-between gap-4 p-6">
                  <div className="min-w-0 space-y-1">
                    <p className="font-sans text-sm font-semibold text-ink">
                      {t('applicationPage.documents.coverLetter')}
                    </p>
                    {detail.cover_letter ? (
                      <p className="line-clamp-2 max-w-[65ch] text-sm text-ink-soft">
                        {detail.cover_letter}
                      </p>
                    ) : (
                      <StatusIndicator tone="neutral" live={false}>
                        {t('applicationPage.documents.notWritten')}
                      </StatusIndicator>
                    )}
                  </div>
                  {detail.cover_letter || !agentMode ? (
                    <Link
                      href={`/builder?id=${detail.resume_id}&tab=cover-letter`}
                      className={buttonClass({ variant: 'outline', size: 'sm' })}
                    >
                      {t('applicationPage.documents.open')}
                    </Link>
                  ) : (
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={runOpen || writeMissing.starting}
                      onClick={() => void writeMissing.start()}
                    >
                      {t('applicationPage.documents.write')}
                    </Button>
                  )}
                </li>
                <li className="flex flex-wrap items-center justify-between gap-4 p-6">
                  <div className="min-w-0 space-y-1">
                    <p className="font-sans text-sm font-semibold text-ink">
                      {t('applicationPage.documents.answers')}
                    </p>
                    <p className="text-sm text-ink-soft">
                      {detail.answers.total > 0
                        ? t('overview.applications.answersCount', {
                            ready: detail.answers.ready,
                            total: detail.answers.total,
                          })
                        : t('overview.applications.answersNone')}
                    </p>
                  </div>
                  <Link
                    href={`/answers?resume=${detail.resume_id}`}
                    className={buttonClass({ variant: 'outline', size: 'sm' })}
                  >
                    {t('applicationPage.documents.open')}
                  </Link>
                </li>
                <li className="flex flex-wrap items-center justify-between gap-4 p-6">
                  <div className="min-w-0 space-y-1">
                    <p className="font-sans text-sm font-semibold text-ink">
                      {t('applicationPage.documents.prep')}
                    </p>
                    {prep ? (
                      <p className="text-sm text-ink-soft">
                        {t('applicationPage.documents.prepSummary', {
                          questions: prep.resume_questions.length + prep.project_follow_ups.length,
                          notes: prep.company_research?.length ?? 0,
                        })}
                      </p>
                    ) : (
                      <StatusIndicator tone="neutral" live={false}>
                        {t('applicationPage.documents.notWritten')}
                      </StatusIndicator>
                    )}
                  </div>
                  {prep && (
                    <a
                      href="#application-prep"
                      className={buttonClass({ variant: 'outline', size: 'sm' })}
                    >
                      {t('applicationPage.documents.read')}
                    </a>
                  )}
                </li>
              </ul>
            ) : (
              <EmptyState
                variant="framed"
                title={t('applicationPage.documents.emptyTitle')}
                description={t('applicationPage.documents.emptyDescription')}
              />
            )}
          </section>

          {showPrep && (
            <section aria-labelledby="application-prep">
              <PanelHeader
                tone="output"
                title={t('applicationPage.prep.title')}
                titleId="application-prep"
              />
              <div className={CARD}>
                {prep ? (
                  <PrepView prep={prep} />
                ) : (
                  <div className="space-y-3">
                    <p className="text-sm text-ink-soft">{t('applicationPage.prep.empty')}</p>
                    {agentMode && detail.has_resume && (
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        disabled={runOpen || writeMissing.starting}
                        onClick={() => void writeMissing.start()}
                      >
                        {t('applicationPage.prep.write')}
                      </Button>
                    )}
                  </div>
                )}
              </div>
            </section>
          )}
        </div>

        <aside aria-labelledby="application-activity" className="min-w-0">
          <PanelHeader title={t('activity.title')} titleId="application-activity" />
          <div className={`${CARD} space-y-6`}>
            <ReplyBox applicationId={detail.application_id} onChanged={() => void load()} />
            <div className="border-t border-ink pt-6">
              <Timeline events={detail.events} onChanged={() => void load()} />
            </div>
          </div>
        </aside>
      </div>
    </PageFrame>
  );
}
