'use client';

import { Suspense } from 'react';
import { useSearchParams } from 'next/navigation';
import { AnswersView } from '@/components/answers/answers-view';

function AnswersForCurrentUrl() {
  // ?resume=<id> shows one application's answers; without it, the reusable ones.
  const resumeId = useSearchParams().get('resume');
  return <AnswersView key={resumeId ?? 'reusable'} resumeId={resumeId} />;
}

export default function AnswersPage() {
  return (
    <Suspense fallback={null}>
      <AnswersForCurrentUrl />
    </Suspense>
  );
}
