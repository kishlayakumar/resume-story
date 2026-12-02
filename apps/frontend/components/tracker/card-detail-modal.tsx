'use client';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { SpinnerGap, PencilSimple } from '@phosphor-icons/react';
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from '@/components/ui/dialog';
import { ReplyBox } from '@/components/application/reply-box';
import { Button, buttonClass } from '@/components/ui/button';
import { Textarea } from '@/components/ui/textarea';
import { Label } from '@/components/ui/label';
import { Alert } from '@/components/ui/alert';
import { FollowUpPanel } from '@/components/tracker/follow-up-panel';
import { useTranslations } from '@/lib/i18n';
import { formatDate } from '@/lib/format-date';
import {
  APPLICATION_STATUS_ORDER,
  getApplicationDetail,
  updateApplication,
  type ApplicationDetail,
  type ApplicationStatus,
} from '@/lib/api/tracker';

const SELECT =
  'h-10 rounded-md border border-field bg-white px-3 text-sm text-ink focus-visible:outline-none focus-visible:border-primary focus-visible:ring-1 focus-visible:ring-primary disabled:opacity-50';

interface CardDetailModalProps {
  applicationId: string | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onUpdated: () => void;
}

export function CardDetailModal({
  applicationId,
  open,
  onOpenChange,
  onUpdated,
}: CardDetailModalProps) {
  const { t, locale } = useTranslations();
  const router = useRouter();
  const [detail, setDetail] = useState<ApplicationDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [notes, setNotes] = useState('');
  const [savingNotes, setSavingNotes] = useState(false);
  const [notesError, setNotesError] = useState<string | null>(null);

  // Bumped after a pasted reply so the card shown here reloads in its new column.
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    if (!open || !applicationId) {
      setDetail(null);
      return;
    }
    let cancelled = false;
    // A reload after a reply keeps the card on screen instead of flashing the spinner.
    if (reloadKey === 0) setLoading(true);
    getApplicationDetail(applicationId)
      .then((data) => {
        if (cancelled) return;
        setDetail(data);
        if (reloadKey === 0) setNotes(data.notes ?? '');
        setNotesError(null);
      })
      .catch(() => {
        if (!cancelled) setDetail(null);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, applicationId, reloadKey]);

  useEffect(() => {
    setReloadKey(0);
  }, [applicationId, open]);

  // Keep textarea Enter from bubbling to dialog/global handlers.
  const handleNotesKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter') e.stopPropagation();
  };

  const handleSaveNotes = async () => {
    if (!applicationId) return;
    setSavingNotes(true);
    setNotesError(null);
    try {
      await updateApplication(applicationId, { notes });
      onUpdated();
    } catch {
      // Show a generic message — never echo raw backend error text inline,
      // which could contain sensitive values.
      setNotesError(t('common.error'));
    } finally {
      setSavingNotes(false);
    }
  };

  const [moving, setMoving] = useState(false);
  const [moveError, setMoveError] = useState(false);

  const handleMove = async (status: ApplicationStatus) => {
    if (!applicationId || !detail || status === detail.status || moving) return;
    setMoving(true);
    setMoveError(false);
    try {
      const moved = await updateApplication(applicationId, { status });
      // The dialog may show another card by the time the move finishes.
      setDetail((current) =>
        current?.application_id === moved.application_id ? { ...current, ...moved } : current
      );
      onUpdated();
    } catch {
      setMoveError(true);
    } finally {
      setMoving(false);
    }
  };

  const resumeAvailable = Boolean(detail?.resume);

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent size="lg">
        <DialogHeader>
          <DialogTitle>{detail?.company || t('tracker.card.companyUnknown')}</DialogTitle>
          <DialogDescription>{detail?.role || t('tracker.card.roleUnknown')}</DialogDescription>
        </DialogHeader>

        <DialogBody className="space-y-4">
          {loading ? (
            <div role="status" className="py-8">
              <SpinnerGap aria-hidden="true" className="size-5 animate-spin text-steel" />
              <span className="sr-only">{t('common.loading')}</span>
            </div>
          ) : detail ? (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center gap-3 font-sans text-sm text-ink-soft">
                {/* Moving a card without dragging: pick its stage here. */}
                <label className="flex items-center gap-2 font-medium text-ink">
                  {t('applicationPage.stage')}
                  <select
                    className={SELECT}
                    value={detail.status}
                    disabled={moving}
                    onChange={(e) => void handleMove(e.target.value as ApplicationStatus)}
                  >
                    {APPLICATION_STATUS_ORDER.map((status) => (
                      <option key={status} value={status}>
                        {t(`tracker.columns.${status}`)}
                      </option>
                    ))}
                  </select>
                </label>
                {detail.applied_at && detail.status !== 'saved' && (
                  <span className="tabular-nums">
                    {formatDate(detail.applied_at, locale, { month: 'short', year: 'numeric' })}
                  </span>
                )}
              </div>
              {moveError && <Alert tone="error">{t('tracker.errors.moveFailed')}</Alert>}

              <div className="space-y-1">
                <Label>{t('tracker.modal.jobDescription')}</Label>
                <div className="max-h-48 overflow-y-auto whitespace-pre-wrap border border-ink bg-canvas p-3 text-sm">
                  {detail.job_content || t('tracker.modal.noJobDescription')}
                </div>
              </div>

              <div className="space-y-1">
                <Label htmlFor="card-notes">{t('tracker.modal.notes')}</Label>
                <Textarea
                  id="card-notes"
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  onKeyDown={handleNotesKeyDown}
                  placeholder={t('tracker.modal.notesPlaceholder')}
                  rows={3}
                />
                {notesError && <Alert tone="error">{notesError}</Alert>}
                <div className="flex justify-end">
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={handleSaveNotes}
                    disabled={savingNotes}
                  >
                    {savingNotes ? (
                      <>
                        <SpinnerGap aria-hidden="true" className="animate-spin" />
                        {t('common.saving')}
                      </>
                    ) : (
                      t('tracker.modal.saveNotes')
                    )}
                  </Button>
                </div>
              </div>

              <div className="border-t border-ink pt-4">
                <ReplyBox
                  applicationId={detail.application_id}
                  idPrefix="card-reply"
                  onChanged={() => {
                    setReloadKey((key) => key + 1);
                    onUpdated();
                  }}
                />
              </div>

              {(detail.status === 'applied' || detail.status === 'no_response') && (
                <FollowUpPanel
                  key={detail.application_id}
                  application={detail}
                  onMoved={() => {
                    // The modal may show another card by the time the move finishes.
                    const movedId = detail.application_id;
                    setDetail((current) =>
                      current?.application_id === movedId
                        ? { ...current, status: 'no_response' }
                        : current
                    );
                    onUpdated();
                  }}
                />
              )}

              {!resumeAvailable && (
                <Alert tone="warning">{t('tracker.modal.resumeUnavailable')}</Alert>
              )}
            </div>
          ) : (
            <p className="py-6 font-mono text-sm text-steel">{t('tracker.modal.loadFailed')}</p>
          )}
        </DialogBody>

        <DialogFooter>
          {detail && (
            <Link
              href={`/applications/${detail.application_id}`}
              className={buttonClass({ variant: 'outline' })}
            >
              {t('tracker.modal.openApplication')}
            </Link>
          )}
          <Button
            type="button"
            onClick={() => {
              if (detail?.resume_id) router.push(`/builder?id=${detail.resume_id}`);
            }}
            disabled={!resumeAvailable}
          >
            <PencilSimple aria-hidden="true" />
            {t('tracker.modal.editResume')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
