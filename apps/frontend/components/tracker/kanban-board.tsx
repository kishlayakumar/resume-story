'use client';

import React, { useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { createPortal } from 'react-dom';
import {
  DndContext,
  DragEndEvent,
  DragOverlay,
  DragStartEvent,
  PointerSensor,
  KeyboardSensor,
  closestCorners,
  useSensor,
  useSensors,
} from '@dnd-kit/core';
import { sortableKeyboardCoordinates } from '@dnd-kit/sortable';
import { useReducedMotion } from 'motion/react';
import { Plus, Gear, SpinnerGap, CaretLeft, CaretRight } from '@phosphor-icons/react';
import { Button, buttonClass } from '@/components/ui/button';
import { Alert } from '@/components/ui/alert';
import { EmptyState } from '@/components/ui/empty-state';
import { useOptionalStatusCache } from '@/lib/context/status-cache';
import { useTranslations } from '@/lib/i18n';
import {
  listApplications,
  updateApplication,
  bulkUpdateStatus,
  bulkDeleteApplications,
  APPLICATION_STATUS_ORDER,
  type Application,
  type ApplicationColumns,
  type ApplicationStatus,
} from '@/lib/api/tracker';
import { ApplicationCardPreview } from './application-card';
import { KanbanColumn } from './kanban-column';
import { BulkActionBar } from './bulk-action-bar';
import { CardDetailModal } from './card-detail-modal';
import { ManualAddApplicationDialog } from './manual-add-application-dialog';
import { planMove } from './reorder';
import { ManageColumnsDialog } from './manage-columns-dialog';
import {
  readHiddenStatuses,
  toggleHiddenStatus,
  writeHiddenStatuses,
} from '@/lib/utils/tracker-column-visibility';
import { SectionNav } from '@/components/common/section-nav';

/**
 * While a card is dragged the board scrolls sideways only when the pointer is close to
 * its left or right edge (8% of its width), so aiming at a column in the middle never
 * moves the board from under the pointer.
 */
export const BOARD_AUTO_SCROLL = { threshold: { x: 0.08, y: 0.15 } } as const;

function emptyColumns(): ApplicationColumns {
  return APPLICATION_STATUS_ORDER.reduce((acc, status) => {
    acc[status] = [];
    return acc;
  }, {} as ApplicationColumns);
}

export function KanbanBoard() {
  const { t } = useTranslations();
  const agentMode = Boolean(useOptionalStatusCache()?.status?.agent_mode);
  const reducedMotion = useReducedMotion();
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 4 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates })
  );

  const [columns, setColumns] = useState<ApplicationColumns>(emptyColumns);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [openCardId, setOpenCardId] = useState<string | null>(null);
  // The card being dragged; its copy is drawn above the board until it is dropped.
  const [draggedId, setDraggedId] = useState<string | null>(null);
  const [manualAddOpen, setManualAddOpen] = useState(false);
  const [manageOpen, setManageOpen] = useState(false);
  const [hiddenStatuses, setHiddenStatuses] = useState<Set<ApplicationStatus>>(() =>
    readHiddenStatuses()
  );

  // Persist on an actual change only — an effect keyed on the state would also
  // write the just-read value straight back on mount.
  const handleToggleStatus = (status: ApplicationStatus) => {
    const next = toggleHiddenStatus(hiddenStatuses, status);
    // Refused (last visible stage): identical instance, nothing to store.
    if (next === hiddenStatuses) return;
    setHiddenStatuses(next);
    writeHiddenStatuses(next);
  };

  // Horizontal-scroll affordance: the seven stages overflow the canvas, so we
  // track whether more columns sit off-screen and surface controls + a stage
  // rail so no section is ever silently lost beyond the edge.
  const scrollRef = useRef<HTMLDivElement>(null);
  const [canScrollLeft, setCanScrollLeft] = useState(false);
  const [canScrollRight, setCanScrollRight] = useState(false);

  const load = async () => {
    try {
      const data = await listApplications();
      // Ensure all seven keys exist even if the server omits an empty one.
      setColumns({ ...emptyColumns(), ...data.columns });
      setError(null);
    } catch {
      setError(t('tracker.errors.loadFailed'));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const allCards: Application[] = useMemo(
    () => APPLICATION_STATUS_ORDER.flatMap((status) => columns[status]),
    [columns]
  );

  const visibleStatuses = useMemo(
    () => APPLICATION_STATUS_ORDER.filter((status) => !hiddenStatuses.has(status)),
    [hiddenStatuses]
  );

  // Master resume ids that back more than one card → "shared resume" badge.
  const sharedResumeIds = useMemo(() => {
    const counts = new Map<string, number>();
    for (const card of allCards) {
      if (card.master_resume_id) {
        counts.set(card.master_resume_id, (counts.get(card.master_resume_id) ?? 0) + 1);
      }
    }
    // With a single master CV every card shares it, and a mark on every card says nothing.
    if (counts.size < 2) return new Set<string>();
    return new Set([...counts.entries()].filter(([, n]) => n > 1).map(([id]) => id));
  }, [allCards]);

  const isEmpty = allCards.length === 0;
  const draggedCard = draggedId
    ? (allCards.find((card) => card.application_id === draggedId) ?? null)
    : null;

  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    // Board width is driven by the seven fixed-width columns, so we only need to
    // (re)attach when the board appears — not on every card-list change.
    const sync = () => {
      setCanScrollLeft(el.scrollLeft > 4);
      setCanScrollRight(Math.ceil(el.scrollLeft + el.clientWidth) < el.scrollWidth - 4);
    };
    sync();
    el.addEventListener('scroll', sync, { passive: true });
    window.addEventListener('resize', sync);
    return () => {
      el.removeEventListener('scroll', sync);
      window.removeEventListener('resize', sync);
    };
  }, [loading, isEmpty]);

  const scrollByColumn = (direction: 1 | -1) => {
    scrollRef.current?.scrollBy({
      left: direction * 320,
      behavior: reducedMotion ? 'auto' : 'smooth',
    });
  };

  const scrollToColumn = (status: ApplicationStatus) => {
    scrollRef.current?.querySelector<HTMLElement>(`[data-column="${status}"]`)?.scrollIntoView({
      behavior: reducedMotion ? 'auto' : 'smooth',
      inline: 'center',
      block: 'nearest',
    });
  };

  const handleDragStart = (event: DragStartEvent) => setDraggedId(String(event.active.id));

  const handleDragEnd = (event: DragEndEvent) => {
    setDraggedId(null);
    const { active, over } = event;
    if (!over) return;
    const plan = planMove(columns, String(active.id), String(over.id));
    if (!plan) return;

    // Optimistic update. If the server rejects the move we re-load authoritative
    // state from the server rather than reverting to a captured snapshot, which
    // could be stale if another move/refresh landed in the meantime.
    setColumns(plan.next);
    updateApplication(String(active.id), { status: plan.status, position: plan.position }).catch(
      async () => {
        // Re-sync authoritative state, THEN show a generic failure message:
        // load() clears the error on success, so set it afterwards to keep it
        // visible. Never echo raw backend error text (it could leak secrets).
        await load();
        setError(t('tracker.errors.moveFailed'));
      }
    );
  };

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) => {
      const nextSet = new Set(prev);
      if (nextSet.has(id)) nextSet.delete(id);
      else nextSet.add(id);
      return nextSet;
    });
  };

  const clearSelection = () => setSelectedIds(new Set());

  const handleBulkMove = async (status: ApplicationStatus) => {
    const ids = [...selectedIds];
    if (ids.length === 0) return;
    try {
      await bulkUpdateStatus(ids, status);
      clearSelection();
      await load();
    } catch {
      setError(t('tracker.errors.moveFailed'));
    }
  };

  const handleBulkDelete = async () => {
    const ids = [...selectedIds];
    if (ids.length === 0) return;
    try {
      await bulkDeleteApplications(ids);
      clearSelection();
      await load();
    } catch {
      setError(t('tracker.errors.deleteFailed'));
    }
  };

  const showScrollControls = !isEmpty && (canScrollLeft || canScrollRight);

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {/* Header — a compact single-row toolbar (not the default PageHeader):
          this is a full-height working view, so the band stays short and the
          board keeps the height. Wraps onto more rows on narrow screens. */}
      <header className="shrink-0 border-b border-ink px-4 pb-4 pt-6 md:px-12">
        {/* The same five places as every other page; the board is one of them. */}
        <SectionNav current="board" />
        <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
          {/* min-w keeps the title readable: with a 0 basis the actions would
            never wrap and would squeeze the title to nothing. */}
          <div className="flex min-w-[14rem] flex-1 flex-wrap items-baseline gap-x-3 gap-y-1">
            <h1 className="font-serif text-2xl font-semibold leading-tight tracking-tight text-ink md:text-3xl">
              {t('tracker.title')}
            </h1>
            <p className="font-sans text-sm text-steel">{t('tracker.subtitle')}</p>
          </div>
          <div className="ml-auto flex flex-wrap items-center gap-3">
            <Button type="button" variant="outline" size="sm" onClick={() => setManageOpen(true)}>
              <Gear aria-hidden="true" />
              {t('tracker.manage')}
            </Button>
            {showScrollControls && (
              <div className="flex items-center gap-3">
                <Button
                  type="button"
                  variant="outline"
                  size="icon-sm"
                  aria-label={t('tracker.scroll.prev')}
                  onClick={() => scrollByColumn(-1)}
                  disabled={!canScrollLeft}
                >
                  <CaretLeft aria-hidden="true" />
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="icon-sm"
                  aria-label={t('tracker.scroll.next')}
                  onClick={() => scrollByColumn(1)}
                  disabled={!canScrollRight}
                >
                  <CaretRight aria-hidden="true" />
                </Button>
              </div>
            )}
            {agentMode ? (
              // One way to start an application: the page that takes the posting and the
              // country and hands it to the agent. The form below is for an install that
              // runs its own model.
              <Link href="/apply" className={buttonClass({ size: 'sm' })}>
                <Plus aria-hidden="true" />
                {t('apply.title')}
              </Link>
            ) : (
              <Button type="button" size="sm" onClick={() => setManualAddOpen(true)}>
                <Plus aria-hidden="true" />
                {t('tracker.addApplication')}
              </Button>
            )}
          </div>
        </div>
      </header>

      {error && (
        <div className="shrink-0 border-b border-ink px-6 py-3 md:px-8">
          <Alert tone="error">{error}</Alert>
        </div>
      )}

      {selectedIds.size > 0 && (
        <div className="shrink-0 border-b border-ink px-6 py-3 md:px-8">
          <BulkActionBar
            selectedCount={selectedIds.size}
            onMove={handleBulkMove}
            onDelete={handleBulkDelete}
            onClear={clearSelection}
          />
        </div>
      )}

      {/* Board — flexes to fill the remaining canvas height; columns scroll
          horizontally as a group and vertically within each stage. */}
      <div className="flex min-h-0 flex-1 flex-col">
        {loading ? (
          <div role="status" className="flex flex-1 items-center justify-center">
            <SpinnerGap aria-hidden="true" className="size-6 animate-spin text-steel" />
            <span className="sr-only">{t('common.loading')}</span>
          </div>
        ) : isEmpty ? (
          <EmptyState
            title={t('tracker.empty.title')}
            description={t('tracker.empty.description')}
            className="p-6 md:p-8"
          />
        ) : (
          <DndContext
            sensors={sensors}
            collisionDetection={closestCorners}
            autoScroll={BOARD_AUTO_SCROLL}
            onDragStart={handleDragStart}
            onDragEnd={handleDragEnd}
            onDragCancel={() => setDraggedId(null)}
          >
            <div ref={scrollRef} className="flex min-h-0 flex-1 overflow-x-auto">
              {visibleStatuses.map((status, index) => (
                <div
                  key={status}
                  data-column={status}
                  className={`flex ${
                    index < visibleStatuses.length - 1 ? 'border-r border-ink' : ''
                  }`}
                >
                  <KanbanColumn
                    status={status}
                    applications={columns[status]}
                    selectedIds={selectedIds}
                    sharedResumeIds={sharedResumeIds}
                    onToggleSelect={toggleSelect}
                    onOpen={setOpenCardId}
                  />
                </div>
              ))}
            </div>
            {/* The dragged card is drawn on the page, not inside its column, so a column's
                edge cannot cut it off. No drop animation: on a drop the card is already in
                its new column, so flying back to the old place would be wrong. */}
            {createPortal(
              <DragOverlay dropAnimation={null}>
                {draggedCard ? <ApplicationCardPreview application={draggedCard} /> : null}
              </DragOverlay>,
              document.body
            )}
          </DndContext>
        )}
      </div>

      {/* Stage rail — an always-visible map of every stage (with counts) so
          off-screen sections are never lost; click a stage to jump to it. */}
      {!isEmpty && (
        <div className="flex shrink-0 items-center gap-3 overflow-x-auto border-t border-ink bg-paper px-6 py-2 md:px-8">
          {canScrollRight && (
            <span className="flex shrink-0 items-center gap-1 font-mono text-xs font-bold text-primary">
              {t('tracker.scroll.hint')}
              <CaretRight aria-hidden="true" className="size-4" />
            </span>
          )}
          <div className="flex items-center gap-2">
            {visibleStatuses.map((status) => (
              <button
                key={status}
                type="button"
                onClick={() => scrollToColumn(status)}
                className={buttonClass({ variant: 'outline', size: 'sm', className: 'shrink-0' })}
              >
                {t(`tracker.columns.${status}`)}
                <span className="text-ink-soft tabular-nums">{columns[status].length}</span>
              </button>
            ))}
          </div>
        </div>
      )}

      <CardDetailModal
        applicationId={openCardId}
        open={openCardId !== null}
        onOpenChange={(open) => {
          if (!open) setOpenCardId(null);
        }}
        onUpdated={load}
      />

      <ManualAddApplicationDialog
        open={manualAddOpen}
        onOpenChange={setManualAddOpen}
        onCreated={load}
      />

      <ManageColumnsDialog
        open={manageOpen}
        onOpenChange={setManageOpen}
        hiddenStatuses={hiddenStatuses}
        onToggle={handleToggleStatus}
      />
    </div>
  );
}
