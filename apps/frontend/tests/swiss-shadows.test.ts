import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';

const css = fs.readFileSync(
  path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../app/(default)/css/globals.css'),
  'utf8'
);
const shadows = Object.fromEntries(
  [...css.matchAll(/--shadow-sw-([a-z]+):\s*([^;]+);/g)].map(([, name, value]) => [
    name,
    value.trim(),
  ])
);
// x y blur spread colour, e.g. "0px 8px 20px -6px rgb(20 28 40 / 0.18)"
const parse = (value: string) => {
  const [x, y, blur, spread, ...colour] = value.split(/\s+/);
  const alpha = Number(colour.join(' ').match(/\/\s*([\d.]+)\)/)?.[1] ?? 1);
  return { x, y: parseFloat(y), blur: parseFloat(blur), spread, colour: colour.join(' '), alpha };
};
// From what sits lowest to what floats highest.
const FLOATING = ['sm', 'default', 'card', 'lg', 'xl'];

describe('elevation tokens', () => {
  it('defines one shadow per role', () => {
    expect(Object.keys(shadows).sort()).toEqual(['card', 'default', 'lg', 'nested', 'sm', 'xl']);
  });

  it('keeps boxes in the page flat: their hairline carries them', () => {
    const { y, blur, alpha } = parse(shadows.nested);
    expect([y, blur, alpha]).toEqual([0, 0, 0]);
  });

  it('casts soft ink shadows straight down from what floats, never a hard sideways offset', () => {
    for (const name of FLOATING) {
      const shadow = parse(shadows[name]);
      expect(shadow.x, name).toBe('0px');
      expect(shadow.blur, name).toBeGreaterThan(0);
      expect(shadow.colour, name).toMatch(/^rgb\(20 28 40 \/ 0\.\d+\)$/);
      expect(shadow.alpha, name).toBeLessThanOrEqual(0.3);
    }
  });

  it('grows the shadow with the height of the layer', () => {
    const offsets = FLOATING.map((name) => parse(shadows[name]).y);
    expect(offsets).toEqual([...offsets].sort((a, b) => a - b));
    expect(new Set(offsets).size).toBe(offsets.length);
  });
});
