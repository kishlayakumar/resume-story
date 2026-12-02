'use client';

import Link from 'next/link';
import { useTranslations } from '@/lib/i18n';
import { cn } from '@/lib/utils';

export type Section = 'applications' | 'board' | 'career' | 'answers' | 'settings';

const LINKS: { key: Section; href: string }[] = [
  { key: 'applications', href: '/dashboard' },
  { key: 'board', href: '/tracker' },
  { key: 'career', href: '/profile' },
  { key: 'answers', href: '/answers' },
  { key: 'settings', href: '/settings' },
];

/**
 * The app's five places, shown at the top of a page so the user can move between them
 * without going back to the home page. `current` marks the page being shown.
 */
export function SectionNav({ current }: { current?: Section }) {
  const { t } = useTranslations();
  return (
    <nav aria-label={t('sections.label')} className="mb-6 -ml-3 flex flex-wrap items-center gap-1">
      {LINKS.map(({ key, href }) => (
        <Link
          key={key}
          href={href}
          aria-current={current === key ? 'page' : undefined}
          className={cn(
            'rounded-md px-3 py-2 font-sans text-sm font-medium',
            'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary',
            current === key ? 'bg-ink text-white' : 'text-steel hover:bg-panel hover:text-ink'
          )}
        >
          {t(`sections.${key}`)}
        </Link>
      ))}
    </nav>
  );
}
