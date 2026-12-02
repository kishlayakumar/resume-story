import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { SwissGrid } from '@/components/home/swiss-grid';

vi.mock('@/lib/i18n', () => ({
  useTranslations: () => ({ t: (key: string) => key }),
}));

describe('SwissGrid', () => {
  it('carries no project branding, version or community links', () => {
    render(<SwissGrid>{null}</SwissGrid>);

    expect(screen.queryByText('Resume Story')).toBeNull();
    expect(screen.queryByText(/^v\d/)).toBeNull();
    for (const name of [
      'community.follow',
      'community.star',
      'community.sponsor',
      'community.discord',
      'community.contributors',
    ]) {
      expect(screen.queryByRole('link', { name })).toBeNull();
    }
    // The footer is the page's navigation and nothing else.
    const footer = screen.getByRole('link', { name: 'nav.queue' }).closest('div.border-t');
    expect(footer!.nextElementSibling).toBeNull();
    expect(
      Array.from(footer!.querySelectorAll('a')).map((link) => link.getAttribute('href'))
    ).toEqual(['/queue', '/tracker', '/settings']);
  });

  it('links the job-first flow from the classic home: the five places and a new application', () => {
    render(<SwissGrid>{null}</SwissGrid>);

    const nav = screen.getByRole('navigation', { name: 'sections.label' });
    expect(Array.from(nav.querySelectorAll('a')).map((link) => link.getAttribute('href'))).toEqual([
      '/dashboard',
      '/tracker',
      '/profile',
      '/answers',
      '/settings',
    ]);
    const apply = screen.getByRole('link', { name: 'overview.apply.action' });
    expect(apply).toHaveAttribute('href', '/apply');
    // An outline button: the tiles keep the page's one blue action.
    expect(apply).not.toHaveClass('bg-primary');
  });

  it('names the tile region with its own heading, not a repeat of the page subtitle', () => {
    render(<SwissGrid>{null}</SwissGrid>);

    const heading = screen.getByRole('heading', { level: 2 });
    expect(heading).toHaveClass('sr-only');
    expect(heading).toHaveTextContent('dashboard.modulesHeading');
    // The subtitle keeps dashboard.selectModule; a screen reader must not hear it twice.
    expect(screen.getAllByText(/dashboard\.selectModule/)).toHaveLength(1);
    expect(heading).not.toHaveTextContent('dashboard.selectModule');
  });

  it('links the tailoring queue from the footer as a styled link, not a nested button', () => {
    render(<SwissGrid>{null}</SwissGrid>);

    const link = screen.getByRole('link', { name: 'nav.queue' });
    expect(link).toHaveAttribute('href', '/queue');
    expect(link.querySelector('button')).toBeNull();
    // The footer actions wrap on narrow screens instead of clipping.
    expect(link.parentElement).toHaveClass('flex-wrap');
  });
});
