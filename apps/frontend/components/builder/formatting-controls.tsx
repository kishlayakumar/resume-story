'use client';

import React, { useId, useState } from 'react';
import { Alert } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { SegmentedControl } from '@/components/ui/segmented-control';
import { StatusIndicator } from '@/components/ui/status-indicator';
import { ToggleSwitch } from '@/components/ui/toggle-switch';
import { CaretDown, CaretUp, ArrowCounterClockwise, Check } from '@phosphor-icons/react';
import type { LayoutAdvice } from '@/lib/api/layout';
import {
  type TemplateSettings,
  type TemplateType,
  type PageSize,
  type SpacingLevel,
  type HeaderFontFamily,
  type BodyFontFamily,
  DEFAULT_TEMPLATE_SETTINGS,
  OFFERED_TEMPLATES,
  applyTemplatePreset,
  PAGE_SIZE_INFO,
} from '@/lib/types/template-settings';
import { TemplateThumbnail } from './template-selector';
import { useTranslations } from '@/lib/i18n';

/** Translation key of each layout's name and one-line description. */
const TEMPLATE_KEY: Record<TemplateType, string> = {
  'swiss-single': 'swissSingle',
  'swiss-two-column': 'swissTwoColumn',
  modern: 'modern',
  'modern-two-column': 'modernTwoColumn',
  latex: 'latex',
  clean: 'clean',
  vivid: 'vivid',
  'vivid-single': 'vividSingle',
  'modern-deedy': 'modernDeedy',
  deedy: 'deedy',
};

/** What became of a request to fit the resume to its page limit. */
export type FitOutcome = 'fitted' | 'cannot' | null;

interface FormattingControlsProps {
  settings: TemplateSettings;
  onChange: (settings: TemplateSettings) => void;
  /** Which layout fits this resume best and how long it may be; null while unknown. */
  advice?: LayoutAdvice | null;
  /** How many pages the resume is with these settings; null while it is measured. */
  pages?: number | null;
  /** Tighten the spacing until the resume fits its page limit. */
  onFit?: () => void;
  fitOutcome?: FitOutcome;
}

/**
 * Layout and formatting of one resume.
 *
 * The layout comes first, as a recommendation: the one that fits this resume's job and
 * country best, with the few other layouts that are up to standard beside it. A resume
 * written for a job has a page limit, and this says so the moment a layout or a setting
 * takes it over. The numeric controls (paper, margins, spacing, type) are for fine-tuning
 * and stay folded until asked for.
 */
export const FormattingControls: React.FC<FormattingControlsProps> = ({
  settings,
  onChange,
  advice = null,
  pages = null,
  onFit,
  fitOutcome = null,
}) => {
  const { t } = useTranslations();
  const [isExpanded, setIsExpanded] = useState(true);
  const [fineTune, setFineTune] = useState(false);
  const contentId = useId();
  const fineTuneId = useId();

  const best: TemplateType = (advice?.template as TemplateType) ?? OFFERED_TEMPLATES[0];
  const offered = (
    advice?.offered?.length ? (advice.offered as TemplateType[]) : OFFERED_TEMPLATES
  ).filter((template) => template in TEMPLATE_KEY);
  // A resume saved on a layout that is no longer offered keeps it, and shows it here
  // so the user can see what it is on and move off it.
  const shown = offered.includes(settings.template) ? offered : [...offered, settings.template];
  const retired = !offered.includes(settings.template);
  const maxPages = advice?.tailored ? advice.max_pages : null;
  const overLimit = maxPages != null && pages != null && pages > maxPages;

  const name = (template: TemplateType) =>
    t(`builder.formatting.templates.${TEMPLATE_KEY[template]}.name`);

  const handleTemplateChange = (template: TemplateType) => {
    // Single-typeface templates (latex/clean) seed their signature fonts on selection
    // so they match their reference look by default; both font controls stay live.
    onChange(applyTemplatePreset(settings, template));
  };

  const handleMarginChange = (key: keyof TemplateSettings['margins'], value: number) => {
    onChange({ ...settings, margins: { ...settings.margins, [key]: value } });
  };

  const handleSpacingChange = (key: keyof TemplateSettings['spacing'], value: SpacingLevel) => {
    onChange({ ...settings, spacing: { ...settings.spacing, [key]: value } });
  };

  const handleFontChange = (key: keyof TemplateSettings['fontSize'], value: SpacingLevel) => {
    onChange({ ...settings, fontSize: { ...settings.fontSize, [key]: value } });
  };

  const getFontLabel = (font: HeaderFontFamily | BodyFontFamily) => {
    if (font === 'sans-serif') return t('builder.formatting.fontNames.sans');
    if (font === 'serif') return t('builder.formatting.fontNames.serif');
    return t('builder.formatting.fontNames.mono');
  };

  const groupLabel = 'mb-3 text-sm font-medium text-ink';
  const rowLabel = 'w-16 shrink-0 text-sm text-ink-soft';

  return (
    <div className="rounded-lg border border-ink bg-white shadow-sw-nested">
      {/* Header - Always Visible */}
      <button
        type="button"
        onClick={() => setIsExpanded(!isExpanded)}
        aria-expanded={isExpanded}
        aria-controls={contentId}
        className="flex w-full items-center justify-between rounded-lg p-4 text-left hover:bg-paper transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-primary"
      >
        <span className="font-sans text-sm font-semibold text-ink">
          {t('builder.formatting.panelTitle')}
        </span>
        {isExpanded ? (
          <CaretUp aria-hidden="true" className="size-4 text-steel" />
        ) : (
          <CaretDown aria-hidden="true" className="size-4 text-steel" />
        )}
      </button>

      {isExpanded && (
        <div id={contentId} className="space-y-6 border-t border-ink p-4">
          {/* The layout: a recommendation first, the alternatives beside it */}
          <div className="space-y-4">
            <div className="rounded-lg border border-ink bg-paper p-4">
              <StatusIndicator tone="ready" live={false}>
                {advice?.country
                  ? t('builder.formatting.layout.bestFitFor', { country: advice.country })
                  : t('builder.formatting.layout.bestFit')}
              </StatusIndicator>
              <p className="mt-2 text-sm font-medium text-ink">{name(best)}</p>
              <p className="mt-1 max-w-[60ch] text-sm text-ink-soft">
                {t(`builder.formatting.templates.${TEMPLATE_KEY[best]}.description`)}
              </p>
              {advice?.tailored && advice.max_pages != null && (
                <p className="mt-1 max-w-[60ch] text-sm text-ink-soft">
                  {advice.page_size
                    ? t('builder.formatting.layout.countryFacts', {
                        paper: advice.page_size === 'A4' ? 'A4' : t('builder.pageSize.usLetter'),
                        pages: advice.max_pages,
                      })
                    : t('builder.formatting.layout.pageLimit', { pages: advice.max_pages })}
                  {advice.photo && ` ${t(`builder.formatting.layout.photo.${advice.photo}`)}`}
                </p>
              )}
              {settings.template === best ? (
                <p className="mt-3 inline-flex items-center gap-2 text-sm text-ink-soft">
                  <Check aria-hidden="true" weight="bold" className="size-4 text-success" />
                  {t('builder.formatting.layout.inUse')}
                </p>
              ) : (
                <Button
                  type="button"
                  size="sm"
                  className="mt-3"
                  onClick={() => handleTemplateChange(best)}
                >
                  {t('builder.formatting.layout.use')}
                </Button>
              )}
            </div>

            {overLimit && (
              <Alert tone="warning">
                <p>{t('builder.formatting.layout.overLimit', { pages, max: maxPages })}</p>
                {fitOutcome === 'cannot' ? (
                  <p className="mt-2">
                    {t('builder.formatting.layout.cannotFit', { max: maxPages })}
                  </p>
                ) : (
                  onFit && (
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      className="mt-3"
                      onClick={onFit}
                    >
                      {t('builder.formatting.layout.fit', { max: maxPages })}
                    </Button>
                  )
                )}
              </Alert>
            )}
            {!overLimit && fitOutcome === 'fitted' && maxPages != null && (
              <p role="status" className="text-sm text-ink-soft">
                {t('builder.formatting.layout.fitted', { max: maxPages })}
              </p>
            )}

            <div>
              <h4 id={`${contentId}-template`} className={groupLabel}>
                {t('builder.formatting.template')}
              </h4>
              <SegmentedControl
                variant="outline"
                size="sm"
                aria-labelledby={`${contentId}-template`}
                className="gap-3"
                value={settings.template}
                onChange={handleTemplateChange}
                items={shown.map((template) => ({
                  value: template,
                  title: t(`builder.formatting.templates.${TEMPLATE_KEY[template]}.description`),
                  label: (
                    // Fixed-width tile (owner F3): every tile matches the thumbnail and
                    // the name wraps onto at most two balanced lines.
                    <span className="flex w-24 flex-col items-center gap-2">
                      <TemplateThumbnail
                        type={template}
                        isActive={settings.template === template}
                      />
                      <span className="flex min-h-8 items-center justify-center whitespace-normal text-balance text-center font-medium leading-tight">
                        {name(template)}
                      </span>
                    </span>
                  ),
                }))}
              />
              {retired && (
                <p className="mt-3 max-w-[60ch] text-sm text-ink-soft">
                  {t('builder.formatting.layout.retired', { name: name(settings.template) })}
                </p>
              )}
            </div>
          </div>

          {/* Fine-tuning: folded until asked for */}
          <div className="border-t border-ink pt-4">
            <button
              type="button"
              onClick={() => setFineTune(!fineTune)}
              aria-expanded={fineTune}
              aria-controls={fineTuneId}
              className="flex w-full items-center justify-between rounded-md py-1 text-left text-sm font-medium text-ink hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 focus-visible:ring-offset-white"
            >
              {t('builder.formatting.fineTune')}
              {fineTune ? (
                <CaretUp aria-hidden="true" className="size-4 text-steel" />
              ) : (
                <CaretDown aria-hidden="true" className="size-4 text-steel" />
              )}
            </button>

            {fineTune && (
              <div id={fineTuneId} className="mt-4 space-y-6">
                {/* Page Size */}
                <div>
                  <h4 id={`${contentId}-page-size`} className={groupLabel}>
                    {t('builder.formatting.pageSize')}
                  </h4>
                  <SegmentedControl
                    size="sm"
                    aria-labelledby={`${contentId}-page-size`}
                    className="grid grid-cols-2"
                    value={settings.pageSize}
                    onChange={(pageSize: PageSize) => onChange({ ...settings, pageSize })}
                    items={(Object.keys(PAGE_SIZE_INFO) as PageSize[]).map((size) => ({
                      value: size,
                      label: (
                        <span className="flex flex-col items-center py-1">
                          <span className="font-medium">
                            {size === 'A4' ? 'A4' : t('builder.pageSize.usLetter')}
                          </span>
                          <span className="tabular-nums">{PAGE_SIZE_INFO[size].dimensions}</span>
                        </span>
                      ),
                    }))}
                  />
                </div>

                {/* Margins */}
                <div>
                  <h4 className={groupLabel}>{t('builder.formatting.margins')}</h4>
                  <div className="grid gap-4 sm:grid-cols-2">
                    <MarginSlider
                      label={t('builder.formatting.margin.top')}
                      value={settings.margins.top}
                      onChange={(v) => handleMarginChange('top', v)}
                    />
                    <MarginSlider
                      label={t('builder.formatting.margin.bottom')}
                      value={settings.margins.bottom}
                      onChange={(v) => handleMarginChange('bottom', v)}
                    />
                    <MarginSlider
                      label={t('builder.formatting.margin.left')}
                      value={settings.margins.left}
                      onChange={(v) => handleMarginChange('left', v)}
                    />
                    <MarginSlider
                      label={t('builder.formatting.margin.right')}
                      value={settings.margins.right}
                      onChange={(v) => handleMarginChange('right', v)}
                    />
                  </div>
                </div>

                {/* Spacing */}
                <div>
                  <h4 className={groupLabel}>{t('builder.formatting.spacing')}</h4>
                  <div className="space-y-3">
                    <SpacingSelector
                      label={t('builder.formatting.spacingSection')}
                      value={settings.spacing.section}
                      onChange={(v) => handleSpacingChange('section', v)}
                    />
                    <SpacingSelector
                      label={t('builder.formatting.spacingItems')}
                      value={settings.spacing.item}
                      onChange={(v) => handleSpacingChange('item', v)}
                    />
                    <SpacingSelector
                      label={t('builder.formatting.spacingLines')}
                      value={settings.spacing.lineHeight}
                      onChange={(v) => handleSpacingChange('lineHeight', v)}
                    />
                  </div>
                </div>

                {/* Type */}
                <div>
                  <h4 className={groupLabel}>{t('builder.formatting.fontSize')}</h4>
                  <div className="space-y-3">
                    <SpacingSelector
                      label={t('builder.formatting.baseFontSize')}
                      value={settings.fontSize.base}
                      onChange={(v) => handleFontChange('base', v)}
                    />
                    <SpacingSelector
                      label={t('builder.formatting.headerScale')}
                      value={settings.fontSize.headerScale}
                      onChange={(v) => handleFontChange('headerScale', v)}
                    />
                    <div className="flex flex-wrap items-center gap-2">
                      <span id={`${contentId}-header-font`} className={rowLabel}>
                        {t('builder.formatting.headerFontFamily')}:
                      </span>
                      <SegmentedControl
                        size="sm"
                        className="gap-1"
                        aria-labelledby={`${contentId}-header-font`}
                        value={settings.fontSize.headerFont}
                        onChange={(headerFont: HeaderFontFamily) =>
                          onChange({ ...settings, fontSize: { ...settings.fontSize, headerFont } })
                        }
                        items={(['serif', 'sans-serif', 'mono'] as HeaderFontFamily[]).map(
                          (font) => ({
                            value: font,
                            label: (
                              <span style={{ fontFamily: FONT_PREVIEW[font] }}>
                                {getFontLabel(font)}
                              </span>
                            ),
                          })
                        )}
                      />
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span id={`${contentId}-body-font`} className={rowLabel}>
                        {t('builder.formatting.bodyFontFamily')}:
                      </span>
                      <SegmentedControl
                        size="sm"
                        className="gap-1"
                        aria-labelledby={`${contentId}-body-font`}
                        value={settings.fontSize.bodyFont}
                        onChange={(bodyFont: BodyFontFamily) =>
                          onChange({ ...settings, fontSize: { ...settings.fontSize, bodyFont } })
                        }
                        items={(['serif', 'sans-serif', 'mono'] as BodyFontFamily[]).map(
                          (font) => ({
                            value: font,
                            label: (
                              <span style={{ fontFamily: FONT_PREVIEW[font] }}>
                                {getFontLabel(font)}
                              </span>
                            ),
                          })
                        )}
                      />
                    </div>
                  </div>
                </div>

                {/* Options */}
                <div>
                  <h4 className={groupLabel}>{t('builder.formatting.options')}</h4>
                  <div className="space-y-3">
                    <ToggleSwitch
                      variant="inline"
                      label={t('builder.formatting.compactMode')}
                      checked={settings.compactMode}
                      onCheckedChange={(compactMode) => onChange({ ...settings, compactMode })}
                    />
                    <ToggleSwitch
                      variant="inline"
                      label={t('builder.formatting.contactIcons')}
                      checked={settings.showContactIcons}
                      onCheckedChange={(showContactIcons) =>
                        onChange({ ...settings, showContactIcons })
                      }
                    />
                  </div>
                </div>

                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => onChange(DEFAULT_TEMPLATE_SETTINGS)}
                  className="w-full"
                >
                  <ArrowCounterClockwise aria-hidden="true" />
                  {t('builder.formatting.resetDefaults')}
                </Button>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};

/** Font stacks for the font-family option labels, so each option previews its face. */
const FONT_PREVIEW: Record<HeaderFontFamily, string> = {
  serif: 'Georgia, serif',
  'sans-serif': 'system-ui, sans-serif',
  mono: 'monospace',
};

/**
 * Margin Slider Component
 *
 * Range input for margin values (5-25mm)
 */
interface MarginSliderProps {
  label: string;
  value: number;
  onChange: (value: number) => void;
}

const MarginSlider: React.FC<MarginSliderProps> = ({ label, value, onChange }) => {
  const inputId = useId();
  return (
    <div className="flex items-center gap-2">
      <label htmlFor={inputId} className="w-14 shrink-0 text-sm text-ink-soft">
        {label}:
      </label>
      <input
        id={inputId}
        type="range"
        min={5}
        max={25}
        value={value}
        onChange={(e) => onChange(Number.parseInt(e.target.value, 10))}
        className="w-full accent-ink"
      />
      <span className="w-6 text-right text-sm text-ink-soft tabular-nums">{value}</span>
    </div>
  );
};

/**
 * Spacing Selector Component
 *
 * Segmented control for selecting spacing levels (1-5)
 */
interface SpacingSelectorProps {
  label: string;
  value: SpacingLevel;
  onChange: (value: SpacingLevel) => void;
}

const SPACING_LEVELS: SpacingLevel[] = [1, 2, 3, 4, 5];

const SpacingSelector: React.FC<SpacingSelectorProps> = ({ label, value, onChange }) => {
  const labelId = useId();
  return (
    <div className="flex items-center gap-2">
      <span id={labelId} className="w-16 shrink-0 text-sm text-ink-soft">
        {label}:
      </span>
      <SegmentedControl
        size="sm"
        className="gap-1"
        aria-labelledby={labelId}
        value={String(value)}
        onChange={(level) => onChange(Number(level) as SpacingLevel)}
        items={SPACING_LEVELS.map((level) => ({
          value: String(level),
          label: <span className="tabular-nums">{level}</span>,
        }))}
      />
    </div>
  );
};

export default FormattingControls;
