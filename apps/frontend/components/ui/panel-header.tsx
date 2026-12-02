import * as React from 'react';
import { cn } from '@/lib/utils';

/** Kept so callers need not change. A header no longer draws a mark for it. */
export type PanelTone = 'input' | 'output' | 'neutral';

/**
 * Section header: a heading on a hairline, with optional right-hand actions. Server-safe.
 *
 * It used to open with a dot coloured by ``tone`` (blue, green or ink). The dot meant
 * nothing to a user and read as a status mark beside the real ones, so it is gone:
 * colour in this app is for meaning.
 */
export function PanelHeader({
  title,
  level: Heading = 'h2',
  titleId,
  children,
  className,
}: {
  tone?: PanelTone;
  title: React.ReactNode;
  level?: 'h2' | 'h3';
  /** Id for the heading, so a region it names can point at it with aria-labelledby. */
  titleId?: string;
  children?: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        'mb-4 flex items-center justify-between gap-4 border-b border-ink pb-3',
        className
      )}
    >
      <Heading id={titleId} className="min-w-0 truncate font-sans text-base font-semibold text-ink">
        {title}
      </Heading>
      {children != null && children !== false && (
        <div className="flex shrink-0 items-center gap-2">{children}</div>
      )}
    </div>
  );
}
