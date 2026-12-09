import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { API_BASE_URL } from "../api";
import {
  useClearDocuments,
  useCreateDocument,
  useDocuments,
} from "../hooks/useDocuments";
import type { components } from "../api/schema";

type DocumentSource = components["schemas"]["DocumentIn"]["source"];

export function DocumentsPanel({
  linkDocumentTitles = false,
}: {
  linkDocumentTitles?: boolean;
}) {
  const documentsQuery = useDocuments();
  const createDocument = useCreateDocument();
  const clearDocuments = useClearDocuments();
  const [title, setTitle] = useState("");
  const [source, setSource] = useState<DocumentSource>("markdown");
  const [feedback, setFeedback] = useState<"refreshed" | "cleared" | null>(
    null,
  );
  const documents = documentsQuery.data ?? [];

  async function handleRefresh() {
    setFeedback(null);
    const result = await documentsQuery.refetch();
    setFeedback(result.isSuccess ? "refreshed" : null);
  }

  function handleCreateDocument(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFeedback(null);
    createDocument.mutate(
      { title: title.trim(), text: "", source },
      {
        onSuccess: () => {
          setTitle("");
          setFeedback("refreshed");
        },
      },
    );
  }

  function handleClearDocuments() {
    if (
      !window.confirm(
        "Delete all documents from the backend? This cannot be undone.",
      )
    ) {
      return;
    }

    setFeedback(null);
    clearDocuments.mutate(undefined, {
      onSuccess: () => setFeedback("cleared"),
    });
  }

  return (
    <section
      className="rounded-card border border-slate-200/80 bg-panel p-5 shadow-card sm:p-7"
      aria-labelledby="documents-title"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-xs font-bold uppercase tracking-[0.16em] text-accent">
            Direct backend request
          </p>
          <h2 id="documents-title" className="mt-1 text-xl font-bold">
            Atlas documents
          </h2>
          <p className="mt-1 text-sm text-muted">
            Loaded from the backend at {API_BASE_URL}/documents
          </p>
        </div>
        <div className="flex items-center gap-3">
          {documentsQuery.isSuccess && (
            <span className="rounded-full bg-accent-soft px-3 py-1 text-xs font-semibold text-accent">
              {documents.length} {documents.length === 1 ? "document" : "documents"}
            </span>
          )}
          <button
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-semibold text-ink disabled:cursor-not-allowed disabled:opacity-60"
            type="button"
            onClick={() => void handleRefresh()}
            disabled={
              documentsQuery.isFetching ||
              createDocument.isPending ||
              clearDocuments.isPending
            }
          >
            {documentsQuery.isFetching
              ? "Refreshing..."
              : feedback === "refreshed"
                ? "Refreshed"
                : "Refresh"}
          </button>
          <button
            className="rounded-lg border border-negative/30 bg-negative-soft px-3 py-2 text-sm font-semibold text-negative disabled:cursor-not-allowed disabled:opacity-60"
            type="button"
            onClick={handleClearDocuments}
            disabled={
              !documentsQuery.isSuccess ||
              documents.length === 0 ||
              documentsQuery.isFetching ||
              createDocument.isPending ||
              clearDocuments.isPending
            }
          >
            {clearDocuments.isPending
              ? "Clearing..."
              : feedback === "cleared"
                ? "Cleared"
                : "Clear all"}
          </button>
        </div>
      </div>

      {documentsQuery.isPending && (
        <p className="mt-5 text-sm text-muted" role="status">
          Loading documents...
        </p>
      )}
      {clearDocuments.isError && (
        <p
          className="mt-4 rounded-xl border border-negative/15 bg-negative-soft px-4 py-3 text-sm text-negative"
          role="alert"
        >
          {clearDocuments.error.message}
        </p>
      )}
      {documentsQuery.isSuccess && (
        <p className="mt-3 text-xs text-muted" role="status" aria-live="polite">
          {feedback === "refreshed"
            ? "Documents refreshed successfully."
            : feedback === "cleared"
              ? "All documents cleared from the backend."
            : `Last updated ${new Date(documentsQuery.dataUpdatedAt).toLocaleTimeString()}`}
        </p>
      )}
      {documentsQuery.isError && (
        <div
          className="mt-5 rounded-xl border border-negative/15 bg-negative-soft px-4 py-3 text-sm text-negative"
          role="alert"
        >
          <p>{documentsQuery.error.message}</p>
          <p className="mt-1">
            Check that the backend is running and allows requests from this frontend origin.
          </p>
        </div>
      )}
      {createDocument.isError && (
        <p
          className="mt-4 rounded-xl border border-negative/15 bg-negative-soft px-4 py-3 text-sm text-negative"
          role="alert"
        >
          {createDocument.error.message}
        </p>
      )}

      <form
        className="mt-5 grid gap-3 rounded-xl border border-slate-200 bg-slate-50 p-4 sm:grid-cols-2"
        onSubmit={handleCreateDocument}
      >
        <h3 className="font-semibold sm:col-span-2">Add a document</h3>
        <label className="grid gap-1 text-sm font-medium">
          Title
          <input
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 font-normal"
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            minLength={3}
            maxLength={120}
            required
          />
        </label>
        <label className="grid gap-1 text-sm font-medium">
          Source
          <select
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 font-normal"
            value={source}
            onChange={(event) =>
              setSource(event.target.value as DocumentSource)
            }
          >
            <option value="markdown">Markdown</option>
            <option value="csv">CSV</option>
            <option value="api">API</option>
            <option value="word">Word document</option>
            <option value="pdf">PDF</option>
            <option value="excel">Excel spreadsheet</option>
            <option value="powerpoint">PowerPoint presentation</option>
            <option value="text">Plain text</option>
          </select>
        </label>
        <button
          className="w-fit rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:opacity-60"
          type="submit"
          disabled={createDocument.isPending}
        >
          {createDocument.isPending ? "Saving..." : "Create document"}
        </button>
      </form>

      {documentsQuery.isSuccess && documents.length === 0 && (
        <p className="mt-5 rounded-xl bg-slate-50 px-4 py-3 text-sm text-muted">
          The API responded successfully, but there are no documents yet.
        </p>
      )}
      {documentsQuery.isSuccess && documents.length > 0 && (
        <ul className="mt-5 grid gap-3 sm:grid-cols-2">
          {documents.map((document) => (
            <li
              key={document.id}
              className="rounded-xl border border-slate-200 bg-white p-4"
            >
              <div className="flex items-start justify-between gap-3">
                <h3 className="font-semibold">
                  {linkDocumentTitles ? (
                    <Link
                      className="text-accent hover:underline"
                      to={`/documents/${encodeURIComponent(document.id)}`}
                    >
                      {document.title}
                    </Link>
                  ) : (
                    document.title
                  )}
                </h3>
                <span className="shrink-0 rounded-full bg-slate-100 px-2.5 py-1 text-xs text-muted">
                  {document.source}
                </span>
              </div>
              <p className="mt-2 whitespace-pre-wrap break-words text-sm leading-6 text-muted">
                {document.text}
              </p>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
