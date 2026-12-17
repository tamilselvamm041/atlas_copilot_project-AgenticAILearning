import { useEffect, useRef, useState, type FormEvent } from "react";
import { useAskPanel, type ChatTransport } from "../hooks/useAskPanel";

type ChatbotProps = {
  transport?: ChatTransport;
};

function getValidationError(draft: string): string | null {
  const question = draft.trim();

  if (question.length === 0) {
    return "Enter a question before sending.";
  }
  if (question.length < 3) {
    return "Your question must be at least 3 characters.";
  }
  if (question.length > 500) {
    return "Your question must be no more than 500 characters.";
  }

  return null;
}

export function Chatbot({ transport }: ChatbotProps) {
  const { state, setDraft, submit } = useAskPanel(transport);
  const endOfMessagesRef = useRef<HTMLDivElement>(null);
  const [hasAttemptedSubmit, setHasAttemptedSubmit] = useState(false);
  const validationError = getValidationError(state.draft);
  const visibleValidationError = hasAttemptedSubmit ? validationError : null;

  useEffect(() => {
    endOfMessagesRef.current?.scrollIntoView?.({ behavior: "smooth" });
  }, [state.messages, state.status]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setHasAttemptedSubmit(true);
    if (state.status === "sending" || validationError) {
      return;
    }

    setHasAttemptedSubmit(false);
    await submit(state.draft);
  }

  return (
    <section
      className="overflow-hidden rounded-card border border-slate-200/80 bg-white shadow-card"
      aria-labelledby="chat-title"
    >
      <header className="flex items-center gap-3 bg-gradient-to-r from-slate-950 to-indigo-950 px-5 py-4 text-white sm:px-7">
        <div className="grid size-10 shrink-0 place-items-center rounded-xl bg-white/10 text-lg font-bold">
          A
        </div>
        <div>
          <h2 id="chat-title" className="font-bold">
            Chat with Atlas
          </h2>
          <p className="text-xs text-white/65">
            Your AI support assistant
          </p>
        </div>
        <span className="ml-auto size-2.5 rounded-full bg-emerald-400" aria-label="Chat ready" />
      </header>

      <div
        className="max-h-[32rem] min-h-72 space-y-4 overflow-y-auto bg-white p-4 sm:p-6"
        aria-live="polite"
        aria-relevant="additions text"
      >
        {state.messages.length === 0 ? (
          <div className="grid min-h-60 place-items-center rounded-2xl border border-dashed border-slate-200 bg-slate-50/70 p-5 text-center sm:p-6">
            <div>
              <div className="mx-auto mb-3 grid size-12 place-items-center rounded-2xl bg-accent-soft text-xl font-bold text-accent">
                ✦
              </div>
              <h3 className="font-semibold">Start a conversation</h3>
              <p className="mt-1 max-w-sm text-sm leading-6 text-muted">
                Ask about a support issue or choose a question to get started.
              </p>
              <div className="mt-4 flex flex-wrap justify-center gap-2">
                {[
                  "My VPN disconnects every 10 minutes",
                  "I cannot access my account",
                  "How do I reset my password?",
                ].map((suggestion) => (
                  <button
                    className="rounded-full border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-600 transition hover:border-indigo-200 hover:bg-indigo-50 hover:text-accent"
                    key={suggestion}
                    onClick={() => setDraft(suggestion)}
                    type="button"
                  >
                    {suggestion}
                  </button>
                ))}
              </div>
            </div>
          </div>
        ) : (
          <ol className="space-y-4">
            {state.messages.map((message) => (
              <li
                key={message.id}
                className={`flex ${message.role === "user" ? "justify-end" : "justify-start"}`}
              >
                <div
                  className={`max-w-[88%] rounded-2xl px-4 py-3 text-sm leading-6 ${
                    message.role === "user"
                      ? "rounded-br-md bg-indigo-600 text-white shadow-sm shadow-indigo-200"
                      : "rounded-bl-md border border-slate-200 bg-slate-50 text-ink"
                  }`}
                >
                  <p className="mb-1 text-[10px] font-bold uppercase tracking-wider opacity-70">
                    {message.id === state.pendingMessageId
                      ? "Sending"
                      : message.role === "user"
                        ? "You"
                        : "Atlas"}
                  </p>
                  <p className="whitespace-pre-wrap">{message.content}</p>
                </div>
              </li>
            ))}
          </ol>
        )}

        {state.status === "sending" && (
          <p className="text-sm text-muted" role="status">
            Atlas is thinking...
          </p>
        )}
        <div ref={endOfMessagesRef} />
      </div>

      {visibleValidationError && (
        <p
          className="mx-4 mt-4 rounded-xl border border-negative/15 bg-negative-soft px-4 py-3 text-sm text-negative sm:mx-6"
          role="alert"
        >
          {visibleValidationError}
        </p>
      )}
      {state.status === "error" && state.error && (
        <p
          className="mx-4 mt-4 rounded-xl border border-negative/15 bg-negative-soft px-4 py-3 text-sm text-negative sm:mx-6"
          role="alert"
        >
          {state.error} Your draft is still here.
        </p>
      )}
      {state.status === "success" && (
        <p
          className="mx-4 mt-4 rounded-xl border border-positive/15 bg-positive-soft px-4 py-3 text-sm text-positive sm:mx-6"
          role="status"
        >
          Atlas replied below.
        </p>
      )}

      <form
        className="border-t border-slate-200 bg-slate-50/70 p-4 sm:p-5"
        onSubmit={handleSubmit}
        noValidate
      >
        <label className="sr-only" htmlFor="chat-message">
          Your question for Atlas
        </label>
        <div className="flex items-end gap-3 rounded-2xl border border-slate-200 bg-white p-2 shadow-sm focus-within:border-accent focus-within:ring-4 focus-within:ring-accent/10">
          <textarea
            id="chat-message"
            className="max-h-40 min-h-12 flex-1 resize-y bg-transparent px-3 py-2 text-sm leading-6 text-ink outline-none placeholder:text-muted/70 disabled:cursor-not-allowed disabled:opacity-60"
            value={state.draft}
            onChange={(event) => {
              setDraft(event.target.value);
              setHasAttemptedSubmit(false);
            }}
            placeholder="Write a message..."
            maxLength={500}
            rows={2}
            aria-invalid={Boolean(visibleValidationError)}
            aria-describedby="chat-message-help chat-message-count"
            disabled={state.status === "sending"}
          />
          <button
          className="rounded-xl bg-accent px-4 py-2.5 text-sm font-bold text-white transition hover:bg-indigo-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-not-allowed disabled:opacity-50"
            type="submit"
            disabled={state.status === "sending"}
          >
            {state.status === "sending" ? "Sending..." : "Send"}
          </button>
        </div>
        <div className="mt-2 flex justify-between gap-3 text-xs text-muted">
          <p id="chat-message-help">
            3–500 nonblank characters.
          </p>
          <p id="chat-message-count" className="shrink-0 text-right">
            {state.draft.trim().length}/500 characters
          </p>
        </div>
        <p className="mt-2 text-right text-xs text-muted">
          Review important guidance before sharing it with a customer.
        </p>
      </form>
    </section>
  );
}
