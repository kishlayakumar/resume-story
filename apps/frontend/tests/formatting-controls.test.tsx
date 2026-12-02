import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { FormattingControls } from '@/components/builder/formatting-controls';
import type { LayoutAdvice } from '@/lib/api/layout';
import {
  ACCENT_COLOR_MAP,
  DEFAULT_TEMPLATE_SETTINGS,
  OFFERED_TEMPLATES,
} from '@/lib/types/template-settings';

vi.mock('@/lib/i18n', () => ({
  useTranslations: () => ({
    t: (key: string, params?: Record<string, string | number>) =>
      params ? `${key} ${JSON.stringify(params)}` : key,
  }),
}));

/** A resume written for a job in the United Arab Emirates. */
const ADVICE: LayoutAdvice = {
  template: 'swiss-single',
  offered: ['swiss-single', 'modern', 'swiss-two-column', 'latex'],
  tailored: true,
  max_pages: 2,
  country: 'United Arab Emirates',
  country_code: 'AE',
  page_size: 'A4',
  photo: 'optional',
};

/** The paper, margin, spacing and type controls are folded away until asked for. */
const openFineTune = () =>
  fireEvent.click(screen.getByRole('button', { name: 'builder.formatting.fineTune' }));

const renderControls = () => {
  const onChange = vi.fn();
  render(<FormattingControls settings={DEFAULT_TEMPLATE_SETTINGS} onChange={onChange} />);
  return onChange;
};

describe('FormattingControls', () => {
  it('announces whether the panel is expanded', () => {
    renderControls();
    const toggle = screen.getByRole('button', { name: 'builder.formatting.panelTitle' });
    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('radiogroup')).not.toBeInTheDocument();
  });

  it('picks templates from a labelled radio group of equal-width tiles', () => {
    const onChange = renderControls();
    const group = screen.getByRole('radiogroup', { name: 'builder.formatting.template' });
    const selected = screen.getByRole('radio', {
      name: 'builder.formatting.templates.swissSingle.name',
    });
    expect(group).toContainElement(selected);
    expect(selected).toHaveAttribute('aria-checked', 'true');
    // Every tile wraps its name inside the same fixed-width column (owner F3).
    for (const radio of screen.getAllByRole('radio').filter((r) => group.contains(r))) {
      expect(radio.firstElementChild).toHaveClass('w-24');
    }

    fireEvent.click(
      screen.getByRole('radio', { name: 'builder.formatting.templates.swissTwoColumn.name' })
    );
    expect(onChange).toHaveBeenCalledWith(
      expect.objectContaining({ template: 'swiss-two-column' })
    );
  });

  it('offers no accent colour: a resume is drawn in the one blue of the app', () => {
    // Blue, green, orange and red used to be on offer for these layouts.
    for (const template of ['modern', 'vivid', 'vivid-single'] as const) {
      const { unmount } = render(
        <FormattingControls
          settings={{ ...DEFAULT_TEMPLATE_SETTINGS, template }}
          onChange={vi.fn()}
        />
      );
      expect(screen.queryByText(/accentColor/)).not.toBeInTheDocument();
      unmount();
    }
    // A resume saved in another colour draws in the same blue as the rest.
    const colours = new Set(Object.values(ACCENT_COLOR_MAP).map((colour) => colour.primary));
    expect([...colours]).toEqual(['#2B4ACB']);
  });

  it('offers the few layouts that are up to standard, not all ten', () => {
    renderControls();
    const group = screen.getByRole('radiogroup', { name: 'builder.formatting.template' });
    const names = screen
      .getAllByRole('radio')
      .filter((radio) => group.contains(radio))
      .map((radio) => radio.textContent);
    expect(names).toEqual([
      'builder.formatting.templates.swissSingle.name',
      'builder.formatting.templates.modern.name',
      'builder.formatting.templates.swissTwoColumn.name',
      'builder.formatting.templates.latex.name',
    ]);
    expect(OFFERED_TEMPLATES).toHaveLength(4);
    for (const gone of ['vivid', 'vividSingle', 'deedy', 'modernDeedy', 'clean']) {
      expect(
        screen.queryByRole('radio', { name: `builder.formatting.templates.${gone}.name` })
      ).not.toBeInTheDocument();
    }
  });

  it('keeps a layout that is no longer offered for a resume that is on it', () => {
    const onChange = vi.fn();
    render(
      <FormattingControls
        settings={{ ...DEFAULT_TEMPLATE_SETTINGS, template: 'deedy' }}
        onChange={onChange}
      />
    );
    // It still shows what the resume is on, and says it can be changed.
    expect(
      screen.getByRole('radio', { name: 'builder.formatting.templates.deedy.name' })
    ).toHaveAttribute('aria-checked', 'true');
    expect(screen.getByText(/builder\.formatting\.layout\.retired/)).toBeInTheDocument();
    // One press moves it to the layout that fits.
    fireEvent.click(screen.getByRole('button', { name: 'builder.formatting.layout.use' }));
    expect(onChange).toHaveBeenCalledWith(expect.objectContaining({ template: 'swiss-single' }));
  });

  it('says which layout fits the job and its country, and why', () => {
    render(
      <FormattingControls settings={DEFAULT_TEMPLATE_SETTINGS} onChange={vi.fn()} advice={ADVICE} />
    );
    expect(
      screen.getByText('builder.formatting.layout.bestFitFor {"country":"United Arab Emirates"}')
    ).toBeInTheDocument();
    expect(
      screen.getByText('builder.formatting.templates.swissSingle.description')
    ).toBeInTheDocument();
    // Paper, length and photo follow the country.
    expect(
      screen.getByText(
        'builder.formatting.layout.countryFacts {"paper":"A4","pages":2} builder.formatting.layout.photo.optional'
      )
    ).toBeInTheDocument();
    // The resume is already on it: nothing to press.
    expect(screen.getByText('builder.formatting.layout.inUse')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'builder.formatting.layout.use' })).toBeNull();
  });

  it('recommends a layout for a master CV without a country or a page limit', () => {
    render(
      <FormattingControls
        settings={DEFAULT_TEMPLATE_SETTINGS}
        onChange={vi.fn()}
        advice={{ ...ADVICE, tailored: false, max_pages: null, country: null, page_size: null }}
        pages={5}
      />
    );
    expect(screen.getByText('builder.formatting.layout.bestFit')).toBeInTheDocument();
    expect(screen.queryByText(/countryFacts|pageLimit/)).toBeNull();
    // A master CV holds everything and is not sent: five pages is not a problem.
    expect(screen.queryByText(/builder\.formatting\.layout\.overLimit/)).toBeNull();
  });

  it('says when a layout takes the resume over two pages, and fits it on request', () => {
    const onFit = vi.fn();
    const { rerender } = render(
      <FormattingControls
        settings={{ ...DEFAULT_TEMPLATE_SETTINGS, template: 'swiss-two-column' }}
        onChange={vi.fn()}
        advice={ADVICE}
        pages={3}
        onFit={onFit}
      />
    );
    expect(
      screen.getByText('builder.formatting.layout.overLimit {"pages":3,"max":2}')
    ).toBeInTheDocument();
    fireEvent.click(
      screen.getByRole('button', { name: 'builder.formatting.layout.fit {"max":2}' })
    );
    expect(onFit).toHaveBeenCalledTimes(1);

    // Tightened and now two pages: the warning goes, and it says what was done.
    rerender(
      <FormattingControls
        settings={{ ...DEFAULT_TEMPLATE_SETTINGS, template: 'swiss-two-column' }}
        onChange={vi.fn()}
        advice={ADVICE}
        pages={2}
        onFit={onFit}
        fitOutcome="fitted"
      />
    );
    expect(screen.queryByText(/builder\.formatting\.layout\.overLimit/)).toBeNull();
    expect(screen.getByText('builder.formatting.layout.fitted {"max":2}')).toBeInTheDocument();

    // Nothing left to tighten: the user is told to leave something out, not offered the button again.
    rerender(
      <FormattingControls
        settings={{ ...DEFAULT_TEMPLATE_SETTINGS, template: 'swiss-two-column' }}
        onChange={vi.fn()}
        advice={ADVICE}
        pages={3}
        onFit={onFit}
        fitOutcome="cannot"
      />
    );
    expect(screen.getByText('builder.formatting.layout.cannotFit {"max":2}')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /builder\.formatting\.layout\.fit/ })).toBeNull();
  });

  it('keeps the fine-tuning controls folded until asked for', () => {
    renderControls();
    expect(screen.queryByRole('radiogroup', { name: 'builder.formatting.pageSize' })).toBeNull();
    expect(screen.queryByText(/effective/i)).toBeNull();
    openFineTune();
    expect(
      screen.getByRole('radiogroup', { name: 'builder.formatting.pageSize' })
    ).toBeInTheDocument();
  });

  it('sets spacing levels and page size through radio groups', () => {
    const onChange = renderControls();
    openFineTune();
    const sectionSpacing = screen.getByRole('radiogroup', {
      name: 'builder.formatting.spacingSection:',
    });
    const level = Array.from(sectionSpacing.querySelectorAll('[role="radio"]')).find(
      (radio) => radio.textContent === '5'
    );
    fireEvent.click(level as HTMLElement);
    expect(onChange).toHaveBeenLastCalledWith(
      expect.objectContaining({
        spacing: expect.objectContaining({ section: 5 }),
      })
    );

    const pageSize = screen.getByRole('radiogroup', { name: 'builder.formatting.pageSize' });
    const letter = Array.from(pageSize.querySelectorAll('[role="radio"]')).find((radio) =>
      radio.textContent?.includes('builder.pageSize.usLetter')
    );
    fireEvent.click(letter as HTMLElement);
    expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({ pageSize: 'LETTER' }));
  });

  it('draws the reset icon at the Button primitive’s 16px, not a sub-16px override', () => {
    renderControls();
    openFineTune();
    const icon = screen
      .getByRole('button', { name: 'builder.formatting.resetDefaults' })
      .querySelector('svg');
    expect(icon).not.toBeNull();
    // Phosphor draws no class of its own, so a bare icon has no class attribute.
    expect(icon?.getAttribute('class') ?? '').not.toMatch(/\bsize-/);
  });

  it('toggles compact mode with a switch', () => {
    const onChange = renderControls();
    openFineTune();
    const compact = screen.getByRole('switch', { name: 'builder.formatting.compactMode' });
    expect(compact).toHaveAttribute('aria-checked', String(DEFAULT_TEMPLATE_SETTINGS.compactMode));
    fireEvent.click(compact);
    expect(onChange).toHaveBeenLastCalledWith(
      expect.objectContaining({ compactMode: !DEFAULT_TEMPLATE_SETTINGS.compactMode })
    );
  });
});
