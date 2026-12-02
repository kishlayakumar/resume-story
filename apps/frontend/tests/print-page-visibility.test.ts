import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

const ROOT = join(__dirname, '..');
const PRINT_DIR = join(ROOT, 'app', 'print');
const CSS = readFileSync(join(ROOT, 'app', '(default)', 'css', 'globals.css'), 'utf8');

/** Every `page.tsx` under `app/print`. */
function printPages(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) return printPages(path);
    return entry.name === 'page.tsx' ? [path] : [];
  });
}

/** The selectors of the print rule that makes elements visible again. */
function visibleInPrint(): string[] {
  const print = CSS.slice(CSS.indexOf('@media print'));
  const rule = /([^{}]+)\{\s*visibility:\s*visible\s*!important;\s*\}/.exec(print);
  if (!rule) throw new Error('The print stylesheet has no rule that makes a page visible.');
  return rule[1]
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .split(',')
    .map((selector) => selector.trim())
    .filter(Boolean);
}

describe('print pages', () => {
  // The print stylesheet hides everything, then shows the roots it lists. A print page
  // whose root is not listed renders as blank pages in the PDF, with no error anywhere.
  it('have their root made visible by the print stylesheet', () => {
    const visible = visibleInPrint();
    const pages = printPages(PRINT_DIR);
    expect(pages.length).toBeGreaterThanOrEqual(3);

    for (const page of pages) {
      const root = /className="([a-z-]+-print)[ "]/.exec(readFileSync(page, 'utf8'))?.[1];
      expect(root, `${page} has no "-print" root class`).toBeTruthy();
      expect(visible, `.${root} is hidden when ${page} prints`).toContain(`.${root}`);
      expect(visible, `the content of .${root} is hidden when it prints`).toContain(`.${root} *`);
    }
  });
});
