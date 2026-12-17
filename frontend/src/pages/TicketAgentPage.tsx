import { useEffect, useState, type FormEvent } from "react";
import {
  getTicketAgentThread,
  resumeTicketAgent,
  startTicketAgent,
  type TicketAgentResponse,
} from "../api/ticketAgent";

const THREAD_STORAGE_KEY = "atlas-ticket-agent-thread-id";

function readSavedThreadId(): string | null {
  return window.localStorage.getItem(THREAD_STORAGE_KEY);
}

export default function TicketAgentPage() {
  const [ticketId, setTicketId] = useState("T-1042");
  const [question, setQuestion] = useState("How much time remains on my ticket?");
  const [threadId, setThreadId] = useState<string | null>(readSavedThreadId);
  const [result, setResult] = useState<TicketAgentResponse | null>(null);
  const [feedback, setFeedback] = useState("");
  const [isLoading, setIsLoading] = useState(Boolean(readSavedThreadId()));
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!threadId) {
      setIsLoading(false);
      return;
    }

    const controller = new AbortController();
    setIsLoading(true);
    setError(null);
    getTicketAgentThread(threadId, controller.signal)
      .then(setResult)
      .catch((requestError: unknown) => {
        if (!controller.signal.aborted) {
          setError(
            requestError instanceof Error
              ? requestError.message
              : "Could not restore the saved ticket review.",
          );
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setIsLoading(false);
        }
      });

    return () => controller.abort();
  }, [threadId]);

  async function handleStart(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setIsSubmitting(true);
    const nextThreadId = crypto.randomUUID();

    try {
      const nextResult = await startTicketAgent({
        thread_id: nextThreadId,
        ticket_id: ticketId.trim(),
        question: question.trim(),
      });
      window.localStorage.setItem(THREAD_STORAGE_KEY, nextThreadId);
      setThreadId(nextThreadId);
      setResult(nextResult);
      setFeedback("");
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : "Could not start the ticket review.",
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handleFeedback(value: string) {
    if (!threadId) {
      setError("There is no active ticket review to resume.");
      return;
    }
    if (!value.trim()) {
      setError("Enter review feedback before submitting.");
      return;
    }

    setError(null);
    setIsSubmitting(true);
    try {
      const nextResult = await resumeTicketAgent(threadId, value.trim());
      setResult(nextResult);
      setFeedback("");
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : "Could not submit review feedback.",
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  function startAnotherReview() {
    window.localStorage.removeItem(THREAD_STORAGE_KEY);
    setThreadId(null);
    setResult(null);
    setFeedback("");
    setError(null);
  }

  const approval = result?.status === "awaiting_approval" ? result.approval : null;
  const isUnknownTicket = approval?.ticket_found === false;

  return (
    <div className="flex flex-col gap-6">
      <header className="rounded-card border border-white/80 bg-gradient-to-br from-white to-accent-soft p-6 shadow-card sm:p-8">
        <p className="text-xs font-bold uppercase tracking-[0.16em] text-accent">
          LangGraph · human in the loop
        </p>
        <h1 className="mt-2 text-3xl font-bold tracking-tight">
          Ticket support review
        </h1>
        <p className="mt-3 max-w-3xl text-sm leading-6 text-muted">
          Look up a ticket, review the drafted response, and approve, reject, or
          provide corrections. The checkpoint is saved so you can refresh and
          continue this review in the browser.
        </p>
      </header>

      <section
        aria-labelledby="ticket-request-title"
        className="rounded-card border border-slate-200/80 bg-panel p-5 shadow-card sm:p-7"
      >
        <div>
          <h2 className="text-xl font-bold" id="ticket-request-title">
            Ask about a ticket
          </h2>
          <p className="mt-1 text-sm text-muted">
            The demo has sample records for T-1042, T-1043, and T-1050. Other
            IDs will pause and request human-provided details.
          </p>
        </div>
        <form className="mt-5 grid gap-4" onSubmit={handleStart}>
          <label className="grid gap-1.5 text-sm font-medium">
            Ticket ID
            <input
              className="rounded-lg border border-slate-300 bg-white px-3 py-2.5 font-normal outline-none focus:border-accent focus:ring-2 focus:ring-accent/20"
              maxLength={64}
              onChange={(event) => setTicketId(event.target.value)}
              placeholder="For example, T-1042"
              required
              value={ticketId}
            />
          </label>
          <label className="grid gap-1.5 text-sm font-medium">
            Your question
            <textarea
              className="min-h-24 rounded-lg border border-slate-300 bg-white px-3 py-2.5 font-normal outline-none focus:border-accent focus:ring-2 focus:ring-accent/20"
              maxLength={1000}
              onChange={(event) => setQuestion(event.target.value)}
              required
              value={question}
            />
          </label>
          <div className="flex flex-wrap items-center gap-3">
            <button
              className="rounded-lg bg-accent px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60"
              disabled={isLoading || isSubmitting || Boolean(approval)}
              type="submit"
            >
              {isSubmitting && !result ? "Looking up..." : "Look up and draft answer"}
            </button>
            {result?.status === "completed" && (
              <button
                className="rounded-lg border border-slate-300 px-4 py-2.5 text-sm font-semibold text-ink hover:bg-slate-50"
                onClick={startAnotherReview}
                type="button"
              >
                Start another review
              </button>
            )}
          </div>
        </form>
      </section>

      {isLoading && (
        <p className="rounded-xl border border-slate-200 bg-white p-4 text-sm text-muted" role="status">
          Restoring the saved ticket review...
        </p>
      )}

      {error && (
        <p className="rounded-xl border border-negative/20 bg-negative-soft p-4 text-sm text-negative" role="alert">
          {error}
        </p>
      )}

      {approval && (
        <section
          aria-labelledby="approval-title"
          className="rounded-card border border-warning/30 bg-panel p-5 shadow-card sm:p-7"
        >
          <p className="text-xs font-bold uppercase tracking-[0.16em] text-warning">
            Human review required · {approval.ticket_id}
          </p>
          <h2 className="mt-2 text-xl font-bold" id="approval-title">
            Review the proposed answer
          </h2>
          <p className="mt-2 text-sm leading-6 text-muted">{approval.instructions}</p>
          {!approval.ticket_found && (
            <p className="mt-3 rounded-lg bg-warning-soft p-3 text-sm text-ink">
              This ticket was not found in the demo data. Enter details you have
              verified; the app will label them as human-provided.
            </p>
          )}
          <div className="mt-4 rounded-xl bg-slate-50 p-4">
            <p className="text-xs font-bold uppercase tracking-wide text-muted">
              Draft response
            </p>
            <p className="mt-2 whitespace-pre-wrap text-sm leading-6 text-ink">
              {approval.draft_answer}
            </p>
          </div>
          <label className="mt-5 grid gap-1.5 text-sm font-medium">
            {isUnknownTicket
              ? "Verified ticket details"
              : "Correction or replacement response (optional)"}
            <textarea
              className="min-h-24 rounded-lg border border-slate-300 bg-white px-3 py-2.5 font-normal outline-none focus:border-accent focus:ring-2 focus:ring-accent/20"
              onChange={(event) => setFeedback(event.target.value)}
              placeholder={
                isUnknownTicket
                  ? "Enter the verified status, priority, and issue summary."
                  : "Enter corrected response text, or approve the draft below."
              }
              value={feedback}
            />
          </label>
          <div className="mt-4 flex flex-wrap gap-3">
            {approval.ticket_found ? (
              <button
                className="rounded-lg bg-positive px-4 py-2.5 text-sm font-semibold text-white hover:brightness-95 disabled:opacity-60"
                disabled={isSubmitting}
                onClick={() => void handleFeedback("approve")}
                type="button"
              >
                Approve and send
              </button>
            ) : (
              <button
                className="rounded-lg bg-accent px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
                disabled={isSubmitting || !feedback.trim()}
                onClick={() => void handleFeedback(feedback)}
                type="button"
              >
                Submit verified details
              </button>
            )}
            {approval.ticket_found && feedback.trim() && (
              <button
                className="rounded-lg border border-accent px-4 py-2.5 text-sm font-semibold text-accent hover:bg-accent-soft disabled:opacity-60"
                disabled={isSubmitting}
                onClick={() => void handleFeedback(feedback)}
                type="button"
              >
                Use correction
              </button>
            )}
            <button
              className="rounded-lg border border-slate-300 px-4 py-2.5 text-sm font-semibold text-ink hover:bg-slate-50 disabled:opacity-60"
              disabled={isSubmitting}
              onClick={() => void handleFeedback("reject")}
              type="button"
            >
              Reject
            </button>
          </div>
        </section>
      )}

      {result?.status === "completed" && (
        <section
          aria-labelledby="final-answer-title"
          className="rounded-card border border-positive/20 bg-positive-soft p-5 shadow-card sm:p-7"
        >
          <p className="text-xs font-bold uppercase tracking-[0.16em] text-positive">
            Review complete
          </p>
          <h2 className="mt-2 text-xl font-bold" id="final-answer-title">
            Response
          </h2>
          <p className="mt-3 whitespace-pre-wrap text-sm leading-6 text-ink">
            {result.answer}
          </p>
        </section>
      )}
    </div>
  );
}
