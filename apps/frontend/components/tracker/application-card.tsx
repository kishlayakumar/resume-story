'use client';

import React, { useState } from 'react';
import { useSortable } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { useReducedMotion } from 'motion/react';
import { DotsSixVertical, Stack } from '@phosphor-icons/react';
import { Card } from '@/components/ui/card';
import { StatusIndicator } from '@/components/ui/status-indicator';
import { useTranslations } from '@/lib/i18n';
import { formatDate } from '@/lib/format-date';
import type { Application } from '@/lib/api/tracker';
import { isFollowUpDue } from '@/lib/tracker-follow-up';

/** The house control focus ring, offset against the white card. */
const FOCUS_RING =
  'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 focus-visible:ring-offset-white';

interface ApplicationCardProps {
  application: Application;
  selected: boolean;
  sharedResume: boolean;
  onToggleSelect: (id: string) => void;
  onOpen: (id: string) => void;
}

export function ApplicationCard({
  application,
  selected,
  sharedResume,
  onToggleSelect,
  onOpen,
}: ApplicationCardProps) {
  const { t, locale } = useTranslations();
  const reducedMotion = useReducedMotion();
  // Read once: re-rendering must not change the output, and days are coarse.
  const [now] = useState(() => new Date());
  const {
    attributes,
    listeners,
    setNodeRef,
    setActivatorNodeRef,
    transform,
    transition,
    isDragging,
  } = useSortable({
    id: application.application_id,
    transition: reducedMotion ? null : { duration: 200, easing: 'cubic-bezier(0.16, 1, 0.3, 1)' },
  });

  const style: React.CSSProperties = {
    transform: CSS.Transform.toString(transform),
    transition,
    opacity: isDragging ? 0.4 : 1,
  };

  const company = application.company?.trim();
  const role = application.role?.trim();

  return (
    // The whole card is the grip: a press anywhere on it starts a drag once the pointer
    // has moved a little, and a press without movement still clicks what is under it.
    // The six-dot handle stays as the keyboard grip (it is the activator node) and as
    // the touch grip, so a finger on the card still scrolls the column.
    <div
      ref={setNodeRef}
      style={style}
      className="cursor-grab transition-opacity active:cursor-grabbing"
      {...listeners}
    >
      <Card variant="raised" noPadding className={`p-3 ${selected ? 'ring-2 ring-ink' : ''}`}>
        <div className="flex items-start gap-2">
          <input
            type="checkbox"
            checked={selected}
            onChange={() => onToggleSelect(application.application_id)}
            onClick={(e) => e.stopPropagation()}
            aria-label={t('tracker.card.selectAria')}
            className={`mt-1 size-4 shrink-0 accent-ink ${FOCUS_RING}`}
          />

          <button
            type="button"
            onClick={() => onOpen(application.application_id)}
            className={`min-w-0 flex-1 cursor-pointer text-left ${FOCUS_RING}`}
          >
            <p className="truncate text-sm font-semibold text-ink">
              {company || t('tracker.card.companyUnknown')}
            </p>
            <p className="truncate font-mono text-xs text-ink-soft">
              {role || t('tracker.card.roleUnknown')}
            </p>
            {application.applied_at && (
              <p className="mt-1 font-mono text-xs text-steel tabular-nums">
                {formatDate(application.applied_at, locale)}
              </p>
            )}
            {isFollowUpDue(application, now) && (
              <StatusIndicator tone="warning" live={false} className="mt-1 flex">
                {t('tracker.followUp.due')}
              </StatusIndicator>
            )}
            {sharedResume && (
              <span className="mt-1 inline-flex items-center gap-1 border border-ink bg-paper px-1 font-mono text-xs text-ink-soft">
                <Stack aria-hidden="true" className="size-4" />
                {t('tracker.card.sharedResume')}
              </span>
            )}
          </button>

          <button
            ref={setActivatorNodeRef}
            type="button"
            className={`mt-1 shrink-0 cursor-grab touch-none text-steel transition-colors hover:text-ink active:cursor-grabbing ${FOCUS_RING}`}
            aria-label={t('tracker.card.dragAria')}
            {...attributes}
          >
            <DotsSixVertical aria-hidden="true" className="size-4" />
          </button>
        </div>
      </Card>
    </div>
  );
}

/**
 * What follows the pointer while a card is dragged: the card's face, lifted, with nothing
 * to click. It is drawn outside the columns, so it is never cut off at a column's edge
 * and never makes a column scroll.
 */
export function ApplicationCardPreview({ application }: { application: Application }) {
  const { t, locale } = useTranslations();
  return (
    <Card variant="raised" noPadding className="cursor-grabbing p-3 shadow-sw-default">
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-semibold text-ink">
            {application.company?.trim() || t('tracker.card.companyUnknown')}
          </p>
          <p className="truncate font-mono text-xs text-ink-soft">
            {application.role?.trim() || t('tracker.card.roleUnknown')}
          </p>
          {application.applied_at && (
            <p className="mt-1 font-mono text-xs text-steel tabular-nums">
              {formatDate(application.applied_at, locale)}
            </p>
          )}
        </div>
        <DotsSixVertical aria-hidden="true" className="mt-1 size-4 shrink-0 text-ink" />
      </div>
    </Card>
  );
}
