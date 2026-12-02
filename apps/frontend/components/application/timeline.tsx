'use client';

import { useState } from 'react';
import { Trash } from '@phosphor-icons/react';
import { Button } from '@/components/ui/button';
import { deleteApplicationEvent, type ApplicationEvent } from '@/lib/api/tracker';
import { formatDate } from '@/lib/format-date';
import { useTranslations } from '@/lib/i18n';
import { cn } from '@/lib/utils';

// What each entry is, by the colour of its dot: a move is ink, a reply ink blue, a note grey.
const DOT: Record<ApplicationEvent['kind'], string> = {
  status: 'bg-ink',
  reply: 'bg-primary',
  note: 'bg-field',
};

/** A card's history, newest first: every move, every pasted reply, every note. */
export function Timeline({
  events,
  onChanged,
}: {
  events: ApplicationEvent[];
  onChanged: () => void;
}) {
  const { t, locale } = useTranslations();
  const [removing, setRemoving] = useState<string | null>(null);

  if (events.length === 0) {
    return <p className="text-sm text-steel">{t('activity.empty')}</p>;
  }

  const remove = async (event: ApplicationEvent) => {
    setRemoving(event.event_id);
    try {
      await deleteApplicationEvent(event.application_id, event.event_id);
      onChanged();
    } catch (err) {
      console.error('Failed to delete the entry:', err);
    } finally {
      setRemoving(null);
    }
  };

  const heading = (event: ApplicationEvent): string => {
    if (event.kind === 'status' && event.to_status) {
      return event.from_status
        ? t('activity.movedFromTo', {
            from: t(`tracker.columns.${event.from_status}`),
            to: t(`tracker.columns.${event.to_status}`),
          })
        : t('activity.moved', { status: t(`tracker.columns.${event.to_status}`) });
    }
    if (event.kind === 'reply') {
      return event.signal ? t(`activity.signals.${event.signal}`) : t('activity.reply');
    }
    return t('activity.note');
  };

  return (
    <ol className="space-y-4">
      {[...events].reverse().map((event) => (
        <li key={event.event_id} className="flex gap-3">
          <span
            aria-hidden="true"
            className={cn('mt-2 size-2 shrink-0 rounded-full', DOT[event.kind])}
          />
          <div className="min-w-0 flex-1 space-y-1">
            <div className="flex items-start justify-between gap-3">
              <p className="font-sans text-sm font-medium text-ink">{heading(event)}</p>
              {event.kind !== 'status' && (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  aria-label={t('activity.delete')}
                  disabled={removing === event.event_id}
                  onClick={() => void remove(event)}
                >
                  <Trash aria-hidden="true" />
                </Button>
              )}
            </div>
            {event.body && (
              <p className="max-h-40 overflow-y-auto whitespace-pre-wrap break-words text-sm text-ink-soft">
                {event.body}
              </p>
            )}
            <p className="font-sans text-xs tabular-nums text-steel">
              {formatDate(event.created_at, locale, {
                month: 'short',
                day: '2-digit',
                year: 'numeric',
                hour: '2-digit',
                minute: '2-digit',
              })}
            </p>
          </div>
        </li>
      ))}
    </ol>
  );
}
