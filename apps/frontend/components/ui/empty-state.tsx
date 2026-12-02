import * as React from 'react';
import { cn } from '@/lib/utils';

/**
 * Empty state: a left-aligned title, one line of copy, at most one action.
 * `framed` marks an empty list slot, a draft-like state where the pack allows dashed borders. Server-safe.
 */
export function EmptyState({
  title,
  description,
  action,
  variant = 'plain',
  className,
}: {
  title: React.ReactNode;
  description?: React.ReactNode;
  action?: React.ReactNode;
  variant?: 'plain' | 'framed';
  className?: string;
}) {
  return (
    <div
      className={cn(
        'flex flex-col items-start gap-2 text-left',
        variant === 'framed' ? 'rounded-lg border border-dashed border-field bg-paper p-6' : 'py-6',
        className
      )}
    >
      <p className="font-sans text-base font-semibold text-ink">{title}</p>
      {description && (
        <p className="max-w-[60ch] text-sm text-ink-soft text-pretty">{description}</p>
      )}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}
