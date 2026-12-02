'use client';

import React, { useState } from 'react';
import { ArrowCounterClockwise, SpinnerGap } from '@phosphor-icons/react';
import { Alert } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import {
  addApplicationEvent,
  updateApplication,
  type ApplicationEventResult,
  type ApplicationStatus,
} from '@/lib/api/tracker';
import { useTranslations } from '@/lib/i18n';

/**
 * Where the user pastes what the employer wrote back, or writes a note. A reply that
 * clearly rejects, invites, offers or asks moves the card on its own; the box then says
 * where it went and which sentence decided it, with a way to undo. A reply that only
 * hints offers the move instead of making it.
 */
export function ReplyBox({
  applicationId,
  onChanged,
  idPrefix = 'reply',
}: {
  applicationId: string;
  /** Called after anything is saved or the card moves, so the parent reloads. */
  onChanged: () => void;
  idPrefix?: string;
}) {
  const { t } = useTranslations();
  const [text, setText] = useState('');
  const [busy, setBusy] = useState<'auto' | 'note' | 'move' | null>(null);
  const [error, setError] = useState(false);
  const [result, setResult] = useState<ApplicationEventResult | null>(null);
  // After an undo or an accepted suggestion the outcome line is replaced by a plain one.
  const [settled, setSettled] = useState<string | null>(null);

  const submit = async (kind: 'auto' | 'note') => {
    const body = text.trim();
    if (!body || busy) return;
    setBusy(kind);
    setError(false);
    setSettled(null);
    try {
      const next = await addApplicationEvent(applicationId, body, kind);
      setResult(next);
      setText('');
      onChanged();
    } catch (err) {
      console.error('Failed to add to the timeline:', err);
      setError(true);
    } finally {
      setBusy(null);
    }
  };

  const move = async (status: ApplicationStatus, message: string) => {
    if (busy) return;
    setBusy('move');
    setError(false);
    try {
      await updateApplication(applicationId, { status });
      setResult(null);
      setSettled(message);
      onChanged();
    } catch (err) {
      console.error('Failed to move the application:', err);
      setError(true);
    } finally {
      setBusy(null);
    }
  };

  // Keep Enter inside the box: dialogs and pages listen for it.
  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter') e.stopPropagation();
  };

  const column = (status: ApplicationStatus) => t(`tracker.columns.${status}`);

  return (
    <div className="space-y-3">
      <div className="space-y-1">
        <Label htmlFor={`${idPrefix}-text`}>{t('activity.label')}</Label>
        <p id={`${idPrefix}-hint`} className="text-sm text-ink-soft">
          {t('activity.hint')}
        </p>
        <Textarea
          id={`${idPrefix}-text`}
          aria-describedby={`${idPrefix}-hint`}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={t('activity.placeholder')}
          rows={4}
          className="[field-sizing:content] max-h-72"
        />
      </div>
      <div className="flex flex-wrap gap-3">
        <Button type="button" onClick={() => void submit('auto')} disabled={!text.trim() || !!busy}>
          {busy === 'auto' && <SpinnerGap aria-hidden="true" className="animate-spin" />}
          {t('activity.add')}
        </Button>
        <Button
          type="button"
          variant="outline"
          onClick={() => void submit('note')}
          disabled={!text.trim() || !!busy}
        >
          {t('activity.addNote')}
        </Button>
      </div>

      {error && <Alert tone="error">{t('activity.failed')}</Alert>}

      {result?.moved && result.previous_status && (
        <Alert
          tone="success"
          title={t('activity.moved', { status: column(result.application.status) })}
        >
          {result.evidence && <p className="italic">“{result.evidence}”</p>}
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="mt-3"
            disabled={!!busy}
            onClick={() =>
              void move(
                result.previous_status as ApplicationStatus,
                t('activity.undone', { status: column(result.previous_status!) })
              )
            }
          >
            <ArrowCounterClockwise aria-hidden="true" />
            {t('activity.undo')}
          </Button>
        </Alert>
      )}

      {result && !result.moved && result.suggested_status && (
        <Alert
          tone="info"
          title={t('activity.suggested', { status: column(result.suggested_status) })}
        >
          {result.evidence && <p className="italic">“{result.evidence}”</p>}
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="mt-3"
            disabled={!!busy}
            onClick={() =>
              void move(
                result.suggested_status as ApplicationStatus,
                t('activity.moved', { status: column(result.suggested_status!) })
              )
            }
          >
            {t('activity.moveThere', { status: column(result.suggested_status) })}
          </Button>
        </Alert>
      )}

      {result && !result.moved && !result.suggested_status && (
        <p role="status" className="text-sm text-ink-soft">
          {t('activity.saved')}
        </p>
      )}
      {settled && (
        <p role="status" className="text-sm text-ink-soft">
          {settled}
        </p>
      )}
    </div>
  );
}
