import * as React from 'react';
import { cn } from '@/lib/utils';

/**
 * A read-only view of a Markdown document, built as React elements: no HTML from the
 * document is ever inserted, so a master CV or a posting can hold anything safely.
 * It covers what such documents use: headings, paragraphs (line breaks kept), lists with
 * one level of nesting, tables, quotes, rules, bold, italic, code and links.
 */

export type MarkdownBlock =
  | { kind: 'heading'; level: number; text: string }
  | { kind: 'paragraph'; text: string }
  | { kind: 'list'; ordered: boolean; items: { text: string; depth: number }[] }
  | { kind: 'quote'; text: string }
  | { kind: 'table'; header: string[]; rows: string[][] }
  | { kind: 'rule' };

const HEADING = /^(#{1,6})\s+(.*?)\s*#*\s*$/;
const RULE = /^\s*(?:-{3,}|\*{3,}|_{3,})\s*$/;
const LIST_ITEM = /^(\s*)(?:([-*+])|(\d+)[.)])\s+(.*)$/;
const TABLE_DIVIDER = /^\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)*\|?\s*$/;
const COMMENT = /<!--[\s\S]*?-->/g;

const cells = (line: string): string[] =>
  line
    .trim()
    .replace(/^\|/, '')
    .replace(/\|$/, '')
    .split('|')
    .map((cell) => cell.trim());

/** Split a Markdown document into blocks. Exported for tests. */
export function parseMarkdown(source: string): MarkdownBlock[] {
  const lines = source.replace(COMMENT, '').replace(/\r\n?/g, '\n').split('\n');
  const blocks: MarkdownBlock[] = [];
  let paragraph: string[] = [];
  const flush = () => {
    if (paragraph.length > 0) blocks.push({ kind: 'paragraph', text: paragraph.join('\n') });
    paragraph = [];
  };

  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index];
    if (!line.trim()) {
      flush();
      continue;
    }
    const heading = HEADING.exec(line);
    if (heading) {
      flush();
      blocks.push({ kind: 'heading', level: heading[1].length, text: heading[2] });
      continue;
    }
    if (RULE.test(line)) {
      flush();
      blocks.push({ kind: 'rule' });
      continue;
    }
    if (line.trimStart().startsWith('>')) {
      flush();
      const quoted: string[] = [];
      while (index < lines.length && lines[index].trimStart().startsWith('>')) {
        quoted.push(lines[index].trimStart().replace(/^>\s?/, ''));
        index += 1;
      }
      index -= 1;
      blocks.push({ kind: 'quote', text: quoted.join('\n').trim() });
      continue;
    }
    if (line.trimStart().startsWith('|') && TABLE_DIVIDER.test(lines[index + 1] ?? '')) {
      flush();
      const header = cells(line);
      const rows: string[][] = [];
      index += 2;
      while (index < lines.length && lines[index].trimStart().startsWith('|')) {
        rows.push(cells(lines[index]));
        index += 1;
      }
      index -= 1;
      blocks.push({ kind: 'table', header, rows });
      continue;
    }
    const first = LIST_ITEM.exec(line);
    if (first) {
      flush();
      const items: { text: string; depth: number }[] = [];
      const ordered = first[3] !== undefined;
      while (index < lines.length) {
        const item = LIST_ITEM.exec(lines[index]);
        if (item) {
          items.push({ text: item[4], depth: item[1].length >= 2 ? 1 : 0 });
        } else if (lines[index].trim() && /^\s+/.test(lines[index]) && items.length > 0) {
          // An indented line continues the item above it.
          items[items.length - 1].text += `\n${lines[index].trim()}`;
        } else {
          break;
        }
        index += 1;
      }
      index -= 1;
      blocks.push({ kind: 'list', ordered, items });
      continue;
    }
    paragraph.push(line.trim());
  }
  flush();
  return blocks;
}

/** A list line a converter left with its bullet glyph instead of a Markdown marker. */
const BULLET_GLYPH = /^\s*[\u2022\u25e6\u25aa\u2023\u00b7\u2013\u2014]\s/;
const SENTENCE_END = /[.!?:;]["'\u201d\u2019)\]]?$/;
const CONTINUES = /^[\p{Ll}\p{N}(]/u;
const HYPHENATED = /[\p{L}\p{N}]-$/u;
/** Shorter lines than this are never taken for lines a page width cut. */
const MIN_WRAP_WIDTH = 50;
/** How many lines must end at about the same width before the document counts as cut. */
const MIN_WRAPPED_LINES = 6;

/** Running text: not a heading, list item, table row, quote or rule. */
const isProse = (line: string | undefined): line is string =>
  line !== undefined &&
  Boolean(line.trim()) &&
  !HEADING.test(line) &&
  !RULE.test(line) &&
  !LIST_ITEM.test(line) &&
  !BULLET_GLYPH.test(line) &&
  !/^\s*[|>]/.test(line);

/**
 * Join the lines a fixed page width cut in two. A document converted from a PDF keeps the
 * PDF's line ends, so on a page of another width every such line wraps a second time and
 * leaves one or two words on a line of their own.
 *
 * A line is joined to the next only when all of this holds: many lines of the document end
 * at about its width, it does not end a sentence, and the next line reads on from it (it
 * starts in lower case or with a number, or this line ends with a comma). Every other line
 * break is kept as written, and a document with no such lines comes back unchanged.
 */
export function unwrapHardWraps(source: string): string {
  // Comments are never shown, and the app's own markers are all one width: they would
  // pass for the page width.
  const lines = source.replace(COMMENT, '').replace(/\r\n?/g, '\n').split('\n');
  const width = (line: string) => line.trim().replace(/\s+/g, ' ').length;
  // Only a line with running text after it can have been cut.
  const followed = lines.map((line, index) => isProse(line) && isProse(lines[index + 1]));
  const widths = lines
    .filter((_, index) => followed[index])
    .map(width)
    .filter((size) => size >= MIN_WRAP_WIDTH)
    .sort((a, b) => a - b);

  // The page width shows as the narrow band of widths that holds the most lines.
  let band = { count: 0, low: 0, high: 0 };
  for (let start = 0, end = 0; start < widths.length; start += 1) {
    while (end + 1 < widths.length && widths[end + 1] <= widths[start] * 1.25) end += 1;
    const count = end - start + 1;
    if (count > band.count) band = { count, low: widths[start], high: widths[end] };
  }
  if (band.count < MIN_WRAPPED_LINES) return source;

  const out: string[] = [];
  let glue: string | null = null;
  lines.forEach((line, index) => {
    if (glue === null) out.push(line);
    else out[out.length - 1] += glue + line.trim();
    glue = null;
    if (!followed[index]) return;
    const text = line.trim();
    const size = width(line);
    if (size < band.low * 0.95 || size > band.high * 1.05 || SENTENCE_END.test(text)) return;
    const next = lines[index + 1].trim();
    if (!text.endsWith(',') && !CONTINUES.test(next)) return;
    // "on-" then "call" is one word, and so is "30-" then "second"; anything else gets
    // its space back.
    glue = HYPHENATED.test(text) && /^\p{Ll}/u.test(next) ? '' : ' ';
  });
  return out.join('\n');
}

const INLINE =
  /(\*\*[^*]+?\*\*|`[^`]+`|\[[^\]]+\]\((?:https?:\/\/|mailto:)[^)\s]+\)|\*[^*\s][^*]*?\*|https?:\/\/[^\s)<>]+[^\s)<>.,;:])/g;
const LINK = /^\[([^\]]+)\]\(([^)\s]+)\)$/;
const LINK_CLASS =
  'text-primary underline underline-offset-2 break-words focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary';

/** Bold, italic, code and links inside one run of text. */
function inline(text: string, depth = 0): React.ReactNode[] {
  return text.split(INLINE).map((part, index) => {
    if (!part) return null;
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return (
        <strong key={index} className="font-semibold text-ink">
          {depth < 2 ? inline(part.slice(2, -2), depth + 1) : part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return (
        <code key={index} className="rounded-md bg-panel px-1 font-mono text-xs text-ink">
          {part.slice(1, -1)}
        </code>
      );
    }
    const link = LINK.exec(part);
    if (link) {
      return (
        <a
          key={index}
          href={link[2]}
          target="_blank"
          rel="noopener noreferrer"
          className={LINK_CLASS}
        >
          {link[1]}
        </a>
      );
    }
    if (/^https?:\/\//.test(part)) {
      return (
        <a key={index} href={part} target="_blank" rel="noopener noreferrer" className={LINK_CLASS}>
          {part}
        </a>
      );
    }
    if (part.startsWith('*') && part.endsWith('*') && part.length > 2) {
      return (
        <em key={index}>{depth < 2 ? inline(part.slice(1, -1), depth + 1) : part.slice(1, -1)}</em>
      );
    }
    return <React.Fragment key={index}>{part}</React.Fragment>;
  });
}

const HEADING_CLASS: Record<number, string> = {
  1: 'font-serif text-2xl font-semibold leading-tight text-ink',
  2: 'mt-8 border-b border-ink pb-2 font-serif text-xl font-semibold leading-tight text-ink first:mt-0',
  3: 'mt-6 font-sans text-base font-semibold text-ink',
};

function Block({ block }: { block: MarkdownBlock }) {
  switch (block.kind) {
    case 'heading': {
      // The page owns h1 and h2; a document's headings start one level below.
      const Tag = block.level === 1 ? 'h3' : block.level === 2 ? 'h4' : 'h5';
      return (
        <Tag
          className={HEADING_CLASS[block.level] ?? 'mt-4 font-sans text-sm font-semibold text-ink'}
        >
          {inline(block.text)}
        </Tag>
      );
    }
    case 'paragraph':
      return <p className="whitespace-pre-line text-sm text-ink-soft">{inline(block.text)}</p>;
    case 'quote':
      return (
        <blockquote className="whitespace-pre-line border-l border-field pl-4 text-sm text-ink-soft">
          {inline(block.text)}
        </blockquote>
      );
    case 'rule':
      return <hr className="border-ink" />;
    case 'list': {
      const Tag = block.ordered ? 'ol' : 'ul';
      return (
        <Tag
          className={cn(
            'space-y-1 pl-6 text-sm text-ink-soft',
            block.ordered ? 'list-decimal' : 'list-disc'
          )}
        >
          {block.items.map((item, index) => (
            <li key={index} className={cn('whitespace-pre-line', item.depth > 0 && 'ml-6')}>
              {inline(item.text)}
            </li>
          ))}
        </Tag>
      );
    }
    case 'table':
      return (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-sm text-ink-soft">
            {block.header.some(Boolean) && (
              <thead>
                <tr>
                  {block.header.map((cell, index) => (
                    <th
                      key={index}
                      scope="col"
                      className="border border-ink bg-paper px-3 py-2 font-semibold text-ink"
                    >
                      {inline(cell)}
                    </th>
                  ))}
                </tr>
              </thead>
            )}
            <tbody>
              {block.rows.map((row, rowIndex) => (
                <tr key={rowIndex}>
                  {row.map((cell, index) => (
                    <td key={index} className="border border-ink px-3 py-2 align-top">
                      {inline(cell)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
  }
}

export function MarkdownView({ source, className }: { source: string; className?: string }) {
  const blocks = React.useMemo(() => parseMarkdown(source), [source]);
  return (
    <div className={cn('space-y-3', className)}>
      {blocks.map((block, index) => (
        <Block key={index} block={block} />
      ))}
    </div>
  );
}
