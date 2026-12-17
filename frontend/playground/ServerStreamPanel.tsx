import { useEffect, useRef, useState, type FormEvent } from "react";
import { API_BASE_URL } from "../src/api";
import { getAccessToken } from "../src/auth";

type StreamState = "idle" | "streaming" | "complete" | "error" | "cancelled";
type ChatMessage = {
  id: number;
  role: "user" | "assistant";
  content: string;
};
type StreamEvent = {
  event: string;
  data: { text?: string; message?: string };
};

const STREAM_URL = `${API_BASE_URL}/api/chat/stream`;

function parseFrame(frame: string): StreamEvent | null {
  const lines = frame.split(/\r?\n/);
  const event = lines.find((line) => line.startsWith("event:"))?.slice(6).trim();
  const data = lines
    .filter((line) => line.startsWith("data:"))
    .map((line) => line.slice(5).trim())
    .join("\n");

  if (!event || !data) {
    return null;
  }

  return { event, data: JSON.parse(data) as StreamEvent["data"] };
}

export function ServerStreamPanel() {
  const [prompt, setPrompt] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [streamedWordCount, setStreamedWordCount] = useState(0);
  const [state, setState] = useState<StreamState>("idle");
  const [failureMessage, setFailureMessage] = useState("");
  const [streamStatus, setStreamStatus] = useState("");
  const controllerRef = useRef<AbortController | null>(null);
  const messageIdRef = useRef(0);
  const retryMessagesRef = useRef<
    Array<{ role: "user" | "assistant"; content: string }>
  >([]);

  useEffect(
    () => () => {
      controllerRef.current?.abort();
    },
    [],
  );

  async function startStream(submittedPrompt: string, retrying = false) {
    if (controllerRef.current) {
      return;
    }

    const userMessage = retrying
      ? undefined
      : {
          id: ++messageIdRef.current,
          role: "user" as const,
          content: submittedPrompt.trim(),
        };
    if (!retrying && !userMessage?.content) {
      return;
    }
    const assistantMessageId = ++messageIdRef.current;
    const controller = new AbortController();
    controllerRef.current = controller;
    if (retrying) {
      setMessages((current) => [
        ...current,
        { id: assistantMessageId, role: "assistant", content: "" },
      ]);
    } else if (userMessage) {
      const requestMessages: Array<{
        role: "user" | "assistant";
        content: string;
      }> = [
        ...messages
          .filter((message) => message.content.trim())
          .map(({ role, content }) => ({ role, content })),
        { role: "user", content: userMessage.content },
      ];
      retryMessagesRef.current = requestMessages.slice(-30);
      setMessages((current) => [
        ...current,
        userMessage,
        { id: assistantMessageId, role: "assistant", content: "" },
      ]);
      setPrompt("");
    }
    setStreamedWordCount(0);
    setFailureMessage("");
    setStreamStatus("Connecting to Atlas...");
    setState("streaming");

    try {
      const token = getAccessToken();
      const response = await fetch(STREAM_URL, {
        method: "POST",
        headers: {
          Accept: "text/event-stream",
          "Content-Type": "application/json",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({ messages: retryMessagesRef.current }),
        signal: controller.signal,
      });
      if (!response.ok) {
        throw new Error(`The streaming API returned HTTP ${response.status}.`);
      }
      if (!response.body) {
        throw new Error("The browser could not read the streaming response.");
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let completed = false;
      let output = "";

      const handleFrame = (frame: string) => {
        const parsed = parseFrame(frame);
        if (!parsed) {
          return;
        }
        if (parsed.event === "status") {
          setStreamStatus(parsed.data.message ?? "Atlas is preparing a response...");
        } else if (parsed.event === "token" && parsed.data.text) {
          output += parsed.data.text;
          setStreamedWordCount((count) => count + 1);
          setMessages((current) =>
            current.map((message) =>
              message.id === assistantMessageId
                ? { ...message, content: output }
                : message,
            ),
          );
        } else if (parsed.event === "error") {
          throw new Error(parsed.data.message ?? "The server stream failed.");
        } else if (parsed.event === "done") {
          completed = true;
          setStreamStatus(parsed.data.message ?? "Response complete.");
        }
      };

      while (true) {
        const { done, value } = await reader.read();
        if (done) {
          break;
        }
        buffer += decoder.decode(value, { stream: true });
        const frames = buffer.split(/\r?\n\r?\n/);
        buffer = frames.pop() ?? "";
        for (const frame of frames) {
          handleFrame(frame);
        }
      }

      buffer += decoder.decode();
      if (buffer.trim()) {
        handleFrame(buffer);
      }
      if (!completed) {
        throw new Error("The server closed the stream before completion.");
      }
      setState("complete");
    } catch (error) {
      if (controller.signal.aborted) {
        setState("cancelled");
      } else {
        setFailureMessage(
          error instanceof Error ? error.message : "The stream could not be read.",
        );
        setState("error");
      }
    } finally {
      if (controllerRef.current === controller) {
        controllerRef.current = null;
      }
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void startStream(prompt);
  }

  function cancelStream() {
    controllerRef.current?.abort();
  }

  return (
    <section
      className="rounded-card border border-slate-200/80 bg-white p-5 shadow-card sm:p-7"
      aria-labelledby="server-stream-title"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-xs font-bold uppercase tracking-[0.16em] text-accent">
            Real-time assistant
          </p>
          <h2 id="server-stream-title" className="mt-1 text-xl font-bold tracking-tight">
            Chat with Atlas
          </h2>
          <p className="mt-1 max-w-2xl text-sm leading-6 text-muted">
            Get help as it happens. Atlas streams its response so you can follow
            along while it is being generated.
          </p>
        </div>
        <span className="inline-flex items-center gap-2 rounded-full bg-emerald-50 px-3 py-1.5 text-[10px] font-bold uppercase tracking-wide text-positive">
          <span className="size-1.5 rounded-full bg-emerald-500" />
          Live
        </span>
      </div>

      <div
        className="mt-5 max-h-[28rem] min-h-48 space-y-4 overflow-y-auto rounded-2xl border border-slate-200/80 bg-slate-50/70 p-3 sm:p-4"
        role="log"
        aria-live="polite"
        aria-relevant="additions text"
        aria-label="Streaming chat conversation"
      >
        {messages.length === 0 ? (
          <p className="grid min-h-36 place-items-center text-center text-sm text-muted">
            Type a message below to start the streaming chat.
          </p>
        ) : (
          <ol className="space-y-4">
            {messages.map((message) => (
              <li
                key={message.id}
                className={`flex ${message.role === "user" ? "justify-end" : "justify-start"}`}
              >
                <div
                  className={`max-w-[88%] rounded-2xl px-4 py-3 text-sm leading-6 ${
                    message.role === "user"
                      ? "rounded-br-md bg-accent text-white"
                      : "rounded-bl-md border border-slate-200 bg-slate-50 text-ink"
                  }`}
                >
                  <p className="mb-1 text-[10px] font-bold uppercase tracking-wider opacity-70">
                    {message.role === "user" ? "You" : "Atlas"}
                  </p>
                  <p className="whitespace-pre-wrap">
                    {message.content ||
                      (state === "streaming"
                        ? "Thinking..."
                        : "No response received.")}
                    {state === "streaming" &&
                      message.role === "assistant" &&
                      message.id === messages[messages.length - 1]?.id && (
                        <span
                          className="ml-1 inline-block h-4 w-1 animate-pulse rounded-sm bg-accent align-middle"
                          aria-hidden="true"
                        />
                      )}
                  </p>
                </div>
              </li>
            ))}
          </ol>
        )}
      </div>

      <form
        className="mt-4"
        onSubmit={handleSubmit}
      >
        <label className="sr-only" htmlFor="stream-prompt">
          Your message
        </label>
        <div className="flex items-end gap-3 rounded-2xl border border-slate-200 bg-white p-2 shadow-sm focus-within:border-accent focus-within:ring-4 focus-within:ring-accent/10">
          <textarea
            id="stream-prompt"
            className="max-h-40 min-h-12 flex-1 resize-y bg-transparent px-3 py-2 text-sm leading-6 text-ink outline-none placeholder:text-muted/70 disabled:cursor-not-allowed disabled:opacity-60"
            value={prompt}
            onChange={(event) => setPrompt(event.target.value)}
            placeholder="Write a message..."
            maxLength={500}
            required
            rows={2}
            disabled={state === "streaming"}
          />
          <button
            className="rounded-xl bg-accent px-4 py-2.5 text-sm font-bold text-white transition hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
            type="submit"
            disabled={state === "streaming"}
          >
            {state === "streaming" ? "Streaming..." : "Stream"}
          </button>
          {state === "streaming" && (
            <button
              className="rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-sm font-semibold text-ink transition hover:bg-slate-50"
              type="button"
              onClick={cancelStream}
            >
              Stop
            </button>
          )}
        </div>
      </form>

      {state === "streaming" && (
        <p className="mt-3 text-sm text-muted" role="status">
          {streamStatus} · {streamedWordCount}{" "}
          {streamedWordCount === 1 ? "chunk" : "chunks"} received
        </p>
      )}
      {state === "complete" && (
        <p className="mt-3 text-sm text-positive" role="status">
          Stream completed successfully.
        </p>
      )}
      {state === "cancelled" && (
        <p className="mt-3 text-sm text-muted" role="status">
          Response cancelled. Any text already received is kept.
        </p>
      )}
      {state === "error" && (
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <p className="text-sm text-negative" role="alert">
            {failureMessage}
          </p>
          <button
            className="rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-sm font-semibold text-ink transition hover:bg-slate-50"
            type="button"
            onClick={() => void startStream("", true)}
          >
            Retry response
          </button>
        </div>
      )}
    </section>
  );
}
