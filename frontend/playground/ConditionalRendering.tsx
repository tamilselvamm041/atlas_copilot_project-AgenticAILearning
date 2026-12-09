type TicketPanelProps = {
  title: string;
  status: "loading" | "ready" | "error";
  tickets: string[];
  unread: number;
};

function TicketPanel({ title, status, tickets, unread }: TicketPanelProps) {
  console.log(`[TicketPanel] "${title}"`, {
    status,
    ticketCount: tickets.length,
    unread,
  });

  if (status === "loading") {
    console.log(`[TicketPanel] "${title}" returns the loading state`);
    return (
      <div
        className="flex items-center gap-3 rounded-xl bg-slate-50 p-4 text-sm text-muted"
        role="status"
      >
        <span className="size-2 animate-pulse rounded-full bg-accent" />
        Loading tickets...
      </div>
    );
  }

  if (tickets.length === 0) {
    console.log(`[TicketPanel] "${title}" returns the empty state`);
    return (
      <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50 p-4 text-sm text-muted">
        <span className="font-semibold text-ink">No tickets yet.</span>{" "}
        Add a ticket to see it here.
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <ul className="space-y-2">
        {tickets.map((ticket) => (
          <li
            key={ticket}
            className="flex items-center gap-3 rounded-xl bg-slate-50 px-3 py-2.5 text-sm font-medium text-ink"
          >
            <span className="size-2 rounded-full bg-accent" aria-hidden="true" />
            {ticket}
          </li>
        ))}
      </ul>
      {status === "error" && (
        <p
          className="rounded-xl border border-negative/15 bg-negative-soft px-3 py-2.5 text-sm text-negative"
          role="alert"
        >
          <span className="font-bold">Refresh failed.</span> Showing saved
          results.
        </p>
      )}
      {unread > 0 ? (
        <p className="inline-flex items-center gap-2 rounded-full bg-accent-soft px-3 py-1.5 text-xs font-bold text-accent">
          <span className="size-1.5 rounded-full bg-accent" aria-hidden="true" />
          {unread} new
        </p>
      ) : null}
    </div>
  );
}

export function ConditionalRendering() {
  console.log("[ConditionalRendering] rendering examples for each state");

  return (
    <section
      className="rounded-card border border-slate-200/80 bg-panel p-5 shadow-card sm:p-8"
      aria-labelledby="conditional-title"
    >
      <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="mb-2 text-xs font-bold uppercase tracking-[0.16em] text-accent">
            React patterns
          </p>
          <h2
            id="conditional-title"
            className="text-2xl font-bold tracking-tight sm:text-3xl"
          >
            Four states, one component
          </h2>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-muted">
            Early returns handle loading and empty states. The error message
            uses <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs text-ink">&&</code>,
            and the unread count uses a ternary.
          </p>
        </div>
        <span className="w-fit rounded-full bg-accent-soft px-3 py-1.5 text-xs font-bold text-accent">
          map + conditions
        </span>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <article className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm transition hover:-translate-y-0.5 hover:shadow-md">
          <div className="mb-3 flex items-center justify-between gap-3">
            <h3 className="font-semibold">Loading state</h3>
            <span className="rounded-full bg-warning-soft px-2.5 py-1 text-[11px] font-bold uppercase tracking-wide text-warning">
              Loading
            </span>
          </div>
          <TicketPanel title="Loading" status="loading" tickets={[]} unread={0} />
        </article>
        <article className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm transition hover:-translate-y-0.5 hover:shadow-md">
          <div className="mb-3 flex items-center justify-between gap-3">
            <h3 className="font-semibold">Empty state</h3>
            <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[11px] font-bold uppercase tracking-wide text-muted">
              No data
            </span>
          </div>
          <TicketPanel title="Empty" status="ready" tickets={[]} unread={0} />
        </article>
        <article className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm transition hover:-translate-y-0.5 hover:shadow-md">
          <div className="mb-3 flex items-center justify-between gap-3">
            <h3 className="font-semibold">Error with saved results</h3>
            <span className="rounded-full bg-negative-soft px-2.5 py-1 text-[11px] font-bold uppercase tracking-wide text-negative">
              Error
            </span>
          </div>
          <TicketPanel
            title="Saved tickets"
            status="error"
            tickets={["VPN drops", "Printer offline"]}
            unread={2}
          />
        </article>
        <article className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm transition hover:-translate-y-0.5 hover:shadow-md">
          <div className="mb-3 flex items-center justify-between gap-3">
            <h3 className="font-semibold">Ready, no unread tickets</h3>
            <span className="rounded-full bg-positive-soft px-2.5 py-1 text-[11px] font-bold uppercase tracking-wide text-positive">
              Ready
            </span>
          </div>
          <TicketPanel
            title="Current tickets"
            status="ready"
            tickets={["Site down"]}
            unread={0}
          />
        </article>
      </div>
    </section>
  );
}
