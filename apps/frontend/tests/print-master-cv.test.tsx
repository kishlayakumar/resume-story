import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';

import PrintMasterCvPage from '@/app/print/master/page';

const respond = (body: unknown, ok = true, status = 200) =>
  vi.fn().mockResolvedValue({ ok, status, json: async () => body });

describe('print master CV page', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('sets the document plainly inside the element the PDF renderer waits for', async () => {
    const fetchMock = respond({ content: '# Ada Lovelace\n\nRan the platform team of 9.' });
    vi.stubGlobal('fetch', fetchMock);

    const { container } = render(await PrintMasterCvPage());

    const page = container.querySelector('.master-cv-print');
    expect(page).not.toBeNull();
    expect(screen.getByRole('heading', { name: 'Ada Lovelace' })).toBeInTheDocument();
    expect(screen.getByText('Ran the platform team of 9.')).toBeInTheDocument();
    expect(container.querySelector('[data-print-error]')).toBeNull();
    expect(String(fetchMock.mock.calls[0][0])).toMatch(/\/profile\/master$/);
  });

  it('renders the error marker when there is no master CV', async () => {
    vi.stubGlobal('fetch', respond({}, false, 404));

    const { container } = render(await PrintMasterCvPage());

    expect(container.querySelector('.master-cv-print')).toBeNull();
    expect(container.querySelector('[data-print-error]')?.textContent?.trim()).not.toBe('');
  });

  it('renders the error marker when the master CV has no document', async () => {
    vi.stubGlobal('fetch', respond({ content: '  ' }));

    const { container } = render(await PrintMasterCvPage());

    expect(container.querySelector('.master-cv-print')).toBeNull();
    expect(container.querySelector('[data-print-error]')).not.toBeNull();
  });
});
