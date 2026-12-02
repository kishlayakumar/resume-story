'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { ArrowsClockwise, Plus, SpinnerGap } from '@phosphor-icons/react';
import { SectionNav } from '@/components/common/section-nav';
import { Alert } from '@/components/ui/alert';
import { Button, buttonClass } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { PageFrame } from '@/components/ui/page-frame';
import { PageHeader } from '@/components/ui/page-header';
import { PanelHeader } from '@/components/ui/panel-header';
import { StatusIndicator, type StatusTone } from '@/components/ui/status-indicator';
import { useAgentRefresh } from '@/hooks/use-agent-refresh';
import { fetchAgentState, type AgentState } from '@/lib/api/agent';
import {
  fetchOverview,
  type AnswerCounts,
  type Overview,
  type OverviewApplication,
} from '@/lib/api/answers';
import { AgentReviewStatus } from '@/components/agent/agent-review-status';
import { MasterCvUpload } from '@/components/profile/master-cv-upload';
import {
  fetchProfile,
  type MasterCvSummary,
  type MasterCvUploadResult,
  type ProfileCounts,
} from '@/lib/api/profile';
import { fetchResumeList, type ResumeListItem } from '@/lib/api/resume';
import { fetchInsights, type Insights } from '@/lib/api/tracker';
import { useStatusCache } from '@/lib/context/status-cache';
import { formatDate } from '@/lib/format-date';
import { useTranslations } from '@/lib/i18n';

const MASTER_TONE: Record<ResumeListItem['processing_status'], StatusTone> = {
  ready: 'ready',
  processing: 'active',
  pending: 'neutral',
  failed: 'error',
};
// Where an application stands in the tracker: sent ones are blue, outcomes green or red.
const TRACKER_TONE: Record<NonNullable<OverviewApplication['status']>, StatusTone> = {
  saved: 'neutral',
  applied: 'active',
  no_response: 'neutral',
  response: 'active',
  interview: 'active',
  accepted: 'ready',
  rejected: 'error',
};
const CARD = 'border border-ink bg-white p-6 rounded-lg shadow-sw-nested';

/**
 * The destination of an application, drawn like a postmark: the country's two-letter code in
 * a double ring. Decorative, because the country is also written out beside it.
 */
function CountryStamp({ code }: { code: string }) {
  return (
    <span
      aria-hidden="true"
      className="mt-1 flex size-8 shrink-0 -rotate-6 items-center justify-center rounded-full border border-primary font-sans text-xs font-semibold text-primary ring-1 ring-primary ring-offset-2 ring-offset-white"
    >
      {code}
    </span>
  );
}

/** Ready, to-check and waiting counts of a list of answers, shown as three status lines. */
export function AnswerCountLine({ counts }: { counts: AnswerCounts }) {
  const { t } = useTranslations();
  return (
    <div className="flex flex-wrap gap-x-6 gap-y-2">
      <StatusIndicator tone="ready" live={false}>
        {t('answers.counts.ready', { count: counts.ready })}
      </StatusIndicator>
      {counts.draft > 0 && (
        <StatusIndicator tone="warning" live={false}>
          {t('answers.counts.draft', { count: counts.draft })}
        </StatusIndicator>
      )}
      {counts.needs_input > 0 && (
        <StatusIndicator tone="active" live={false}>
          {t('answers.counts.needs_input', { count: counts.needs_input })}
        </StatusIndicator>
      )}
    </div>
  );
}

/**
 * What the applications so far say about the search: how often a person answers, the
 * stage most rejections happen at, requirements several postings ask for that the master
 * CV does not show, and what the user wrote down after each rejection.
 */
function InsightsPanel({ insights }: { insights: Insights }) {
  const { t } = useTranslations();
  const figures: [string, string][] = [
    [t('insights.sent'), String(insights.sent)],
    [
      t('insights.replyRate'),
      insights.reply_rate === null ? '-' : `${Math.round(insights.reply_rate)}%`,
    ],
    [t('insights.interviews'), String(insights.interviews)],
    [t('insights.offers'), String(insights.offers)],
  ];
  return (
    <div className={`${CARD} space-y-6`}>
      <dl className="grid grid-cols-2 gap-6 sm:grid-cols-4">
        {figures.map(([label, value]) => (
          <div key={label}>
            <dt className="font-sans text-sm text-steel">{label}</dt>
            <dd className="mt-1 font-serif text-3xl font-semibold tabular-nums text-ink">
              {value}
            </dd>
          </div>
        ))}
      </dl>
      {insights.focus && (
        <Alert
          tone="info"
          title={t('insights.focusTitle', {
            count: insights.rejections_by_stage[insights.focus] ?? 0,
            stage: t(`rejection.stages.${insights.focus}`),
          })}
        >
          {t(`rejection.guide.${insights.focus}.1`)}
        </Alert>
      )}
      {insights.top_gaps.length > 0 && (
        <div>
          <h3 className="font-sans text-sm font-semibold text-ink">{t('insights.gapsTitle')}</h3>
          <p className="mt-1 text-sm text-ink-soft">{t('insights.gapsHint')}</p>
          <ul className="mt-3 flex flex-wrap gap-2">
            {insights.top_gaps.map((gap) => (
              <li
                key={gap.keyword}
                className="rounded-md border border-ink bg-paper px-2 py-1 text-sm text-ink-soft"
              >
                {gap.keyword}
                <span className="ml-2 tabular-nums text-steel">{gap.count}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {insights.waiting.length > 0 && (
        <div>
          <h3 className="font-sans text-sm font-semibold text-ink">{t('insights.waitingTitle')}</h3>
          <ul className="mt-2 space-y-1">
            {insights.waiting.map((item) => (
              <li key={item.application_id} className="text-sm text-ink-soft">
                <Link
                  href={`/applications/${item.application_id}`}
                  className="font-medium text-primary underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                >
                  {[item.role, item.company].filter(Boolean).join(', ') ||
                    t('overview.applications.untitled')}
                </Link>{' '}
                {t('insights.waitingDays', { days: item.days })}
              </li>
            ))}
          </ul>
        </div>
      )}
      {insights.lessons.length > 0 && (
        <div>
          <h3 className="font-sans text-sm font-semibold text-ink">{t('insights.lessonsTitle')}</h3>
          <ul className="mt-2 space-y-3">
            {insights.lessons.map((item) => (
              <li key={item.application_id} className="text-sm text-ink-soft">
                <p className="whitespace-pre-wrap">{item.lessons}</p>
                <p className="mt-1 text-steel">
                  {[item.role, item.company].filter(Boolean).join(', ')}
                </p>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

/**
 * The home page in agent mode. Three steps, top to bottom: the one master CV and the
 * career file behind it, a new application (a job posting and its country), and every
 * application with its stage, its resume and its answers. Below: what the applications
 * so far say about the search, and the answers recruiters always ask for.
 */
export function ApplicationsHome() {
  const { t, locale } = useTranslations();
  const { setHasMasterResume } = useStatusCache();
  const [master, setMaster] = useState<ResumeListItem | null>(null);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [career, setCareer] = useState<ProfileCounts | null>(null);
  const [summary, setSummary] = useState<MasterCvSummary | null>(null);
  const [agent, setAgent] = useState<AgentState | null>(null);
  const [uploadNote, setUploadNote] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [insights, setInsights] = useState<Insights | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [loadError, setLoadError] = useState(false);
  const requestRef = useRef(0);
  const mountedRef = useRef(true);
  // Read through a ref so `load` keeps one identity for the refresh timer.
  const setHasMasterRef = useRef(setHasMasterResume);
  useEffect(() => {
    setHasMasterRef.current = setHasMasterResume;
  }, [setHasMasterResume]);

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
      const [resumes, next, profile, learned, agentState] = await Promise.all([
        fetchResumeList(true),
        fetchOverview(),
        // The page stands without these; their sections are simply not shown.
        fetchProfile().catch(() => null),
        fetchInsights().catch(() => null),
        fetchAgentState().catch(() => null),
      ]);
      if (!isCurrent()) return;
      setAgent(agentState);
      setCareer(profile?.counts ?? null);
      setSummary(profile?.master ?? null);
      setInsights(learned);
      const masters = resumes.filter((resume) => resume.is_master);
      setMaster(masters.find((resume) => resume.is_default_master) ?? masters[0] ?? null);
      setHasMasterRef.current(masters.length > 0);
      setOverview(next);
      setLoadError(false);
    } catch (err) {
      if (!isCurrent()) return;
      console.error('Failed to load the applications overview:', err);
      setLoadError(true);
    } finally {
      if (isCurrent()) setLoaded(true);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);
  // The agent saves from outside the app: new resumes and answers appear on their own.
  useAgentRefresh(true, load);

  // Resumes are cut from the structured copy of the master CV, so that is what "ready" means.
  const masterReady =
    Boolean(master) && (summary ? summary.has_base : master?.processing_status === 'ready');

  // Uploaded, and waiting for the agent to read it into what resumes are cut from.
  const notRead =
    master !== null &&
    summary !== null &&
    !summary.has_base &&
    !['processing', 'failed'].includes(master.processing_status);

  const handleUploaded = (result: MasterCvUploadResult) => {
    setUploadError(null);
    setUploadNote(
      [
        t(result.replaced ? 'career.document.replaced' : 'career.document.uploaded'),
        result.questions_added > 0
          ? t('career.document.questionsFound', { count: result.questions_added })
          : '',
        // The copy resumes are cut from was read from the earlier text. When the agent
        // was handed the new one, the note under the card says so instead.
        result.replaced && result.master.has_base && !result.review_started
          ? t('career.document.replacedAgent')
          : '',
      ]
        .filter(Boolean)
        .join(' ')
    );
    void load();
  };
  const handleUploadError = (message: string) => {
    setUploadNote(null);
    setUploadError(message);
  };
  const applications = overview?.applications ?? [];

  const applicationMeta = (application: OverviewApplication): string =>
    [
      application.company,
      application.country || application.location,
      formatDate(application.updated_at || application.created_at || '', locale, {
        month: 'short',
        day: '2-digit',
        year: 'numeric',
      }),
    ]
      .filter(Boolean)
      .join(' · ');

  return (
    <PageFrame>
      <PageHeader>
        <SectionNav current="applications" />
        <PageHeader.Title>{t('overview.title')}</PageHeader.Title>
        <PageHeader.Subtitle>{t('overview.subtitle')}</PageHeader.Subtitle>
      </PageHeader>

      <div className="space-y-12 px-4 py-8 md:p-12">
        {loadError && (
          <Alert tone="error" title={t('overview.loadFailed')}>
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

        {!loaded ? (
          <p className="flex items-center gap-2 font-mono text-xs font-bold text-steel">
            <SpinnerGap aria-hidden="true" className="size-4 animate-spin" />
            {t('common.loading')}
          </p>
        ) : (
          <>
            <section aria-labelledby="overview-master">
              <PanelHeader
                tone="input"
                title={t('overview.master.heading')}
                titleId="overview-master"
              />
              {master ? (
                <div className={`${CARD} flex flex-wrap items-center justify-between gap-6`}>
                  <div className="min-w-0 space-y-2">
                    <p className="font-serif text-xl font-semibold leading-tight break-words text-ink">
                      {master.title || master.filename || t('overview.master.fallbackTitle')}
                    </p>
                    <p className="max-w-[60ch] text-sm text-ink-soft">
                      {t('overview.master.description')}
                    </p>
                    <div className="flex flex-wrap gap-x-6 gap-y-2">
                      {/* Not read yet is explained in the note under the card. */}
                      {!notRead && (
                        <StatusIndicator tone={MASTER_TONE[master.processing_status]}>
                          {t(`dashboard.status.${master.processing_status}`)}
                        </StatusIndicator>
                      )}
                      {career && career.open > 0 && (
                        <StatusIndicator tone="active" live={false}>
                          {t('career.questions.open', { count: career.open })}
                        </StatusIndicator>
                      )}
                      {career && career.answered > 0 && (
                        <StatusIndicator tone="warning" live={false}>
                          {t('career.master.waiting', { count: career.answered })}
                        </StatusIndicator>
                      )}
                    </div>
                  </div>
                  {/* It is read, added to and downloaded on its own page; this card only leads there. */}
                  <div className="flex flex-wrap gap-3">
                    <Link href="/profile" className={buttonClass({ variant: 'outline' })}>
                      {t('overview.master.open')}
                    </Link>
                    <MasterCvUpload
                      label={t('career.document.replace')}
                      variant="outline"
                      onUploaded={handleUploaded}
                      onError={handleUploadError}
                    />
                  </div>
                </div>
              ) : (
                !loadError && (
                  <EmptyState
                    variant="framed"
                    title={t('overview.master.emptyTitle')}
                    description={t('overview.master.emptyDescription')}
                    action={
                      <MasterCvUpload
                        label={t('career.document.upload')}
                        onUploaded={handleUploaded}
                        onError={handleUploadError}
                      />
                    }
                  />
                )
              )}
              {/* Uploading stores the document; reading it is the agent's step. The app hands
                  it over itself where it can, and says what is happening either way. */}
              <AgentReviewStatus
                agent={agent}
                notRead={notRead}
                onChanged={() => void load()}
                className="mt-4"
              />
              {uploadError && (
                <Alert tone="error" className="mt-4">
                  {uploadError}
                </Alert>
              )}
              {uploadNote && (
                <p role="status" className="mt-3 text-sm text-ink-soft">
                  {uploadNote}
                </p>
              )}
            </section>

            <section aria-labelledby="overview-apply">
              <PanelHeader
                tone="input"
                title={t('overview.apply.heading')}
                titleId="overview-apply"
              />
              <div className={`${CARD} flex flex-wrap items-center justify-between gap-6`}>
                <div className="space-y-2">
                  <p className="max-w-[60ch] text-sm text-ink-soft">
                    {t('overview.apply.description')}
                  </p>
                  {!masterReady && (
                    <p className="font-sans text-sm font-medium text-warning-text">
                      {t(master ? 'overview.apply.needsBase' : 'overview.apply.needsMaster')}
                    </p>
                  )}
                </div>
                {masterReady ? (
                  <Link href="/apply" className={buttonClass({ size: 'lg' })}>
                    <Plus aria-hidden="true" />
                    {t('overview.apply.action')}
                  </Link>
                ) : (
                  <Button type="button" size="lg" disabled>
                    <Plus aria-hidden="true" />
                    {t('overview.apply.action')}
                  </Button>
                )}
              </div>
            </section>

            <section aria-labelledby="overview-applications">
              <PanelHeader
                tone="output"
                title={t('overview.applications.heading')}
                titleId="overview-applications"
              >
                <span className="font-sans text-sm tabular-nums text-steel">
                  {applications.length}
                </span>
              </PanelHeader>
              {applications.length === 0 ? (
                <EmptyState
                  variant="framed"
                  title={t('overview.applications.emptyTitle')}
                  description={t('overview.applications.emptyDescription')}
                />
              ) : (
                <ul className="space-y-4">
                  {applications.map((application) => (
                    <li key={application.application_id ?? application.resume_id} className={CARD}>
                      <div className="flex flex-wrap items-start justify-between gap-4">
                        <div className="flex min-w-0 items-start gap-4">
                          {application.country_code && (
                            <CountryStamp code={application.country_code} />
                          )}
                          <div className="min-w-0 space-y-1">
                            <p className="font-serif text-lg font-semibold leading-tight break-words text-ink">
                              {application.title ||
                                application.role ||
                                t('overview.applications.untitled')}
                            </p>
                            <p className="font-sans text-sm tabular-nums text-steel">
                              {applicationMeta(application)}
                            </p>
                          </div>
                        </div>
                        <div className="flex flex-wrap items-center gap-4">
                          {application.score !== null && (
                            <span className="font-sans text-sm font-medium tabular-nums text-ink">
                              {t('overview.applications.score', {
                                score: Math.round(application.score),
                              })}
                            </span>
                          )}
                          {application.status && (
                            <StatusIndicator tone={TRACKER_TONE[application.status]} live={false}>
                              {t(`tracker.columns.${application.status}`)}
                            </StatusIndicator>
                          )}
                        </div>
                      </div>
                      <div className="mt-4 flex flex-wrap items-center gap-3">
                        {application.application_id && (
                          <Link
                            href={`/applications/${application.application_id}`}
                            className={buttonClass({ size: 'sm' })}
                          >
                            {t('overview.applications.open')}
                          </Link>
                        )}
                        {application.resume_id ? (
                          <>
                            <Link
                              href={`/builder?id=${application.resume_id}`}
                              className={buttonClass({ variant: 'outline', size: 'sm' })}
                            >
                              {t('overview.applications.resume')}
                            </Link>
                            <Link
                              href={`/answers?resume=${application.resume_id}`}
                              className={buttonClass({ variant: 'outline', size: 'sm' })}
                            >
                              {application.answers.total > 0
                                ? t('overview.applications.answersCount', {
                                    ready: application.answers.ready,
                                    total: application.answers.total,
                                  })
                                : t('overview.applications.answersNone')}
                            </Link>
                          </>
                        ) : (
                          <StatusIndicator tone="neutral" live={false}>
                            {t('overview.applications.noResume')}
                          </StatusIndicator>
                        )}
                        {application.answers.needs_input > 0 && (
                          <StatusIndicator tone="active" live={false}>
                            {t('overview.applications.waiting', {
                              count: application.answers.needs_input,
                            })}
                          </StatusIndicator>
                        )}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            {insights && insights.sent > 0 && (
              <section aria-labelledby="overview-insights">
                <PanelHeader title={t('insights.heading')} titleId="overview-insights" />
                <InsightsPanel insights={insights} />
              </section>
            )}

            {overview && (
              <section aria-labelledby="overview-faq">
                <PanelHeader title={t('overview.faq.heading')} titleId="overview-faq" />
                <div className={`${CARD} flex flex-wrap items-center justify-between gap-6`}>
                  <div className="space-y-3">
                    <p className="max-w-[60ch] text-sm text-ink-soft">
                      {t('overview.faq.description')}
                    </p>
                    <AnswerCountLine counts={overview.faq} />
                  </div>
                  <Link href="/answers" className={buttonClass({ variant: 'outline' })}>
                    {t('overview.faq.open')}
                  </Link>
                </div>
              </section>
            )}
          </>
        )}
      </div>
    </PageFrame>
  );
}
