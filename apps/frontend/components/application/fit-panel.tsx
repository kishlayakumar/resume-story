'use client';

import React, { useState } from 'react';
import { Check, Plus, SpinnerGap } from '@phosphor-icons/react';
import { Alert } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { StatusIndicator, type StatusTone } from '@/components/ui/status-indicator';
import { Textarea } from '@/components/ui/textarea';
import { addProfileQuestion, type ProfileQuestion } from '@/lib/api/profile';
import type { FitReport, FitTerm } from '@/lib/api/tracker';
import { useTranslations } from '@/lib/i18n';

/** Gaps shown before the list folds. */
const FOLD_AFTER = 8;

const BAND_TONE: Record<NonNullable<FitReport['band']>, StatusTone> = {
  strong: 'ready',
  good: 'active',
  stretch: 'warning',
};

/** What the agent gave for its verdict: the line of the master CV, and its note. */
function Proof({ term }: { term: FitTerm }) {
  if (!term.evidence && !term.note) return null;
  return (
    <div className="mt-1 space-y-1 text-sm">
      {term.evidence && (
        <p className="break-words text-ink-soft">
          <q>{term.evidence}</q>
        </p>
      )}
      {term.note && <p className="break-words text-steel">{term.note}</p>}
    </div>
  );
}

function KindLabel({ term }: { term: FitTerm }) {
  const { t } = useTranslations();
  if (term.kind === 'other') return null;
  return <span className="ml-2 text-steel">{t(`fit.kinds.${term.kind}`)}</span>;
}

/** One requirement the CV does not show, with a place to say "I have this" and how. */
function GapRow({
  term,
  jobId,
  onFile,
  onSaved,
}: {
  term: FitTerm;
  jobId: string;
  /** What the user already wrote about this requirement for this job. */
  onFile: ProfileQuestion | undefined;
  onSaved: () => void;
}) {
  const { t } = useTranslations();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(false);
  const fieldId = `gap-${term.keyword.replace(/[^a-z0-9]+/gi, '-').toLowerCase()}`;

  const save = async () => {
    if (!text.trim() || saving) return;
    setSaving(true);
    setError(false);
    try {
      await addProfileQuestion({
        topic: term.keyword,
        question: t('fit.gapQuestion', { keyword: term.keyword }),
        answer: text.trim(),
        source: 'gap',
        job_id: jobId,
      });
      setOpen(false);
      setText('');
      onSaved();
    } catch (err) {
      console.error('Failed to save the experience:', err);
      setError(true);
    } finally {
      setSaving(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter') e.stopPropagation();
  };

  const action = onFile ? (
    <StatusIndicator tone="ready" live={false}>
      {t('fit.onFile')}
    </StatusIndicator>
  ) : (
    !open && (
      <Button type="button" variant="outline" size="sm" onClick={() => setOpen(true)}>
        <Plus aria-hidden="true" />
        {t('fit.haveThis')}
      </Button>
    )
  );
  // A judged requirement reads top to bottom: what is asked, what the CV says, then
  // the way to add to it. A bare term keeps its button beside it.
  const hasProof = Boolean(term.evidence || term.note);

  return (
    <li className="border-b border-ink py-3 last:border-b-0">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="min-w-0 break-words text-sm text-ink">
          <span className="font-medium">{term.keyword}</span>
          <KindLabel term={term} />
        </p>
        {!hasProof && action}
      </div>
      <Proof term={term} />
      {hasProof && action && <div className="mt-2">{action}</div>}
      {onFile && <p className="mt-2 whitespace-pre-wrap text-sm text-ink-soft">{onFile.answer}</p>}
      {open && (
        <div className="mt-3 space-y-2">
          <Label htmlFor={fieldId}>{t('fit.describeLabel', { keyword: term.keyword })}</Label>
          <Textarea
            id={fieldId}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={t('fit.describePlaceholder')}
            rows={3}
            className="[field-sizing:content] max-h-60"
          />
          {error && <Alert tone="error">{t('fit.saveFailed')}</Alert>}
          <div className="flex flex-wrap gap-3">
            <Button
              type="button"
              size="sm"
              onClick={() => void save()}
              disabled={!text.trim() || saving}
            >
              {saving ? (
                <SpinnerGap aria-hidden="true" className="animate-spin" />
              ) : (
                <Check aria-hidden="true" />
              )}
              {t('fit.save')}
            </Button>
            <Button type="button" variant="ghost" size="sm" onClick={() => setOpen(false)}>
              {t('common.cancel')}
            </Button>
          </div>
        </div>
      )}
    </li>
  );
}

/**
 * The master CV against this job, before anything is written: the share of the posting's
 * requirements the CV covers, what is strong, and where the gaps are. Each gap can take
 * the user's own account of that experience, which goes on file for the master CV; a gap
 * left alone stays a gap and is never claimed.
 *
 * A judged fit is the user's agent's verdict on each requirement, with the line of the
 * master CV behind it. Without one this is a word match, and says so: it only finds the
 * posting's exact words, so it reads low for a CV that says the same thing differently.
 */
export function FitPanel({
  fit,
  jobId,
  onFile,
  onSaved,
}: {
  fit: FitReport;
  jobId: string;
  /** Experience the user already put on file for this job's gaps. */
  onFile: ProfileQuestion[];
  onSaved: () => void;
}) {
  const { t } = useTranslations();
  // A long posting lists dozens of terms; the required ones lead, the rest fold away.
  const [showAll, setShowAll] = useState(false);
  const [showAllStrong, setShowAllStrong] = useState(false);
  if (!fit.available || fit.match_percentage === null || !fit.band) return null;
  const judged = Boolean(fit.judged);
  const partly = fit.partly ?? [];
  const gaps = showAll ? fit.gaps : fit.gaps.slice(0, FOLD_AFTER);
  const strong = showAllStrong ? fit.strong : fit.strong.slice(0, FOLD_AFTER);
  const noted = (term: FitTerm) =>
    onFile.find((item) => item.topic.toLowerCase() === term.keyword.toLowerCase());
  const added = [...partly, ...fit.gaps].filter((term) => noted(term)).length;
  const gapRow = (term: FitTerm) => (
    <GapRow key={term.keyword} term={term} jobId={jobId} onFile={noted(term)} onSaved={onSaved} />
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end gap-x-8 gap-y-3">
        <p className="font-serif text-5xl font-semibold leading-none tabular-nums text-ink">
          {Math.round(fit.match_percentage)}%
        </p>
        <div className="space-y-1">
          <StatusIndicator tone={BAND_TONE[fit.band]} live={false}>
            {t(`fit.bands.${fit.band}`)}
          </StatusIndicator>
          <p className="text-sm text-ink-soft">
            {t('fit.covered', { covered: fit.strong.length, total: fit.total })}
            {partly.length > 0 && ` ${t('fit.partlyCovered', { count: partly.length })}`}
            {fit.required_percentage !== null &&
              ` ${t('fit.requiredCovered', { percent: Math.round(fit.required_percentage) })}`}
          </p>
        </div>
      </div>
      <p className="max-w-[65ch] text-sm text-ink-soft">{t(`fit.advice.${fit.band}`)}</p>
      <p className="max-w-[65ch] text-sm text-ink-soft">
        {t(judged ? 'fit.judgedNote' : 'fit.wordMatchNote')}
      </p>

      <div className="grid gap-8 lg:grid-cols-2">
        <div>
          <h3 className="font-sans text-sm font-semibold text-ink">
            {t('fit.strongTitle', { count: fit.strong.length })}
          </h3>
          {fit.strong.length === 0 ? (
            <p className="mt-3 text-sm text-steel">{t('fit.strongEmpty')}</p>
          ) : judged ? (
            <>
              <ul className="mt-2">
                {strong.map((term) => (
                  <li key={term.keyword} className="border-b border-ink py-3 last:border-b-0">
                    <p className="break-words text-sm text-ink">
                      <span className="font-medium">{term.keyword}</span>
                      <KindLabel term={term} />
                    </p>
                    <Proof term={term} />
                  </li>
                ))}
              </ul>
              {fit.strong.length > FOLD_AFTER && !showAllStrong && (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className="mt-2"
                  onClick={() => setShowAllStrong(true)}
                >
                  {t('fit.showAll', { count: fit.strong.length })}
                </Button>
              )}
            </>
          ) : (
            <ul className="mt-3 flex flex-wrap gap-2">
              {fit.strong.map((term) => (
                <li
                  key={term.keyword}
                  className="rounded-md border border-ink bg-paper px-2 py-1 text-sm text-ink-soft"
                >
                  {term.keyword}
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="space-y-8">
          {partly.length > 0 && (
            <div>
              <h3 className="font-sans text-sm font-semibold text-ink">
                {t('fit.partlyTitle', { count: partly.length })}
              </h3>
              <ul className="mt-2">{partly.map(gapRow)}</ul>
            </div>
          )}
          <div>
            <h3 className="font-sans text-sm font-semibold text-ink">
              {t('fit.gapsTitle', { count: fit.gaps.length })}
            </h3>
            {fit.gaps.length === 0 ? (
              <p className="mt-3 text-sm text-steel">
                {t(partly.length > 0 ? 'fit.gapsOnlyPartly' : 'fit.gapsEmpty')}
              </p>
            ) : (
              <>
                <p className="mt-1 text-sm text-ink-soft">{t('fit.gapsHint')}</p>
                <ul className="mt-2">{gaps.map(gapRow)}</ul>
                {fit.gaps.length > FOLD_AFTER && !showAll && (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    className="mt-2"
                    onClick={() => setShowAll(true)}
                  >
                    {t('fit.showAll', { count: fit.gaps.length })}
                  </Button>
                )}
              </>
            )}
            {added > 0 && (
              <p role="status" className="mt-3 text-sm text-ink-soft">
                {t('fit.addedNote', { count: added })}
              </p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
