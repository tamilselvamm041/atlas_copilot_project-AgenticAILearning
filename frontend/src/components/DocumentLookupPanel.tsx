import { Component, useState, type FormEvent, type ReactNode } from "react";
import { QueryErrorResetBoundary } from "@tanstack/react-query";
import { useDocument, useDocuments } from "../hooks/useDocuments";

type ErrorBoundaryProps = {
  children: ReactNode;
  onReset: () => void;
};

type ErrorBoundaryState = {
  error: unknown;
};

class DocumentLookupErrorBoundary extends Component<
  ErrorBoundaryProps,
  ErrorBoundaryState
> {
  state: ErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: unknown): ErrorBoundaryState {
    return { error };
  }

  render() {
    if (this.state.error !== null) {
      const message =
        this.state.error instanceof Error
          ? this.state.error.message
          : "The document could not be loaded.";

      return (
        <section
          className="rounded-card border border-negative/20 bg-white p-5 shadow-card sm:p-7"
          aria-labelledby="document-lookup-title"
        >
          <h2 id="document-lookup-title" className="text-xl font-bold">
            Document lookup
          </h2>
          <p className="mt-3 text-sm text-negative" role="alert">
            {message}
          </p>
          <button
            className="mt-4 rounded-xl bg-accent px-4 py-2.5 text-sm font-bold text-white transition hover:bg-indigo-700"
            type="button"
            onClick={() => {
              this.props.onReset();
              this.setState({ error: null });
            }}
          >
            Retry
          </button>
        </section>
      );
    }

    return this.props.children;
  }
}

export function DocumentLookupPanel() {
  const documentsQuery = useDocuments();
  const [documentId, setDocumentId] = useState("");
  const [requestedId, setRequestedId] = useState("");
  const documents = documentsQuery.data ?? [];

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setDocumentId(requestedId.trim());
  }

  return (
    <QueryErrorResetBoundary>
      {({ reset }) => (
        <section
          className="rounded-card border border-slate-200/80 bg-white p-5 shadow-card sm:p-7"
          aria-labelledby="document-lookup-title"
        >
          <p className="text-xs font-bold uppercase tracking-[0.16em] text-accent">
            Quick access
          </p>
          <h2 id="document-lookup-title" className="mt-1 text-xl font-bold">
            Document lookup
          </h2>
          <p className="mt-1 max-w-2xl text-sm leading-6 text-muted">
            Jump straight to a guide by selecting it from the library. Your
            previous lookup is cancelled when you choose another document.
          </p>

          <form className="mt-5 flex flex-col gap-3 sm:flex-row sm:items-end" onSubmit={handleSubmit}>
            <label className="grid min-w-56 flex-1 gap-1.5 text-sm font-semibold">
              Select a document
              <select
                className="rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 font-normal shadow-sm"
                value={requestedId}
                onChange={(event) => setRequestedId(event.target.value)}
                disabled={!documentsQuery.isSuccess || documents.length === 0}
                required
              >
                <option value="">Choose a document...</option>
                {documents.map((document) => (
                  <option key={document.id} value={document.id}>
                    {document.title} ({document.id})
                  </option>
                ))}
              </select>
            </label>
            <button
              className="rounded-xl bg-accent px-4 py-2.5 text-sm font-bold text-white transition hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-60 sm:shrink-0"
              type="submit"
              disabled={!requestedId}
            >
              Load document
            </button>
          </form>
          {documentsQuery.isSuccess && documents.length === 0 && (
            <p className="mt-3 rounded-xl bg-slate-50 p-4 text-sm text-muted">
              No documents are available to look up yet.
            </p>
          )}

          <DocumentLookupErrorBoundary key={documentId} onReset={reset}>
            <DocumentLookupResult documentId={documentId} />
          </DocumentLookupErrorBoundary>
        </section>
      )}
    </QueryErrorResetBoundary>
  );
}

function DocumentLookupResult({ documentId }: { documentId: string }) {
  const documentQuery = useDocument(documentId);

  if (!documentId) {
    return null;
  }

  return (
    <>
      {documentQuery.isFetching && (
        <p className="mt-4 text-sm text-muted" role="status">
          Loading document...
        </p>
      )}
      {documentQuery.isSuccess && (
        <article className="mt-5 rounded-2xl border border-slate-200 bg-slate-50/70 p-4 sm:p-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <h3 className="font-bold">{documentQuery.data.title}</h3>
            <span className="rounded-full bg-white px-2.5 py-1 text-[10px] font-bold uppercase tracking-wide text-muted">
              {documentQuery.data.source}
            </span>
          </div>
          <p className="mt-2 whitespace-pre-wrap break-words text-sm leading-6 text-muted">
            {documentQuery.data.text}
          </p>
          <p className="mt-3 text-xs text-muted">
            ID: {documentQuery.data.id}
          </p>
        </article>
      )}
    </>
  );
}