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
          className="rounded-card border border-negative/20 bg-panel p-5 shadow-card sm:p-7"
          aria-labelledby="document-lookup-title"
        >
          <h2 id="document-lookup-title" className="text-xl font-bold">
            Document lookup
          </h2>
          <p className="mt-3 text-sm text-negative" role="alert">
            {message}
          </p>
          <button
            className="mt-4 rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-white"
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
          className="rounded-card border border-slate-200/80 bg-panel p-5 shadow-card sm:p-7"
          aria-labelledby="document-lookup-title"
        >
          <p className="text-xs font-bold uppercase tracking-[0.16em] text-accent">
            Try it 4 · Cancel and recover
          </p>
          <h2 id="document-lookup-title" className="mt-1 text-xl font-bold">
            Document lookup
          </h2>
          <p className="mt-1 text-sm text-muted">
            Load one document by ID. Submitting another ID cancels the previous
            request, and requests time out after 3 seconds.
          </p>

          <form className="mt-5 flex flex-wrap gap-3" onSubmit={handleSubmit}>
            <label className="grid min-w-56 flex-1 gap-1 text-sm font-medium">
              Select a document
              <select
                className="rounded-lg border border-slate-300 bg-white px-3 py-2 font-normal"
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
              className="self-end rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:opacity-60"
              type="submit"
              disabled={!requestedId}
            >
              Load document
            </button>
          </form>
          {documentsQuery.isSuccess && documents.length === 0 && (
            <p className="mt-3 text-sm text-muted">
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
        <article className="mt-5 rounded-xl border border-slate-200 bg-white p-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <h3 className="font-semibold">{documentQuery.data.title}</h3>
            <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs text-muted">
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