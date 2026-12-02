'use client';

import { useParams } from 'next/navigation';
import { ApplicationView } from '@/components/application/application-view';

export default function ApplicationPage() {
  const { id } = useParams<{ id: string }>();
  return <ApplicationView key={id} applicationId={id} />;
}
