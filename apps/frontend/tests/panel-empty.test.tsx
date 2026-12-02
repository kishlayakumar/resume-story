import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { PanelHeader } from '@/components/ui/panel-header';
import { EmptyState } from '@/components/ui/empty-state';

describe('PanelHeader', () => {
  it('is a heading on a hairline, with no coloured mark beside it', () => {
    // It used to open with a blue, green or black dot by "tone", which meant nothing
    // to a user and read as a status mark.
    const { container } = render(<PanelHeader tone="output" title="Preview" />);
    const heading = screen.getByRole('heading', { level: 2, name: 'Preview' });
    expect(heading).toHaveClass('font-sans', 'text-base', 'font-semibold');
    expect(heading.previousElementSibling).toBeNull();
    expect(container.querySelector('.bg-success, .bg-primary, .rounded-full')).toBeNull();
  });

  it('renders actions in the right-hand slot', () => {
    render(
      <PanelHeader title="Editor">
        <button>Save</button>
      </PanelHeader>
    );
    expect(screen.getByRole('button', { name: 'Save' })).toBeInTheDocument();
  });
});

describe('PanelHeader actions slot', () => {
  it('renders a numeric 0 inside the slot instead of a bare 0 beside it', () => {
    const { container } = render(<PanelHeader title="Queue">{0}</PanelHeader>);
    const slot = screen.getByText('0');
    expect(slot).toHaveClass('flex', 'shrink-0');
    expect(slot.parentElement).toBe(container.firstElementChild);
  });

  it.each([[null], [undefined], [false]])('renders no slot for %s', (children) => {
    const { container } = render(<PanelHeader title="Queue">{children}</PanelHeader>);
    expect(container.firstElementChild?.children).toHaveLength(1);
  });
});

describe('EmptyState', () => {
  it('is left-aligned with no icon tile and at most one action', () => {
    const { container } = render(
      <EmptyState
        title="No entries"
        description="Add your first role."
        action={<button>Add</button>}
      />
    );
    const root = container.firstChild as HTMLElement;
    expect(root).toHaveClass('items-start', 'text-left');
    expect(root.className).not.toMatch(/text-center|justify-center/);
    expect(screen.getByText('No entries')).toHaveClass('font-sans', 'font-semibold');
    expect(screen.getByText('Add your first role.')).toHaveClass('max-w-[60ch]');
  });

  it('has a framed variant for empty list slots', () => {
    const { container } = render(<EmptyState variant="framed" title="Empty" />);
    expect(container.firstChild).toHaveClass('border', 'border-dashed', 'border-field', 'bg-paper');
  });
});
