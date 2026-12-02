import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApplicationCard } from '@/components/tracker/application-card';
import type { Application } from '@/lib/api/tracker';

vi.mock('@/lib/i18n', () => ({
  useTranslations: () => ({ t: (key: string) => key, locale: 'en' }),
}));
const sortable = vi.hoisted(() => ({
  onPointerDown: vi.fn(),
  onKeyDown: vi.fn(),
  setActivatorNodeRef: vi.fn(),
}));
vi.mock('@dnd-kit/sortable', () => ({
  useSortable: () => ({
    attributes: { 'aria-roledescription': 'sortable', tabIndex: 0 },
    listeners: { onPointerDown: sortable.onPointerDown, onKeyDown: sortable.onKeyDown },
    setNodeRef: () => {},
    setActivatorNodeRef: sortable.setActivatorNodeRef,
    transform: null,
    transition: undefined,
    isDragging: false,
  }),
}));

const application = {
  application_id: 'a1',
  company: 'Acme',
  role: 'Engineer',
  applied_at: null,
} as Application;

const onOpen = vi.fn();
const onToggleSelect = vi.fn();

function renderCard(props: { selected: boolean; sharedResume?: boolean }) {
  return render(
    <ApplicationCard
      application={application}
      selected={props.selected}
      sharedResume={props.sharedResume ?? false}
      onToggleSelect={onToggleSelect}
      onOpen={onOpen}
    />
  );
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe('ApplicationCard', () => {
  it('marks selection with an ink ring so it never reads as blue focus or an action', () => {
    renderCard({ selected: true });
    const card = screen.getByRole('checkbox').closest('.ring-2');
    expect(card).not.toBeNull();
    expect(card).toHaveClass('ring-ink');
    expect(card).not.toHaveClass('ring-primary');
  });

  it('has no selection ring when unselected', () => {
    renderCard({ selected: false });
    expect(screen.getByRole('checkbox').closest('.ring-2')).toBeNull();
  });

  it('keeps the shared-resume glyph at the 16px floor', () => {
    renderCard({ selected: false, sharedResume: true });
    const badge = screen.getByText('tracker.card.sharedResume');
    expect(badge.querySelector('svg')).toHaveClass('size-4');
    expect(badge.querySelector('svg')).not.toHaveClass('size-3');
  });

  it('can be picked up from anywhere on the card, not only the six-dot handle', () => {
    renderCard({ selected: false });
    // The company, the role and the handle all sit inside the element that starts a drag.
    fireEvent.pointerDown(screen.getByText('Acme'));
    fireEvent.pointerDown(screen.getByText('Engineer'));
    fireEvent.pointerDown(screen.getByRole('button', { name: 'tracker.card.dragAria' }));
    expect(sortable.onPointerDown).toHaveBeenCalledTimes(3);
  });

  it('keeps the handle as the keyboard grip, so Enter on the title only opens the card', () => {
    renderCard({ selected: false });
    const handle = screen.getByRole('button', { name: 'tracker.card.dragAria' });
    // dnd-kit starts a keyboard drag only from the activator node: the handle.
    expect(sortable.setActivatorNodeRef).toHaveBeenCalledWith(handle);
    expect(handle).toHaveAttribute('aria-roledescription', 'sortable');
    expect(handle).toHaveAttribute('tabindex', '0');
    // A finger on the handle drags; a finger elsewhere on the card scrolls the column.
    expect(handle).toHaveClass('touch-none');
    expect(screen.getByText('Acme').closest('.touch-none')).toBeNull();
  });

  it('still opens on a click and still ticks its checkbox', () => {
    renderCard({ selected: false });
    fireEvent.click(screen.getByText('Acme'));
    expect(onOpen).toHaveBeenCalledWith('a1');
    fireEvent.click(screen.getByRole('checkbox'));
    expect(onToggleSelect).toHaveBeenCalledWith('a1');
    // Ticking the box is not opening the card.
    expect(onOpen).toHaveBeenCalledTimes(1);
  });
});
