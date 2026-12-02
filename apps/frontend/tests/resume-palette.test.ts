import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { ACCENT_COLOR_MAP, RESUME_ACCENT } from '@/lib/types/template-settings';

const read = (path: string) => readFileSync(resolve(__dirname, '..', path), 'utf8');
const value = (css: string, name: string) => {
  const match = css.match(new RegExp(`${name}:\\s*(#[0-9a-fA-F]{6})`));
  if (!match) throw new Error(`${name} not found`);
  return match[1].toLowerCase();
};

/** Each colour of a resume, and the app token it must equal. */
const PAIRS: [string, string][] = [
  ['--resume-text-primary', '--sw-ink'],
  ['--resume-text-secondary', '--sw-ink-soft'],
  ['--resume-text-tertiary', '--sw-steel'],
  ['--resume-text-body', '--sw-ink'],
  ['--resume-border-primary', '--sw-field'],
  ['--resume-border-secondary', '--sw-line'],
  ['--resume-border-tertiary', '--sw-panel'],
  ['--resume-accent-bg', '--sw-paper'],
  ['--resume-accent-primary', '--sw-primary'],
  ['--resume-accent-light', '--sw-info-tint'],
];

describe('the colours of a resume', () => {
  const app = read('app/(default)/css/globals.css');
  const resume = read('components/resume/styles/_tokens.css');

  it.each(PAIRS)("%s is the app's %s", (resumeToken, appToken) => {
    // The resume used to carry the grey scale and the blue of the project this was forked from.
    expect(value(resume, resumeToken)).toBe(value(app, appToken));
  });

  it('has one accent, the same blue as every action in the app', () => {
    expect(RESUME_ACCENT.primary.toLowerCase()).toBe(value(app, '--sw-primary'));
    expect(RESUME_ACCENT.light.toLowerCase()).toBe(value(app, '--sw-info-tint'));
    for (const colour of Object.values(ACCENT_COLOR_MAP)) {
      expect(colour).toEqual(RESUME_ACCENT);
    }
  });
});
