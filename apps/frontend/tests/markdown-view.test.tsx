import { describe, expect, it } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import { MarkdownView, parseMarkdown, unwrapHardWraps } from '@/components/common/markdown-view';

describe('parseMarkdown', () => {
  it('splits a document into headings, paragraphs, lists, quotes, tables and rules', () => {
    const blocks = parseMarkdown(
      [
        '# Ada Lovelace',
        '**Working copy.**',
        'Last updated: 3 Mar 2025',
        '',
        '> House rule. Exact prices stay here.',
        '> Resumes say more or less.',
        '',
        '---',
        '',
        '## KEY FIGURES',
        '',
        '| | |',
        '|---|---|',
        '| Parcels | 900 a day |',
        '| Depots | 2 → 4 |',
        '',
        '1. Close the gate',
        '2. Count the vans',
        '',
        '- **Go:** backend',
        '  - Order import job',
        '  continued on the next line',
        '- Java',
      ].join('\n')
    );
    expect(blocks.map((block) => block.kind)).toEqual([
      'heading',
      'paragraph',
      'quote',
      'rule',
      'heading',
      'table',
      'list',
      'list',
    ]);
    // Lines of one paragraph stay separate lines: a CV's header is three facts, not one.
    expect(blocks[1]).toEqual({
      kind: 'paragraph',
      text: '**Working copy.**\nLast updated: 3 Mar 2025',
    });
    expect(blocks[2]).toEqual({
      kind: 'quote',
      text: 'House rule. Exact prices stay here.\nResumes say more or less.',
    });
    expect(blocks[5]).toEqual({
      kind: 'table',
      header: ['', ''],
      rows: [
        ['Parcels', '900 a day'],
        ['Depots', '2 → 4'],
      ],
    });
    expect(blocks[6]).toMatchObject({ kind: 'list', ordered: true });
    expect(blocks[7]).toEqual({
      kind: 'list',
      ordered: false,
      items: [
        { text: '**Go:** backend', depth: 0 },
        { text: 'Order import job\ncontinued on the next line', depth: 1 },
        { text: 'Java', depth: 0 },
      ],
    });
  });

  it('leaves out the markers the app writes beside saved answers', () => {
    const blocks = parseMarkdown('<!-- answer:q1 -->\n**Team size?** *(28 Nov 2026)*\n\n9');
    expect(blocks).toEqual([
      { kind: 'paragraph', text: '**Team size?** *(28 Nov 2026)*' },
      { kind: 'paragraph', text: '9' },
    ]);
  });
});

describe('MarkdownView', () => {
  it('renders the structure a reader expects', () => {
    render(
      <MarkdownView
        source={
          '# Ada\n\n## Numbers\n\n| Metric | Value |\n|---|---|\n| Team | **9** |\n\n- one\n- two'
        }
      />
    );
    // The page owns the top heading levels; the document starts below them.
    expect(screen.getByRole('heading', { level: 3, name: 'Ada' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 4, name: 'Numbers' })).toBeInTheDocument();
    const table = screen.getByRole('table');
    expect(within(table).getByRole('columnheader', { name: 'Metric' })).toBeInTheDocument();
    expect(within(table).getByText('9').tagName).toBe('STRONG');
    expect(screen.getAllByRole('listitem')).toHaveLength(2);
  });

  it('draws no header row for a table whose header cells are empty', () => {
    render(<MarkdownView source={'| | |\n|---|---|\n| Parcels | 900 |'} />);
    expect(screen.queryByRole('columnheader')).toBeNull();
    expect(screen.getByRole('cell', { name: 'Parcels' })).toBeInTheDocument();
  });

  it('formats bold, italic, code and links inside text', () => {
    render(
      <MarkdownView
        source={
          'Built **the booking engine** with `nightly` checks, *not confirmed*. See [the talk](https://example.com/talk) or https://example.com/blog.'
        }
      />
    );
    expect(screen.getByText('the booking engine').tagName).toBe('STRONG');
    expect(screen.getByText('nightly').tagName).toBe('CODE');
    expect(screen.getByText('not confirmed').tagName).toBe('EM');
    const link = screen.getByRole('link', { name: 'the talk' });
    expect(link).toHaveAttribute('href', 'https://example.com/talk');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
    // A bare address is a link too, without the full stop that ends the sentence.
    expect(screen.getByRole('link', { name: 'https://example.com/blog' })).toHaveAttribute(
      'href',
      'https://example.com/blog'
    );
  });

  it('never turns the document into live markup or a script link', () => {
    const { container } = render(
      <MarkdownView
        source={
          '<script>alert(1)</script>\n\n<img src=x onerror=alert(1)>\n\n[click](javascript:alert(1))'
        }
      />
    );
    expect(container.querySelector('script')).toBeNull();
    expect(container.querySelector('img')).toBeNull();
    expect(screen.queryByRole('link')).toBeNull();
    expect(screen.getByText('<script>alert(1)</script>')).toBeInTheDocument();
    expect(screen.getByText('[click](javascript:alert(1))')).toBeInTheDocument();
  });
});

describe('unwrapHardWraps', () => {
  // Seven lines cut at one page width, under a short title line of their own.
  const CUT = [
    'The project nearest to this role',
    'A planning tool for a parcel carrier that reads the order books of three shops and sorts every parcel',
    'by street before the vans load. Each driver gets one list in the morning, in driving order, and the',
    'tool moves a stop to another van when a road is closed or a driver is ill, then tells the depot lead by',
    'text. Loading went from a three-hour job to forty minutes in the first winter of the plan, with check-',
    'in times falling from half an hour to about five minutes for every driver across all the four depots,',
    'Rotterdam included. Returns are booked on the same list, the paper manifests are gone, and no parcel has',
    'been lost since then.',
  ];

  it('joins the lines a page width cut, and keeps a short line on its own', () => {
    const lines = unwrapHardWraps(CUT.join('\n')).split('\n');

    expect(lines).toHaveLength(2);
    expect(lines[0]).toBe('The project nearest to this role');
    // A cut inside a hyphenated word closes up; a comma before a capital still reads on.
    expect(lines[1]).toContain('sorts every parcel by street before the vans load.');
    expect(lines[1]).toContain('with check-in times falling');
    expect(lines[1]).toContain('all the four depots, Rotterdam included.');
    expect(lines[1].endsWith('no parcel has been lost since then.')).toBe(true);
  });

  it('closes up a number cut from its unit at a hyphen', () => {
    const cut = CUT.join('\n').replace('with check-\nin times', 'in a 45-\nminute window, times');
    expect(cut).toContain('45-\nminute');

    expect(unwrapHardWraps(cut)).toContain('in a 45-minute window, times falling');
  });

  it('keeps every word, in order', () => {
    const words = (text: string) => text.replace(/-\n/g, '-').split(/\s+/).filter(Boolean);
    expect(words(unwrapHardWraps(CUT.join('\n')))).toEqual(words(CUT.join('\n')));
  });

  it('leaves a document alone when its lines were not cut at one width', () => {
    const typed = [
      'the hardest part of the year was the move to the new depot, it took far longer than we planned',
      'the best hire was a planner who stayed',
      'and one route I drive myself, every second week',
      '',
      'Analytical Engines',
      'Engineer',
      'London',
    ].join('\n');
    expect(unwrapHardWraps(typed)).toBe(typed);
  });

  it('keeps a break after a sentence end and before a line that starts a new statement', () => {
    const statements = [
      ...CUT,
      '',
      'Shortened the wait at the depot gate for every van on the morning and the evening run in the year.',
      'and this line follows a full stop, so the break above was meant.',
      '',
      'Shortened the wait at the depot gate for every van on the morning and the evening run in one year',
      'Replaced the paper manifests of every driver over six seasons of doubt from the depot leads there',
    ].join('\n');
    const out = unwrapHardWraps(statements);

    expect(out).toContain('in the year.\nand this line follows');
    expect(out).toContain('in one year\nReplaced the paper manifests');
  });

  it('never joins a heading, a list item, a bullet, a quote or a table row', () => {
    const wide = 'x'.repeat(4);
    const structure = [
      ...CUT,
      '',
      `## Role history at the company, written long enough to sit at the page width of this ${wide}`,
      `- a list item that is written long enough to sit right at the page width of the document ${wide}`,
      `\u2022 a bullet left by a converter that is long enough to sit at the page width of this one ${wide}`,
      `> a quote that is written long enough to sit right at the page width of the same document ${wide}`,
      `| a table row | that is written long enough to sit at the page width of the document too ${wide} |`,
      'and a plain line under them',
    ].join('\n');
    const out = unwrapHardWraps(structure).split('\n');

    expect(out.slice(-6)).toEqual(structure.split('\n').slice(-6));
  });

  it('does not take the markers the app writes into the document for the page width', () => {
    // Each answer the app adds sits under a comment of one fixed width.
    const answers = Array.from(
      { length: 20 },
      (_, index) =>
        `<!-- answer:f6f48f23-ed36-4bf4-a015-949bcd07c6${String(index).padStart(2, '0')} -->\n` +
        `**Question ${index}?**\n\nanswer ${index}`
    ).join('\n\n');
    const out = unwrapHardWraps(`${CUT.join('\n')}\n\n${answers}`);

    expect(out.split('\n')[1]).toContain('sorts every parcel by street');
    expect(out).toContain('**Question 19?**\n\nanswer 19');
    expect(out).not.toContain('<!--');
  });

  it('does not let long one-line paragraphs pass for the page width', () => {
    const answers = Array.from(
      { length: 12 },
      (_, index) => `Answer ${index}: ${'a long answer typed on a single line '.repeat(6)}`
    ).join('\n\n');
    const document = `${CUT.join('\n')}\n\n${answers}`;
    const out = unwrapHardWraps(document);

    expect(out.split('\n')[1]).toContain('sorts every parcel by street');
    expect(out.endsWith(answers)).toBe(true);
  });
});
