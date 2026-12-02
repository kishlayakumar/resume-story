'use client';

import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  ArrowsClockwise,
  Check,
  DownloadSimple,
  Plus,
  SpinnerGap,
  Trash,
  UploadSimple,
} from '@phosphor-icons/react';
import {
  AgentReviewStatus,
  AutoStartSwitch,
  useMasterReview,
} from '@/components/agent/agent-review-status';
import { MarkdownView } from '@/components/common/markdown-view';
import { SectionNav } from '@/components/common/section-nav';
import { MasterCvUpload } from '@/components/profile/master-cv-upload';
import { Alert } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { PageFrame } from '@/components/ui/page-frame';
import { PageHeader } from '@/components/ui/page-header';
import { PanelHeader } from '@/components/ui/panel-header';
import { SegmentedControl } from '@/components/ui/segmented-control';
import { StatusIndicator, type StatusTone } from '@/components/ui/status-indicator';
import { Textarea } from '@/components/ui/textarea';
import { useAgentRefresh } from '@/hooks/use-agent-refresh';
import { fetchAgentState, type AgentState } from '@/lib/api/agent';
import {
  DOCUMENT_KINDS,
  addProfileQuestion,
  addProfileText,
  deleteProfileDocument,
  deleteProfileQuestion,
  downloadMasterCvPdf,
  fetchMasterCv,
  fetchProfile,
  updateProfileQuestion,
  uploadProfileDocuments,
  type DocumentKind,
  type MasterCv,
  type MasterCvUploadResult,
  type Profile,
  type ProfileQuestion,
  type QuestionStatus,
} from '@/lib/api/profile';
import { useStatusCache } from '@/lib/context/status-cache';
import { formatDate } from '@/lib/format-date';
import { useTranslations } from '@/lib/i18n';
import { cn } from '@/lib/utils';
import { downloadBlobAsFile, masterCvFilename } from '@/lib/utils/download';

const CARD = 'border border-ink bg-white p-6 rounded-lg shadow-sw-nested';
const QUESTION_TONE: Record<QuestionStatus, StatusTone> = {
  open: 'active',
  answered: 'ready',
  merged: 'ready',
  skipped: 'neutral',
};
const ACCEPTED_FILES = '.pdf,.docx,.txt,.md';
/** The topic the server files the standard facts about the user under. */
const ABOUT_YOU_TOPIC = 'About you';

/** One question about the user's career, with the box they answer it in. */
function QuestionCard({
  question,
  onChanged,
}: {
  question: ProfileQuestion;
  onChanged: () => void;
}) {
  const { t } = useTranslations();
  const [text, setText] = useState(question.answer);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const fieldId = `question-${question.question_id}`;
  const dirty = text.trim() !== question.answer.trim();
  // A standard fact is stored in English and shown in the reader's language.
  const asked = question.key ? t(`career.about.${question.key}`) : question.question;
  const fromDocument = question.source === 'document' && Boolean(question.answer);

  const run = async (action: () => Promise<unknown>) => {
    setBusy(true);
    setError(false);
    try {
      await action();
      onChanged();
    } catch (err) {
      console.error('Failed to update the question:', err);
      setError(true);
    } finally {
      setBusy(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter') e.stopPropagation();
  };

  return (
    <li className={CARD}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="max-w-[65ch] space-y-1">
          <Label htmlFor={fieldId} className="leading-snug">
            {asked}
          </Label>
          {/* Why it is asked: the line on a resume that the answer completes. */}
          {question.purpose && (
            <p className="text-sm text-steel">
              {t('career.questionPurpose', { line: question.purpose })}
            </p>
          )}
        </div>
        <StatusIndicator tone={QUESTION_TONE[question.status]} live={false}>
          {t(
            fromDocument
              ? 'career.questionStatus.document'
              : `career.questionStatus.${question.status}`
          )}
        </StatusIndicator>
      </div>
      <Textarea
        id={fieldId}
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={handleKeyDown}
        placeholder={t('career.answerPlaceholder')}
        rows={3}
        className="mt-3 max-h-80 [field-sizing:content]"
      />
      {error && (
        <Alert tone="error" className="mt-3">
          {t('career.saveFailed')}
        </Alert>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <Button
          type="button"
          size="sm"
          disabled={busy || !dirty}
          onClick={() =>
            void run(() => updateProfileQuestion(question.question_id, { answer: text }))
          }
        >
          {busy ? (
            <SpinnerGap aria-hidden="true" className="animate-spin" />
          ) : (
            <Check aria-hidden="true" />
          )}
          {t('career.saveAnswer')}
        </Button>
        {question.status === 'open' && (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            disabled={busy}
            onClick={() =>
              void run(() => updateProfileQuestion(question.question_id, { status: 'skipped' }))
            }
          >
            {t('career.skip')}
          </Button>
        )}
        <Button
          type="button"
          variant="ghost"
          size="sm"
          disabled={busy}
          aria-label={t('career.deleteQuestion')}
          onClick={() => void run(() => deleteProfileQuestion(question.question_id))}
        >
          <Trash aria-hidden="true" />
        </Button>
      </div>
    </li>
  );
}

/**
 * The master CV: the one record of everything about the user. It is uploaded as a
 * document, shown here to read, and downloaded as it is (a plain PDF, or its text to
 * edit and upload again). It is never what gets sent: a resume is cut from it for
 * each job, and that is where a design is chosen.
 * Below the document are the pending questions. Every answer is written into the
 * document, so answering is how the master CV grows. Older CVs, cover letters and
 * postings sit under it as extra sources.
 */
export function CareerFileView() {
  const { t, locale } = useTranslations();
  const { status: systemStatus, isLoading: statusLoading } = useStatusCache();
  const agentMode = !statusLoading && Boolean(systemStatus?.agent_mode);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [master, setMaster] = useState<MasterCv | null>(null);
  const [agent, setAgent] = useState<AgentState | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [loadError, setLoadError] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [uploadNotes, setUploadNotes] = useState<string[]>([]);
  const [kind, setKind] = useState<DocumentKind>('resume');
  const [uploading, setUploading] = useState(false);
  const [sourceNote, setSourceNote] = useState<string | null>(null);
  const [failures, setFailures] = useState<{ filename: string; reason: string }[]>([]);
  const [noteText, setNoteText] = useState('');
  const [savingNote, setSavingNote] = useState(false);
  const [topic, setTopic] = useState('');
  const [fact, setFact] = useState('');
  const [savingFact, setSavingFact] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [skipping, setSkipping] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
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
      const [next, document, agentState] = await Promise.all([
        fetchProfile(),
        fetchMasterCv(),
        // The page stands without it: the prompt to copy is offered instead.
        fetchAgentState().catch(() => null),
      ]);
      if (!isCurrent()) return;
      setAgent(agentState);
      setProfile(next);
      setMaster(document);
      setLoadError(false);
    } catch (err) {
      if (!isCurrent()) return;
      console.error('Failed to load the master CV:', err);
      setLoadError(true);
    } finally {
      if (isCurrent()) setLoaded(true);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);
  // The agent adds documents, asks questions and records answers from outside the app.
  useAgentRefresh(agentMode, load);
  const review = useMasterReview(() => void load());
  // A round of questions the user asks for: what does the master CV still lack for a resume?
  const round = useMasterReview(() => void load(), 'ask_questions');
  const roundStatus = agent?.asking?.status;
  const roundOpen = roundStatus === 'queued' || roundStatus === 'running';
  // A task that is waiting or being read: a second one cannot be handed over on top.
  const handedOver = agent?.run?.status === 'queued' || agent?.run?.status === 'running';

  const handleUploaded = (result: MasterCvUploadResult) => {
    setFormError(null);
    setUploadNotes([
      t(result.replaced ? 'career.document.replaced' : 'career.document.uploaded'),
      ...(result.questions_added > 0
        ? [t('career.document.questionsFound', { count: result.questions_added })]
        : []),
      // The copy resumes are cut from was read from the earlier text. When the agent
      // was handed the new one, the note below says so instead.
      ...(agentMode && result.replaced && result.master.has_base && !result.review_started
        ? [t('career.document.replacedAgent')]
        : []),
    ]);
    void load();
  };

  /** The document as a PDF, set plainly: a copy to keep or print. */
  const downloadPdf = async () => {
    if (!master || downloading) return;
    setDownloading(true);
    setFormError(null);
    try {
      downloadBlobAsFile(await downloadMasterCvPdf(), masterCvFilename(master.title, 'pdf'));
    } catch (err) {
      console.error('Failed to download the master CV:', err);
      setFormError(t('career.document.downloadFailed'));
    } finally {
      setDownloading(false);
    }
  };

  /** The document's own text, which can be edited and uploaded again. */
  const downloadText = () => {
    if (!master) return;
    downloadBlobAsFile(
      new Blob([master.content], { type: 'text/markdown;charset=utf-8' }),
      masterCvFilename(master.title, 'md')
    );
  };

  const upload = async (files: FileList | null) => {
    if (!files || files.length === 0 || uploading) return;
    setUploading(true);
    setSourceNote(null);
    setFailures([]);
    setFormError(null);
    try {
      const result = await uploadProfileDocuments(Array.from(files), kind);
      setFailures(result.failed);
      if (result.added.length > 0) {
        setSourceNote(t('career.sources.added', { count: result.added.length }));
      }
      await load();
    } catch (err) {
      setFormError(err instanceof Error && err.message ? err.message : t('career.saveFailed'));
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = '';
    }
  };

  const saveNote = async () => {
    if (!noteText.trim() || savingNote) return;
    setSavingNote(true);
    setFormError(null);
    try {
      await addProfileText(kind, noteText.trim());
      setNoteText('');
      await load();
    } catch (err) {
      setFormError(err instanceof Error && err.message ? err.message : t('career.saveFailed'));
    } finally {
      setSavingNote(false);
    }
  };

  const saveFact = async () => {
    if (!fact.trim() || savingFact) return;
    setSavingFact(true);
    setFormError(null);
    try {
      const subject = topic.trim();
      await addProfileQuestion({
        topic: subject,
        question: subject ? t('fit.gapQuestion', { keyword: subject }) : t('career.ownNote'),
        answer: fact.trim(),
        source: 'user',
      });
      setTopic('');
      setFact('');
      await load();
    } catch (err) {
      setFormError(err instanceof Error && err.message ? err.message : t('career.saveFailed'));
    } finally {
      setSavingFact(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter') e.stopPropagation();
  };

  // Questions the agent asked that still wait for an answer. The facts every recruiter
  // asks for and the gaps of a job are not among them: those have a reason to stay.
  const waitingAsks = (profile?.questions ?? []).filter(
    (item) => item.status === 'open' && item.source === 'agent' && !item.job_id
  );

  /** Enough questions: put every waiting one aside in one go. Each can still be answered. */
  const skipWaiting = async () => {
    if (skipping || waitingAsks.length === 0) return;
    setSkipping(true);
    setFormError(null);
    try {
      await Promise.all(
        waitingAsks.map((item) => updateProfileQuestion(item.question_id, { status: 'skipped' }))
      );
    } catch (err) {
      setFormError(err instanceof Error && err.message ? err.message : t('career.saveFailed'));
    } finally {
      setSkipping(false);
      await load();
    }
  };

  const documents = profile?.documents ?? [];
  const questions = profile?.questions ?? [];
  const counts = profile?.counts;
  // Open questions first: they are what the user came to answer.
  const order: QuestionStatus[] = ['open', 'answered', 'merged', 'skipped'];
  const sorted = [...questions].sort(
    (a, b) => order.indexOf(a.status) - order.indexOf(b.status) || a.position - b.position
  );
  const topics = Array.from(new Set(sorted.map((item) => item.topic || '')));

  return (
    <PageFrame>
      <PageHeader>
        <SectionNav current="career" />
        <PageHeader.Title>{t('career.title')}</PageHeader.Title>
        <PageHeader.Subtitle>{t('career.subtitle')}</PageHeader.Subtitle>
      </PageHeader>

      <div className="space-y-12 px-4 py-8 md:p-12">
        {loadError && (
          <Alert tone="error" title={t('career.loadFailed')}>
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
        {formError && <Alert tone="error">{formError}</Alert>}

        {!loaded ? (
          <p className="flex items-center gap-2 font-sans text-sm text-steel">
            <SpinnerGap aria-hidden="true" className="size-4 animate-spin" />
            {t('common.loading')}
          </p>
        ) : (
          <>
            <section aria-labelledby="career-document">
              <PanelHeader
                tone="input"
                title={t('career.document.heading')}
                titleId="career-document"
              />
              {master?.has_document ? (
                <div className={`${CARD} space-y-4`}>
                  <div className="flex flex-wrap items-start justify-between gap-4">
                    <div className="min-w-0 space-y-1">
                      <p className="font-serif text-xl font-semibold leading-tight break-words text-ink">
                        {master.title}
                      </p>
                      <p className="font-sans text-sm tabular-nums text-steel">
                        {t('career.document.meta', {
                          count: master.characters.toLocaleString(locale),
                          date: formatDate(master.updated_at, locale, {
                            month: 'short',
                            day: '2-digit',
                            year: 'numeric',
                          }),
                        })}
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-3">
                      <Button
                        type="button"
                        variant="outline"
                        disabled={downloading}
                        onClick={() => void downloadPdf()}
                      >
                        {downloading ? (
                          <SpinnerGap aria-hidden="true" className="animate-spin" />
                        ) : (
                          <DownloadSimple aria-hidden="true" />
                        )}
                        {t('career.document.downloadPdf')}
                      </Button>
                      <Button type="button" variant="ghost" onClick={downloadText}>
                        {t('career.document.downloadText')}
                      </Button>
                      <MasterCvUpload
                        label={t('career.document.replace')}
                        variant="outline"
                        onUploaded={handleUploaded}
                        onError={setFormError}
                      />
                    </div>
                  </div>
                  <p className="max-w-[65ch] text-sm text-ink-soft">{t('career.document.about')}</p>
                  {uploadNotes.map((note) => (
                    <p key={note} role="status" className="text-sm text-ink-soft">
                      {note}
                    </p>
                  ))}
                  {agentMode ? (
                    <AgentReviewStatus
                      agent={agent}
                      notRead={!master.has_base}
                      onChanged={() => void load()}
                    />
                  ) : (
                    !master.has_base && (
                      <Alert tone="warning" title={t('career.document.needsBaseTitle')}>
                        <p>{t('career.document.needsBaseModel')}</p>
                      </Alert>
                    )
                  )}
                  <div
                    tabIndex={0}
                    role="region"
                    aria-label={t('career.document.viewLabel')}
                    className={cn(
                      'overflow-y-auto rounded-md bg-paper p-6 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary',
                      !expanded && 'max-h-[32rem]'
                    )}
                  >
                    <MarkdownView source={master.content} />
                  </div>
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    aria-expanded={expanded}
                    onClick={() => setExpanded((open) => !open)}
                  >
                    {t(expanded ? 'career.document.showLess' : 'career.document.showAll')}
                  </Button>
                </div>
              ) : (
                <EmptyState
                  variant="framed"
                  title={t(
                    master ? 'career.document.noDocumentTitle' : 'career.document.emptyTitle'
                  )}
                  description={t(
                    master ? 'career.document.noDocument' : 'career.document.emptyDescription'
                  )}
                  action={
                    <div className="flex flex-wrap items-center gap-3">
                      <MasterCvUpload
                        label={t('career.document.upload')}
                        onUploaded={handleUploaded}
                        onError={setFormError}
                      />
                      <p className="basis-full text-sm text-ink-soft">
                        {t('career.document.hint')}
                      </p>
                    </div>
                  }
                />
              )}
            </section>

            <section aria-labelledby="career-questions">
              <PanelHeader
                tone="input"
                title={t('career.questions.heading')}
                titleId="career-questions"
              >
                {counts && counts.open > 0 && (
                  <StatusIndicator tone="active" live={false}>
                    {t('career.questions.open', { count: counts.open })}
                  </StatusIndicator>
                )}
              </PanelHeader>
              <div className="space-y-6">
                <div className={`${CARD} flex flex-wrap items-center justify-between gap-6`}>
                  <div className="space-y-2">
                    <p className="max-w-[60ch] text-sm font-medium text-ink">
                      {t('career.questions.addsHint')}
                    </p>
                    <p className="max-w-[60ch] text-sm text-ink-soft">
                      {t(agentMode ? 'career.questions.description' : 'career.questions.noAgent')}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-3">
                    {waitingAsks.length > 1 && (
                      <Button
                        type="button"
                        variant="outline"
                        disabled={skipping}
                        onClick={() => void skipWaiting()}
                      >
                        {skipping && <SpinnerGap aria-hidden="true" className="animate-spin" />}
                        {t('career.questions.skipAll', { count: waitingAsks.length })}
                      </Button>
                    )}
                    {agentMode && master && (
                      <Button
                        type="button"
                        variant="outline"
                        disabled={roundOpen || round.starting}
                        onClick={() => void round.start()}
                      >
                        {(roundStatus === 'running' || round.starting) && (
                          <SpinnerGap aria-hidden="true" className="animate-spin" />
                        )}
                        {t(
                          roundStatus === 'running'
                            ? 'agentRun.ask.short'
                            : roundStatus === 'queued'
                              ? 'agentRun.queued.short'
                              : 'career.questions.ask'
                        )}
                      </Button>
                    )}
                  </div>
                </div>
                {round.error && <Alert tone="warning">{round.error}</Alert>}
                {agentMode && (
                  <AgentReviewStatus
                    agent={agent}
                    task="ask_questions"
                    notRead={false}
                    onChanged={() => void load()}
                  />
                )}

                {sorted.length === 0 ? (
                  <EmptyState
                    variant="framed"
                    title={t('career.questions.emptyTitle')}
                    description={t('career.questions.emptyDescription')}
                  />
                ) : (
                  topics.map((name) => (
                    <div key={name || 'general'} className="space-y-3">
                      <h3 className="font-sans text-sm font-semibold text-ink">
                        {name === ABOUT_YOU_TOPIC
                          ? t('career.aboutTopic')
                          : name || t('career.questions.general')}
                      </h3>
                      <ul className="space-y-4">
                        {sorted
                          .filter((item) => (item.topic || '') === name)
                          .map((item) => (
                            <QuestionCard
                              key={`${item.question_id}:${item.updated_at}`}
                              question={item}
                              onChanged={() => void load()}
                            />
                          ))}
                      </ul>
                    </div>
                  ))
                )}

                <div className={`${CARD} space-y-3`}>
                  <h3 className="font-sans text-sm font-semibold text-ink">
                    {t('career.own.heading')}
                  </h3>
                  <p className="max-w-[65ch] text-sm text-ink-soft">
                    {t('career.own.description')}
                  </p>
                  <div className="space-y-1">
                    <Label htmlFor="career-topic">{t('career.own.topicLabel')}</Label>
                    <Input
                      id="career-topic"
                      value={topic}
                      onChange={(e) => setTopic(e.target.value)}
                      placeholder={t('career.own.topicPlaceholder')}
                      className="max-w-sm"
                    />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="career-fact">{t('career.own.factLabel')}</Label>
                    <Textarea
                      id="career-fact"
                      value={fact}
                      onChange={(e) => setFact(e.target.value)}
                      onKeyDown={handleKeyDown}
                      placeholder={t('career.own.factPlaceholder')}
                      rows={3}
                      className="max-h-80 [field-sizing:content]"
                    />
                  </div>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={!fact.trim() || savingFact}
                    onClick={() => void saveFact()}
                  >
                    <Plus aria-hidden="true" />
                    {t('career.own.add')}
                  </Button>
                </div>
              </div>
            </section>

            <section aria-labelledby="career-sources">
              <PanelHeader title={t('career.sources.heading')} titleId="career-sources">
                <span className="font-sans text-sm tabular-nums text-steel">
                  {documents.length}
                </span>
              </PanelHeader>
              <div className={`${CARD} space-y-6`}>
                <p className="max-w-[65ch] text-sm text-ink-soft">
                  {t('career.sources.description')}
                </p>
                <div className="space-y-2">
                  <p id="career-kind-label" className="font-sans text-sm font-medium text-ink">
                    {t('career.sources.kindLabel')}
                  </p>
                  <SegmentedControl
                    aria-labelledby="career-kind-label"
                    size="sm"
                    value={kind}
                    onChange={setKind}
                    items={DOCUMENT_KINDS.map((value) => ({
                      value,
                      label: t(`career.kinds.${value}`),
                    }))}
                  />
                </div>
                <div className="flex flex-wrap items-center gap-3">
                  <input
                    ref={fileRef}
                    type="file"
                    multiple
                    accept={ACCEPTED_FILES}
                    className="sr-only"
                    tabIndex={-1}
                    aria-label={t('career.sources.upload')}
                    onChange={(e) => void upload(e.target.files)}
                  />
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => fileRef.current?.click()}
                    disabled={uploading}
                  >
                    {uploading ? (
                      <SpinnerGap aria-hidden="true" className="animate-spin" />
                    ) : (
                      <UploadSimple aria-hidden="true" />
                    )}
                    {uploading ? t('career.sources.uploading') : t('career.sources.upload')}
                  </Button>
                  <p className="text-sm text-ink-soft">{t('career.sources.uploadHint')}</p>
                </div>
                {sourceNote && (
                  <p role="status" className="text-sm text-ink-soft">
                    {sourceNote}
                  </p>
                )}
                {failures.length > 0 && (
                  <Alert tone="warning" title={t('career.sources.failedTitle')}>
                    <ul className="list-disc space-y-1 pl-4">
                      {failures.map((item) => (
                        <li key={item.filename}>
                          {item.filename}: {item.reason}
                        </li>
                      ))}
                    </ul>
                  </Alert>
                )}
                <div className="space-y-1">
                  <Label htmlFor="career-note">{t('career.sources.pasteLabel')}</Label>
                  <Textarea
                    id="career-note"
                    value={noteText}
                    onChange={(e) => setNoteText(e.target.value)}
                    onKeyDown={handleKeyDown}
                    placeholder={t('career.sources.pastePlaceholder')}
                    rows={3}
                    className="max-h-80 [field-sizing:content]"
                  />
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    className="mt-2"
                    disabled={!noteText.trim() || savingNote}
                    onClick={() => void saveNote()}
                  >
                    <Plus aria-hidden="true" />
                    {t('career.sources.pasteAdd')}
                  </Button>
                </div>

                {documents.length > 0 && (
                  <ul className="divide-y divide-ink border-t border-ink">
                    {documents.map((doc) => (
                      <li
                        key={doc.document_id}
                        className="flex flex-wrap items-start justify-between gap-3 py-4"
                      >
                        <div className="min-w-0 space-y-1">
                          <p className="break-words text-sm font-medium text-ink">
                            {doc.title || doc.filename || t(`career.kinds.${doc.kind}`)}
                            <span className="ml-2 font-normal text-steel">
                              {t(`career.kinds.${doc.kind}`)}
                            </span>
                          </p>
                          <p className="line-clamp-2 max-w-[75ch] text-sm text-ink-soft">
                            {doc.excerpt}
                          </p>
                        </div>
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          aria-label={t('career.sources.remove', {
                            title: doc.title || doc.filename || '',
                          })}
                          onClick={() => void deleteProfileDocument(doc.document_id).then(load)}
                        >
                          <Trash aria-hidden="true" />
                        </Button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </section>

            {agentMode && master && (
              <section aria-labelledby="career-step">
                <PanelHeader
                  tone="output"
                  title={t('career.master.heading')}
                  titleId="career-step"
                />
                <div className={`${CARD} space-y-4`}>
                  <div className="flex flex-wrap items-center justify-between gap-6">
                    <div className="space-y-2">
                      <p className="max-w-[60ch] text-sm text-ink-soft">
                        {t('career.master.description')}
                      </p>
                      {counts && counts.answered > 0 && (
                        <StatusIndicator tone="warning" live={false}>
                          {t('career.master.waiting', { count: counts.answered })}
                        </StatusIndicator>
                      )}
                    </div>
                    <div className="flex flex-wrap items-center gap-3">
                      <Button
                        type="button"
                        disabled={handedOver || review.starting}
                        onClick={() => void review.start()}
                      >
                        {(agent?.run?.status === 'running' || review.starting) && (
                          <SpinnerGap aria-hidden="true" className="animate-spin" />
                        )}
                        {t(
                          agent?.run?.status === 'running'
                            ? 'agentRun.running.short'
                            : agent?.run?.status === 'queued'
                              ? 'agentRun.queued.short'
                              : 'agentRun.start'
                        )}
                      </Button>
                    </div>
                  </div>
                  {review.error && (
                    <p role="alert" className="text-sm text-destructive">
                      {review.error}
                    </p>
                  )}
                  {agent?.available && (
                    <div className="border-t border-ink pt-4">
                      <AutoStartSwitch agent={agent} onChanged={() => void load()} />
                    </div>
                  )}
                </div>
              </section>
            )}
          </>
        )}
      </div>
    </PageFrame>
  );
}
