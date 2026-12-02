'use client';

import { CaretDown } from '@phosphor-icons/react';
import type { InterviewPrep, InterviewPrepQuestion } from '@/lib/api/tracker';
import { useTranslations } from '@/lib/i18n';

const HEADING = 'font-sans text-sm font-semibold text-ink';

/**
 * The site a note was read on, when its address is a web address. The address was
 * written by an agent, so anything that is not http(s) is shown as text, never linked.
 */
export function sourceHost(source: string | null | undefined): string | null {
  if (!source) return null;
  try {
    const url = new URL(source);
    if (url.protocol !== 'http:' && url.protocol !== 'https:') return null;
    return url.hostname.replace(/^www\./, '');
  } catch {
    return null;
  }
}

function PrepList({ title, items }: { title: string; items: string[] }) {
  if (items.length === 0) return null;
  return (
    <div>
      <h3 className={HEADING}>{title}</h3>
      <ul className="mt-2 list-disc space-y-1 pl-4 text-sm text-ink-soft">
        {items.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </div>
  );
}

/**
 * One likely question. The answer stays folded away so the user can say theirs first,
 * then open it and compare: an answer written from their master CV, and the few facts
 * to remember from it.
 */
function PracticeQuestion({ item }: { item: InterviewPrepQuestion }) {
  const { t } = useTranslations();
  const answer = item.answer?.trim();
  const points = item.suggested_answer_points;
  if (!answer && points.length === 0) {
    return <p className="p-4 text-sm font-medium text-ink">{item.question}</p>;
  }
  return (
    <details className="group">
      <summary className="flex cursor-pointer list-none items-start justify-between gap-4 rounded-lg p-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary [&::-webkit-details-marker]:hidden">
        <span className="min-w-0 text-sm font-medium text-ink">{item.question}</span>
        <span className="flex shrink-0 items-center gap-1 text-sm text-primary">
          {t(answer ? 'applicationPage.prep.showAnswer' : 'applicationPage.prep.showPoints')}
          <CaretDown aria-hidden="true" className="size-4 group-open:rotate-180" />
        </span>
      </summary>
      <div className="space-y-3 border-t border-ink p-4">
        {answer ? (
          <p className="max-w-[65ch] whitespace-pre-line text-sm text-ink-soft">{answer}</p>
        ) : (
          <p className="text-sm text-steel">{t('applicationPage.prep.noAnswer')}</p>
        )}
        {points.length > 0 && (
          <div>
            <p className={HEADING}>{t('applicationPage.prep.remember')}</p>
            <ul className="mt-1 list-disc space-y-1 pl-4 text-sm text-ink-soft">
              {points.map((point) => (
                <li key={point}>{point}</li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </details>
  );
}

/**
 * Interview preparation for one application: what was read about the employer (each
 * note with the page it came from), why the user fits, the likely questions to
 * practise against, the gaps the interviewer will find, the stories to tell and what
 * to ask them.
 */
export function PrepView({ prep }: { prep: InterviewPrep }) {
  const { t } = useTranslations();
  const questions = [...prep.resume_questions, ...prep.project_follow_ups];
  const research = prep.company_research ?? [];
  const practise = questions.some(
    (item) => item.answer?.trim() || item.suggested_answer_points.length > 0
  );
  return (
    <div className="space-y-8">
      <div>
        <h3 className={HEADING}>{t('applicationPage.prep.research')}</h3>
        {research.length === 0 ? (
          <p className="mt-2 text-sm text-steel">{t('applicationPage.prep.researchNone')}</p>
        ) : (
          <ul className="mt-2 space-y-3">
            {research.map((item) => {
              const host = sourceHost(item.source);
              return (
                <li key={`${item.note}:${item.source ?? ''}`} className="text-sm text-ink-soft">
                  <p className="max-w-[65ch]">{item.note}</p>
                  {host ? (
                    <a
                      href={item.source ?? undefined}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-primary underline underline-offset-2"
                    >
                      {host}
                    </a>
                  ) : (
                    item.source && <p className="break-words text-steel">{item.source}</p>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </div>

      <PrepList title={t('applicationPage.prep.fit')} items={prep.role_fit_analysis} />

      {questions.length > 0 && (
        <div>
          <h3 className={HEADING}>{t('applicationPage.prep.questions')}</h3>
          {practise && (
            <p className="mt-1 text-sm text-ink-soft">{t('applicationPage.prep.practiseHint')}</p>
          )}
          <ol className="mt-3 space-y-3">
            {questions.map((item) => (
              <li key={item.question} className="rounded-lg border border-ink bg-white">
                <PracticeQuestion item={item} />
              </li>
            ))}
          </ol>
        </div>
      )}

      {prep.skill_gaps.length > 0 && (
        <div>
          <h3 className={HEADING}>{t('applicationPage.prep.gaps')}</h3>
          <ul className="mt-2 space-y-3">
            {prep.skill_gaps.map((gap) => (
              <li key={gap.skill} className="max-w-[65ch] text-sm text-ink-soft">
                <span className="font-medium text-ink">{gap.skill}.</span> {gap.why_it_matters}{' '}
                {gap.preparation_suggestion}
              </li>
            ))}
          </ul>
        </div>
      )}

      <PrepList title={t('applicationPage.prep.stories')} items={prep.talking_points} />
      <PrepList title={t('applicationPage.prep.toAsk')} items={prep.questions_to_ask ?? []} />
    </div>
  );
}
