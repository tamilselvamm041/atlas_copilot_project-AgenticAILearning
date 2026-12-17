import { Profiler, useCallback, useMemo, useRef, useState } from "react";
import { useVirtualizer, type VirtualItem } from "@tanstack/react-virtual";

const ROW_COUNT = 10_000;
const ROW_HEIGHT = 44;
const rows = Array.from({ length: ROW_COUNT }, (_, index) => ({
  id: index + 1,
  message: `Support event ${String(index + 1).padStart(5, "0")}`,
}));

type RenderMeasurement = {
  actualDuration: number;
  baseDuration: number;
};

function VirtualizedEvents() {
  const scrollElementRef = useRef<HTMLDivElement>(null);
  const measureNextCommit = useRef(false);
  const [renderVersion, setRenderVersion] = useState(0);
  const [measurement, setMeasurement] = useState<RenderMeasurement | null>(null);
  const virtualizer = useVirtualizer({
    count: rows.length,
    getScrollElement: () => scrollElementRef.current,
    estimateSize: () => ROW_HEIGHT,
    overscan: 5,
  });
  const virtualItems = virtualizer.getVirtualItems();

  const handleRender = useCallback(
    (
      _id: string,
      _phase: "mount" | "update" | "nested-update",
      actualDuration: number,
      baseDuration: number,
    ) => {
      if (measureNextCommit.current) {
        measureNextCommit.current = false;
        setMeasurement({ actualDuration, baseDuration });
      }
    },
    [],
  );

  function measureRender() {
    measureNextCommit.current = true;
    setRenderVersion((version) => version + 1);
  }

  const renderedRows = useMemo(
    () =>
      virtualItems.map((item: VirtualItem) => {
        const row = rows[item.index];
        return (
          <div
            aria-posinset={item.index + 1}
            aria-setsize={rows.length}
            className="absolute left-0 top-0 flex h-11 w-full items-center border-b border-slate-100 bg-white/80 px-4 text-sm text-ink"
            key={row.id}
            role="listitem"
            style={{ transform: `translateY(${item.start}px)` }}
          >
            <span className="mr-3 w-16 shrink-0 font-mono text-xs text-muted">
              #{row.id}
            </span>
            {row.message}
          </div>
        );
      }),
    [virtualItems, renderVersion],
  );

  return (
    <section className="rounded-card border border-slate-200/80 bg-panel p-5 shadow-card sm:p-7">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 className="text-lg font-bold">Virtualized support events</h2>
          <p className="mt-1 text-sm text-muted">
            The list contains {rows.length.toLocaleString()} rows, while only
            the visible rows and a small overscan are mounted.
          </p>
        </div>
        <button
          className="rounded-xl bg-accent px-4 py-2.5 text-sm font-bold text-white shadow-sm transition hover:bg-indigo-700"
          onClick={measureRender}
          type="button"
        >
          Measure render
        </button>
      </div>
      <p className="mt-3 text-sm text-muted" role="status" aria-live="polite">
        Rendering {virtualItems.length} of {rows.length.toLocaleString()} rows
        {measurement
          ? ` · Last update: ${measurement.actualDuration.toFixed(2)} ms actual, ${measurement.baseDuration.toFixed(2)} ms base`
          : ""}
      </p>
      <Profiler id="virtualized-support-events" onRender={handleRender}>
        <div
          aria-label="10,000 support events"
          className="relative mt-4 h-[28rem] overflow-auto rounded-2xl border border-slate-200/80 bg-white shadow-inner"
          ref={scrollElementRef}
          role="list"
          style={{ contain: "strict" }}
        >
          <div
            style={{
              height: `${virtualizer.getTotalSize()}px`,
              position: "relative",
              width: "100%",
            }}
          >
            {renderedRows}
          </div>
        </div>
      </Profiler>
    </section>
  );
}

export function PerformancePage() {
  return (
    <>
      <header className="rounded-card border border-white/80 bg-white p-6 shadow-card sm:p-8">
        <p className="text-xs font-bold uppercase tracking-[0.16em] text-accent">
          Workspace insights
        </p>
        <h1 className="mt-2 text-3xl font-bold tracking-tight">
          Frontend performance
        </h1>
        <p className="mt-3 max-w-2xl text-sm leading-6 text-muted">
          Explore how the workspace stays responsive with large activity feeds.
          Only visible events are rendered, and the profiler measures an update
          on demand.
        </p>
      </header>
      <VirtualizedEvents />
    </>
  );
}
