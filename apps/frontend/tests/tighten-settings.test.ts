import { describe, expect, it } from 'vitest';
import {
  DEFAULT_TEMPLATE_SETTINGS,
  TIGHTEST_MARGIN_MM,
  tightenSettings,
  type TemplateSettings,
} from '@/lib/types/template-settings';

/** Every step from these settings down to the floor. */
const ladder = (start: TemplateSettings): TemplateSettings[] => {
  const steps: TemplateSettings[] = [];
  let next = tightenSettings(start);
  while (next && steps.length < 50) {
    steps.push(next);
    next = tightenSettings(next);
  }
  return steps;
};

describe('tightening a resume to its page limit', () => {
  it('goes one step at a time, spacing first and type size last', () => {
    const steps = ladder(DEFAULT_TEMPLATE_SETTINGS);
    const changed = steps.map((step, index) => {
      const before = index === 0 ? DEFAULT_TEMPLATE_SETTINGS : steps[index - 1];
      const diff: string[] = [];
      if (step.compactMode !== before.compactMode) diff.push('compact');
      if (step.spacing.section !== before.spacing.section) diff.push('section');
      if (step.spacing.item !== before.spacing.item) diff.push('item');
      if (step.spacing.lineHeight !== before.spacing.lineHeight) diff.push('lines');
      if (step.margins.top !== before.margins.top) diff.push('margins');
      if (step.fontSize.base !== before.fontSize.base) diff.push('type');
      return diff.join('+');
    });
    expect(changed).toEqual([
      'compact',
      'section',
      'section',
      'item',
      'lines',
      'margins',
      'margins',
      'type',
    ]);
  });

  it('stops at a floor a reader can still read', () => {
    const steps = ladder(DEFAULT_TEMPLATE_SETTINGS);
    const tightest = steps[steps.length - 1];
    expect(tightenSettings(tightest)).toBeNull();
    // Lines never closer than level 2, type never smaller than level 2 (12px).
    expect(tightest.spacing.lineHeight).toBe(2);
    expect(tightest.fontSize.base).toBe(2);
    expect(tightest.margins.top).toBe(TIGHTEST_MARGIN_MM);
    expect(tightest.margins.bottom).toBe(TIGHTEST_MARGIN_MM);
  });

  it('changes nothing but spacing, margins and type size', () => {
    const start: TemplateSettings = {
      ...DEFAULT_TEMPLATE_SETTINGS,
      template: 'swiss-two-column',
      pageSize: 'LETTER',
      margins: { top: 12, bottom: 6, left: 14, right: 15 },
    };
    for (const step of ladder(start)) {
      expect(step.template).toBe('swiss-two-column');
      expect(step.pageSize).toBe('LETTER');
      expect(step.margins.left).toBe(14);
      expect(step.margins.right).toBe(15);
      expect(step.fontSize.headerFont).toBe(start.fontSize.headerFont);
      // A margin already under the floor is not widened.
      expect(step.margins.bottom).toBeGreaterThanOrEqual(6);
      expect(step.margins.bottom).toBeLessThanOrEqual(8);
    }
    // And the settings handed in are not changed in place.
    expect(start.compactMode).toBe(false);
    expect(start.margins.top).toBe(12);
  });
});
