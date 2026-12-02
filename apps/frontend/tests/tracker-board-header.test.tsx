import { render, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { KanbanBoard } from '@/components/tracker/kanban-board';
import {
  APPLICATION_STATUS_ORDER,
  listApplications,
  type Application,
  type ApplicationColumns,
} from '@/lib/api/tracker';

vi.mock('@/lib/i18n', () => ({ useTranslations: () => ({ t: (key: string) => key }) }));
vi.mock('next/navigation', () => ({ useRouter: () => ({ push: vi.fn() }) }));

vi.mock('@/lib/api/tracker', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/api/tracker')>();
  return { ...actual, listApplications: vi.fn() };
});

function columnsWith(cards: Application[]): ApplicationColumns {
  const columns = Object.fromEntries(
    APPLICATION_STATUS_ORDER.map((status) => [status, []])
  ) as unknown as ApplicationColumns;
  columns.saved = cards;
  return columns;
}

describe('KanbanBoard header', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('announces loading with a status region instead of a silent spinner', () => {
    vi.mocked(listApplications).mockReturnValue(new Promise(() => {}));
    render(<KanbanBoard />);
    expect(screen.getByRole('status')).toHaveTextContent('common.loading');
  });

  it('opens like every other page: the five places, one short H1 and a plain caption', async () => {
    vi.mocked(listApplications).mockResolvedValue({ columns: columnsWith([]) });
    render(<KanbanBoard />);
    await screen.findByText('tracker.empty.title');

    const headings = screen.getAllByRole('heading', { level: 1 });
    expect(headings).toHaveLength(1);
    const title = headings[0];
    expect(title).toHaveTextContent('tracker.title');
    expect(title).toHaveClass(
      'font-serif',
      'text-2xl',
      'md:text-3xl',
      'font-semibold',
      'leading-tight'
    );
    expect(title).not.toHaveClass('text-4xl', 'md:text-5xl');
    // A real minimum width, so the actions wrap before they squeeze the title.
    expect(title.parentElement).toHaveClass('min-w-[14rem]', 'flex-1');
    expect(title.parentElement).not.toHaveClass('min-w-0');

    // The board is one of the five places, marked as the current one. There is no
    // separate "back to dashboard" link: the navigation is how every page gets around.
    expect(screen.queryByRole('link', { name: 'nav.backToDashboard' })).toBeNull();
    const nav = screen.getByRole('navigation', { name: 'sections.label' });
    expect(within(nav).getByRole('link', { name: 'sections.board' })).toHaveAttribute(
      'aria-current',
      'page'
    );
    expect(within(nav).getByRole('link', { name: 'sections.applications' })).toHaveAttribute(
      'href',
      '/dashboard'
    );

    // A caption in the reading face, not the old mono label.
    const caption = screen.getByText(/tracker\.subtitle/);
    expect(caption).toHaveClass('font-sans', 'text-sm', 'text-steel');
    expect(caption).not.toHaveClass('font-mono');

    const band = title.closest('header');
    expect(band).toHaveClass('px-4', 'md:px-12', 'border-b', 'border-ink');
    expect(band).not.toHaveClass('p-8', 'md:p-12');
    expect(band).toContainElement(nav);

    // Every control in the band is h-8, so the band height never changes.
    const manage = screen.getByRole('button', { name: 'tracker.manage' });
    const add = screen.getByRole('button', { name: 'tracker.addApplication' });
    expect(band).toContainElement(add);
    expect(manage).toHaveClass('h-8');
    expect(add).toHaveClass('h-8');
    // Actions stay right-aligned when they wrap onto their own row.
    expect(add.parentElement).toHaveClass('ml-auto');
  });

  it('keeps the scroll controls at the compact h-8 size', async () => {
    // Make the board overflow so the prev/next controls render.
    vi.spyOn(HTMLElement.prototype, 'scrollWidth', 'get').mockReturnValue(2000);
    vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(500);
    const card = { application_id: 'a1', company: 'Acme', role: 'Engineer' } as Application;
    vi.mocked(listApplications).mockResolvedValue({ columns: columnsWith([card]) });

    render(<KanbanBoard />);

    for (const name of ['tracker.scroll.prev', 'tracker.scroll.next']) {
      expect(await screen.findByRole('button', { name })).toHaveClass('h-8', 'w-8');
    }
  });
});
