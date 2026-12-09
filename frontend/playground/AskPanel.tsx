import {
  useEffect,
  useReducer,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from "react";

type AskState =
  | { status: "idle" }
  | { status: "sending" }
  | { status: "error"; message: string }
  | { status: "done" };

type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
};

type DocumentId = "D-1042" | "D-2001" | "D-3003";

type FakeDocument = {
  id: DocumentId;
  title: string;
  content: string;
};

type DocumentLoadState =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "loaded"; document: FakeDocument };

type CounterState = {
  count: number;
  lastAction: string;
};

type CounterAction =
  | { type: "increment"; amount: number }
  | { type: "decrement" }
  | { type: "reset" };

const fakeDocuments: Record<DocumentId, Omit<FakeDocument, "id">> = {
  "D-1042": {
    title: "Disk quota troubleshooting",
    content: "Check storage usage and remove files that are no longer needed.",
  },
  "D-2001": {
    title: "Upstream timeout guide",
    content: "Check service health, then retry the request after a short delay.",
  },
  "D-3003": {
    title: "Expired authentication token",
    content: "Sign in again to refresh the authentication token.",
  },
};

function counterReducer(
  state: CounterState,
  action: CounterAction,
): CounterState {
  switch (action.type) {
    case "increment":
      return {
        count: state.count + action.amount,
        lastAction: `Added ${action.amount}`,
      };
    case "decrement":
      return {
        count: state.count - 1,
        lastAction: "Subtracted 1",
      };
    case "reset":
      return { count: 0, lastAction: "Reset counter" };
  }
}

function fakeLoad(id: DocumentId, signal: AbortSignal): Promise<FakeDocument> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) {
      reject(new DOMException("The document load was cancelled.", "AbortError"));
      return;
    }

    const timeoutId = window.setTimeout(() => {
      signal.removeEventListener("abort", handleAbort);
      resolve({ id, ...fakeDocuments[id] });
    }, Math.random() * 1000);

    function handleAbort() {
      window.clearTimeout(timeoutId);
      reject(new DOMException("The document load was cancelled.", "AbortError"));
    }

    signal.addEventListener("abort", handleAbort, { once: true });
  });
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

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

export function AskPanel() {
  const [draft, setDraft] = useState("");
  const [state, setState] = useState<AskState>({ status: "idle" });
  const [hasAttemptedSubmit, setHasAttemptedSubmit] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);

  const validationError = getValidationError(draft);
  const visibleValidationError = hasAttemptedSubmit ? validationError : null;

  useEffect(() => {
    if (state.status !== "sending") {
      return;
    }

    console.log("[AskPanel] Timer effect setup");
    const intervalId = window.setInterval(() => {
      setElapsedSeconds((seconds) => seconds + 1);
    }, 1000);

    return () => {
      window.clearInterval(intervalId);
      console.log("[AskPanel] Timer effect cleanup");
    };
  }, [state.status]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setHasAttemptedSubmit(true);

    if (state.status === "sending" || validationError) {
      return;
    }

    const question = draft.trim();
    setElapsedSeconds(0);
    setState({ status: "sending" });
    try {
      const requestMessages = [
        ...messages.map(({ role, content }) => ({ role, content })),
        { role: "user" as const, content: question },
      ].slice(-30);
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ messages: requestMessages }),
      });

      const payload: unknown = await response.json();
      if (!isRecord(payload)) {
        throw new Error("The chat service returned an invalid response.");
      }
      if (!response.ok) {
        throw new Error(
          typeof payload.detail === "string"
            ? payload.detail
            : "The chat request failed.",
        );
      }

      const reply = payload.reply;
      if (typeof reply !== "string" || !reply.trim()) {
        throw new Error("The chat service returned an empty reply.");
      }

      setMessages((current) => [
        ...current,
        { id: crypto.randomUUID(), role: "user", content: question },
        { id: crypto.randomUUID(), role: "assistant", content: reply.trim() },
      ]);
      setDraft("");
      setHasAttemptedSubmit(false);
      setState({ status: "done" });
    } catch (requestError) {
      setState({
        status: "error",
        message:
          requestError instanceof Error
            ? requestError.message
            : "Could not reach the chat service. Please try again.",
      });
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      event.currentTarget.form?.requestSubmit();
    }
  }

  return (
    <section
      className="rounded-card border border-slate-200/80 bg-panel p-5 shadow-card sm:p-8"
      aria-labelledby="ask-panel-title"
    >
      <div className="mb-6">
        <p className="mb-2 text-xs font-bold uppercase tracking-[0.16em] text-accent">
          State, effects, and forms
        </p>
        <h2
          id="ask-panel-title"
          className="text-2xl font-bold tracking-tight sm:text-3xl"
        >
          Ask Panel
        </h2>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-muted">
          Ask Atlas a question and see the response below. Your request is sent
          to the configured AI service.
        </p>
      </div>

      <form className="space-y-3" onSubmit={handleSubmit} noValidate>
        <label
          className="block text-sm font-semibold text-ink"
          htmlFor="ask-question"
        >
          Your question
        </label>
        <textarea
          id="ask-question"
          className="min-h-32 w-full resize-y rounded-2xl border border-slate-200 bg-white px-4 py-3 text-sm leading-6 text-ink outline-none transition placeholder:text-muted/70 focus:border-accent focus:ring-4 focus:ring-accent/10 disabled:cursor-not-allowed disabled:bg-slate-50"
          value={draft}
          onChange={(event) => {
            setDraft(event.target.value);
            setState((current) =>
              current.status === "error" ? { status: "idle" } : current,
            );
          }}
          onKeyDown={handleKeyDown}
          placeholder="For example: How do I reset my VPN connection?"
          aria-describedby="ask-question-help ask-question-count"
          disabled={state.status === "sending"}
        />
        <div className="flex flex-col gap-2 text-xs sm:flex-row sm:items-center sm:justify-between">
          <p id="ask-question-help" className="text-muted">
            3–500 nonblank characters. Press Enter to submit; Shift+Enter adds a
            new line.
          </p>
          <p id="ask-question-count" className="text-muted sm:text-right">
            {draft.trim().length}/500 characters
          </p>
        </div>

        {visibleValidationError && (
          <p className="text-sm text-negative" role="alert">
            {visibleValidationError}
          </p>
        )}
        {state.status === "sending" && (
          <p className="text-sm text-muted" role="status">
            Atlas is thinking... {elapsedSeconds}s elapsed
          </p>
        )}
        {state.status === "error" && (
          <p
            className="rounded-xl border border-negative/15 bg-negative-soft px-4 py-3 text-sm text-negative"
            role="alert"
          >
            {state.message} Your draft is still here.
          </p>
        )}
        {state.status === "done" && (
          <p
            className="rounded-xl border border-positive/15 bg-positive-soft px-4 py-3 text-sm text-positive"
            role="status"
          >
            Atlas replied below.
          </p>
        )}

        <button
          className="rounded-xl bg-accent px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-blue-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-not-allowed disabled:opacity-50"
          type="submit"
          disabled={state.status === "sending"}
        >
          {state.status === "sending" ? "Sending..." : "Ask"}
        </button>
      </form>

      {messages.length > 0 && (
        <div
          className="mt-6 space-y-4 border-t border-slate-200 pt-5"
          aria-label="Conversation"
          aria-live="polite"
          aria-relevant="additions text"
        >
          {messages.map((message) => (
            <article
              key={message.id}
              className={`max-w-[90%] rounded-2xl px-4 py-3 text-sm leading-6 ${
                message.role === "user"
                  ? "ml-auto rounded-br-md bg-accent text-white"
                  : "rounded-bl-md border border-slate-200 bg-white text-ink"
              }`}
            >
              <p className="mb-1 text-[10px] font-bold uppercase tracking-wider opacity-70">
                {message.role === "user" ? "You asked" : "Atlas"}
              </p>
              <p className="whitespace-pre-wrap">{message.content}</p>
            </article>
          ))}
        </div>
      )}

      <DocumentLoader />
      <ReducerDemo />
    </section>
  );
}

function ReducerDemo() {
  const [counter, dispatch] = useReducer(counterReducer, {
    count: 0,
    lastAction: "Ready",
  });

  return (
    <section
      className="mt-8 border-t border-slate-200 pt-6"
      aria-labelledby="reducer-demo-title"
    >
      <p className="mb-2 text-xs font-bold uppercase tracking-[0.16em] text-accent">
        Reducers and actions
      </p>
      <h3 id="reducer-demo-title" className="text-lg font-bold text-ink">
        useReducer counter
      </h3>
      <p className="mt-1 text-sm leading-6 text-muted">
        Each button dispatches an action. The reducer receives the current state
        and action, then returns the next state.
      </p>

      <p className="mt-4 text-3xl font-bold tabular-nums text-ink" aria-live="polite">
        {counter.count}
      </p>
      <p className="mt-1 text-xs text-muted">Last action: {counter.lastAction}</p>

      <div className="mt-4 flex flex-wrap gap-2">
        <button
          className="rounded-lg bg-accent px-3 py-2 text-sm font-semibold text-white transition hover:bg-blue-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          type="button"
          onClick={() => dispatch({ type: "increment", amount: 1 })}
        >
          Add 1
        </button>
        <button
          className="rounded-lg bg-accent px-3 py-2 text-sm font-semibold text-white transition hover:bg-blue-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          type="button"
          onClick={() => dispatch({ type: "increment", amount: 5 })}
        >
          Add 5
        </button>
        <button
          className="rounded-lg border border-slate-200 px-3 py-2 text-sm font-semibold text-ink transition hover:border-accent hover:text-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          type="button"
          onClick={() => dispatch({ type: "decrement" })}
        >
          Subtract 1
        </button>
        <button
          className="rounded-lg border border-slate-200 px-3 py-2 text-sm font-semibold text-ink transition hover:border-accent hover:text-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          type="button"
          onClick={() => dispatch({ type: "reset" })}
        >
          Reset
        </button>
      </div>
    </section>
  );
}

function DocumentLoader() {
  const [selectedId, setSelectedId] = useState<DocumentId>("D-1042");
  const [loadState, setLoadState] = useState<DocumentLoadState>({
    status: "loading",
  });

  useEffect(() => {
    const controller = new AbortController();
    console.log(`[DocumentLoader] Effect setup for ${selectedId}`);
    setLoadState({ status: "loading" });

    fakeLoad(selectedId, controller.signal)
      .then((document) => {
        setLoadState({ status: "loaded", document });
      })
      .catch((loadError: unknown) => {
        if (controller.signal.aborted) {
          return;
        }

        setLoadState({
          status: "error",
          message:
            loadError instanceof Error
              ? loadError.message
              : "Could not load the document.",
        });
      });

    return () => {
      console.log(`[DocumentLoader] Effect cleanup for ${selectedId}`);
      controller.abort();
    };
  }, [selectedId]);

  return (
    <section
      className="mt-8 border-t border-slate-200 pt-6"
      aria-labelledby="document-loader-title"
    >
      <p className="mb-2 text-xs font-bold uppercase tracking-[0.16em] text-accent">
        Effects and cleanup
      </p>
      <h3 id="document-loader-title" className="text-lg font-bold text-ink">
        Cancellable document load
      </h3>
      <p className="mt-1 text-sm leading-6 text-muted">
        Switch documents while loading. The previous request is cancelled so a
        late response cannot replace the selected document.
      </p>

      <div className="mt-4 flex flex-wrap gap-2">
        {(Object.keys(fakeDocuments) as DocumentId[]).map((id) => (
          <button
            key={id}
            className="rounded-lg border border-slate-200 px-3 py-2 text-sm font-medium text-ink transition hover:border-accent hover:text-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
            type="button"
            aria-pressed={selectedId === id}
            onClick={() => setSelectedId(id)}
          >
            {id}
          </button>
        ))}
      </div>

      <div className="mt-4 min-h-20 rounded-xl border border-slate-200 bg-white p-4">
        {loadState.status === "loading" && (
          <p className="text-sm text-muted" role="status">
            Loading {selectedId}...
          </p>
        )}
        {loadState.status === "error" && (
          <p className="text-sm text-negative" role="alert">
            {loadState.message}
          </p>
        )}
        {loadState.status === "loaded" && (
          <article aria-live="polite">
            <h4 className="text-sm font-semibold text-ink">
              {loadState.document.title}
            </h4>
            <p className="mt-1 text-sm leading-6 text-muted">
              {loadState.document.content}
            </p>
          </article>
        )}
      </div>
      <p className="mt-3 text-xs leading-5 text-muted">
        In development, React StrictMode runs an extra setup and cleanup cycle.
        Check the browser console to see each effect clean up its work.
      </p>
    </section>
  );
}
