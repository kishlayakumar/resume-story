import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApplicationCardPreview } from '@/components/tracker/application-card';
import { BOARD_AUTO_SCROLL, KanbanBoard } from '@/components/tracker/kanban-board';
import {
  APPLICATION_STATUS_ORDER,
  listApplications,
  updateApplication,
  type Application,
  type ApplicationColumns,
} from '@/lib/api/tracker';

vi.mock('@/lib/i18n', () => ({
  useTranslations: () => ({ t: (key: string) => key, locale: 'en' }),
}));
vi.mock('next/navigation', () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock('@/lib/api/tracker', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/api/tracker')>();
  return { ...actual, listApplications: vi.fn(), updateApplication: vi.fn() };
});

const card: Application = {
  application_id: 'a1',
  job_id: 'j1',
  resume_id: 'r1',
  master_resume_id: null,
  status: 'saved',
  company: 'Acme',
  role: 'Engineer',
  applied_at: null,
  notes: null,
  position: 0,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
};

function columnsWith(cards: Application[]): ApplicationColumns {
  const columns = Object.fromEntries(
    APPLICATION_STATUS_ORDER.map((status) => [status, []])
  ) as unknown as ApplicationColumns;
  columns.saved = cards;
  return columns;
}

/** Copies of the card's title that are drawn outside every column: the dragged copy. */
const floating = () => screen.queryAllByText('Acme').filter((el) => !el.closest('[data-column]'));

afterEach(() => {
  vi.clearAllMocks();
});

describe('dragging a card on the board', () => {
  it('draws the dragged card on the page, outside its column, and removes it when the drag ends', async () => {
    vi.mocked(listApplications).mockResolvedValue({ columns: columnsWith([card]) });
    render(<KanbanBoard />);
    const handle = await screen.findByRole('button', { name: 'tracker.card.dragAria' });
    expect(floating()).toHaveLength(0);

    // Pick the card up from the keyboard grip.
    fireEvent.keyDown(handle, { code: 'Space' });
    await waitFor(() => expect(floating()).toHaveLength(1));
    const copy = floating()[0];
    // A column cuts off whatever leaves it; the copy is not inside one, so it cannot be.
    expect(copy.closest('.overflow-y-auto')).toBeNull();
    expect(copy.closest('[data-column]')).toBeNull();
    // It is a picture of the card: nothing in it can be clicked or ticked.
    const face = copy.closest('.shadow-sw-default') as HTMLElement;
    expect(face).not.toBeNull();
    expect(face.querySelector('button, input, a')).toBeNull();
    // The card it was lifted from stays in its column as a faint placeholder.
    const placeholder = screen
      .getAllByText('Acme')
      .find((el) => el.closest('[data-column]')) as HTMLElement;
    expect(placeholder.closest('[style*="opacity: 0.4"]')).not.toBeNull();

    // Escape puts it back: no copy left on the page, and nothing was moved.
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
    fireEvent.keyDown(document, { code: 'Escape' });
    await waitFor(() => expect(floating()).toHaveLength(0));
    expect(updateApplication).not.toHaveBeenCalled();
  });

  it('lets a column scroll up and down only, so a card dragged across never scrolls it sideways', async () => {
    vi.mocked(listApplications).mockResolvedValue({ columns: columnsWith([card]) });
    render(<KanbanBoard />);
    await screen.findByText('Acme');
    const lists = Array.from(document.querySelectorAll('[data-column] .overflow-y-auto'));
    expect(lists).toHaveLength(APPLICATION_STATUS_ORDER.length);
    for (const list of lists) {
      expect(list).toHaveClass('overflow-x-hidden');
    }
  });

  it('scrolls the board only when the pointer is near its edge', () => {
    // dnd-kit's default is 20% of the board on each side, which moved the board from
    // under a card aimed at a middle column.
    expect(BOARD_AUTO_SCROLL.threshold.x).toBeLessThanOrEqual(0.1);
    expect(BOARD_AUTO_SCROLL.threshold.x).toBeGreaterThan(0);
  });
});

describe('ApplicationCardPreview', () => {
  it('shows the company and the role, and falls back when either is missing', () => {
    const { rerender } = render(<ApplicationCardPreview application={card} />);
    expect(screen.getByText('Acme')).toBeInTheDocument();
    expect(screen.getByText('Engineer')).toBeInTheDocument();
    rerender(<ApplicationCardPreview application={{ ...card, company: ' ', role: null }} />);
    expect(screen.getByText('tracker.card.companyUnknown')).toBeInTheDocument();
    expect(screen.getByText('tracker.card.roleUnknown')).toBeInTheDocument();
  });
});
