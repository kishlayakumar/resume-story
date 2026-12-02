/**
 * Master CV print page: the document set plainly, for the PDF the user downloads.
 *
 * It has no resume design. The page margins come from the PDF renderer, so they
 * repeat on every page and nothing here sets a width or a padding.
 */

import { MarkdownView, unwrapHardWraps } from '@/components/common/markdown-view';
import { API_BASE } from '@/lib/api/client';

async function fetchMasterDocument(): Promise<string> {
  const res = await fetch(`${API_BASE}/profile/master`, { cache: 'no-store' });
  if (!res.ok) {
    throw new Error(`Failed to load the master CV (status ${res.status}).`);
  }
  const payload = (await res.json()) as { content?: string };
  if (!payload.content?.trim()) {
    throw new Error('The master CV has no document.');
  }
  return payload.content;
}

export default async function PrintMasterCvPage() {
  let content: string;
  try {
    content = await fetchMasterDocument();
  } catch (error) {
    // Marker the PDF renderer waits for, so a load failure fails fast.
    console.error('Failed to load the master CV:', {
      error: error instanceof Error ? error.message : 'Unknown error',
    });
    return <div data-print-error="master-cv-unavailable">Master CV unavailable</div>;
  }

  return (
    // The interface face is set here: print pages sit outside the layout that sets it.
    // A heading stays with the text under it; a list item or a table row is not cut in two.
    <div className="master-cv-print bg-white font-sans [&_h3]:break-after-avoid [&_h4]:break-after-avoid [&_h5]:break-after-avoid [&_li]:break-inside-avoid [&_tr]:break-inside-avoid">
      {/* A document that came from a PDF keeps that PDF's line ends: join them for this page. */}
      <MarkdownView source={unwrapHardWraps(content)} />
    </div>
  );
}
