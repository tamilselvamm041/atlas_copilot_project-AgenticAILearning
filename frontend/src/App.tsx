import { lazy, Suspense, type ReactNode } from "react";
import {
  BrowserRouter,
  Link,
  NavLink,
  Navigate,
  Outlet,
  Route,
  Routes,
  useLocation,
  useNavigate,
  useParams,
} from "react-router-dom";
import { Chatbot } from "./components/Chatbot";
import { DocumentLookupPanel } from "./components/DocumentLookupPanel";
import { DocumentsPanel } from "./components/DocumentsPanel";
import { ServerStreamPanel } from "../playground/ServerStreamPanel";
import { useDocument } from "./hooks/useDocuments";
import { AuthProvider, useAuth } from "./auth";
import { ConditionalRendering } from "../playground/ConditionalRendering";

const ChatPage = lazy(() => import("./pages/ChatPage"));
const PerformancePage = lazy(() =>
  import("../playground/PerformancePage").then(({ PerformancePage: page }) => ({
    default: page,
  })),
);

function AppLayout() {
  const { isAuthenticated, signOut } = useAuth();
  const navigate = useNavigate();

  function handleSignOut() {
    signOut();
    navigate("/", { replace: true });
  }

  return (
    <div className="min-h-screen bg-surface px-4 py-6 text-ink sm:px-6">
      <header className="mx-auto mb-6 flex max-w-5xl flex-wrap items-center justify-between gap-4 rounded-2xl border border-white/80 bg-white p-4 shadow-card sm:px-6">
        <Link className="font-bold tracking-tight text-ink" to="/">
          Atlas support assistant
        </Link>
        <nav className="flex flex-wrap items-center gap-2" aria-label="Main navigation">
          <NavLink
            className={({ isActive }) =>
              `rounded-lg px-3 py-2 text-sm font-medium ${isActive ? "bg-accent-soft text-accent" : "text-muted hover:bg-slate-50"}`
            }
            end
            to="/"
          >
            Home
          </NavLink>
          <NavLink
            className={({ isActive }) =>
              `rounded-lg px-3 py-2 text-sm font-medium ${isActive ? "bg-accent-soft text-accent" : "text-muted hover:bg-slate-50"}`
            }
            to="/documents"
          >
            Documents
          </NavLink>
          <NavLink
            className={({ isActive }) =>
              `rounded-lg px-3 py-2 text-sm font-medium ${isActive ? "bg-accent-soft text-accent" : "text-muted hover:bg-slate-50"}`
            }
            to="/chat"
          >
            Chat
          </NavLink>
          <NavLink
            className={({ isActive }) =>
              `rounded-lg px-3 py-2 text-sm font-medium ${isActive ? "bg-accent-soft text-accent" : "text-muted hover:bg-slate-50"}`
            }
            to="/performance"
          >
            Performance
          </NavLink>
          {isAuthenticated ? (
            <button
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm font-medium text-ink"
              onClick={handleSignOut}
              type="button"
            >
              Sign out
            </button>
          ) : (
            <NavLink
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm font-medium text-ink"
              to="/login"
            >
              Sign in
            </NavLink>
          )}
        </nav>
      </header>
      <main className="mx-auto flex max-w-5xl flex-col gap-6 pb-10">
        <Outlet />
      </main>
    </div>
  );
}

function HomePage() {
  return (
    <>
      <header className="overflow-hidden rounded-card border border-white/80 bg-gradient-to-br from-white via-white to-accent-soft p-6 shadow-card sm:p-9">
        <div className="flex items-start gap-4 sm:gap-6">
          <div className="grid size-12 shrink-0 place-items-center rounded-2xl bg-accent text-lg font-black text-white shadow-lg shadow-accent/20 sm:size-14">
            A
          </div>
          <div>
            <p className="text-xs font-bold uppercase tracking-[0.18em] text-accent">
              Frontend playground · React foundations
            </p>
            <h1 className="mt-2 text-3xl font-bold tracking-tight sm:text-4xl">
              Atlas support assistant
            </h1>
            <p className="mt-3 max-w-2xl text-sm leading-6 text-muted sm:text-base">
              Ask a question and get a helpful response from your configured AI
              model.
            </p>
            <p className="mt-3 text-sm font-medium text-ink/70">
              Hello Tamil!!!
            </p>
          </div>
        </div>
      </header>
      <DocumentsPanel />
      <DocumentLookupPanel />
      <ServerStreamPanel />
      <Chatbot />
      <ConditionalRendering />
    </>
  );
}

function DocumentsPage() {
  return (
    <>
      <div>
        <h1 className="text-2xl font-bold">Documents</h1>
        <p className="mt-1 text-sm text-muted">
          Browse your documents and open an item for its details.
        </p>
      </div>
      <DocumentsPanel linkDocumentTitles />
    </>
  );
}

function DocumentDetailPage() {
  const { docId } = useParams();
  const documentQuery = useDocument(docId ?? "", false);

  return (
    <section className="rounded-card border border-slate-200/80 bg-panel p-5 shadow-card sm:p-7">
      <Link className="text-sm font-semibold text-accent hover:underline" to="/documents">
        ← Back to documents
      </Link>
      {documentQuery.isPending && (
        <p className="mt-5 text-sm text-muted" role="status">
          Loading document...
        </p>
      )}
      {documentQuery.isError && (
        <p className="mt-5 text-sm text-negative" role="alert">
          {documentQuery.error.message}
        </p>
      )}
      {documentQuery.isSuccess && (
        <article className="mt-5">
          <p className="text-xs font-bold uppercase tracking-[0.16em] text-accent">
            {documentQuery.data.source}
          </p>
          <h1 className="mt-2 text-2xl font-bold">{documentQuery.data.title}</h1>
          <p className="mt-4 whitespace-pre-wrap break-words text-sm leading-7 text-muted">
            {documentQuery.data.text || "This document has no text content."}
          </p>
        </article>
      )}
    </section>
  );
}

function LoginPage() {
  const { isAuthenticated, signIn } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const redirectState = location.state as
    | {
        from?: {
          pathname?: unknown;
          search?: unknown;
          hash?: unknown;
        };
      }
    | null;
  const from = redirectState?.from;
  const returnTo =
    typeof from?.pathname === "string" &&
    from.pathname.startsWith("/") &&
    !from.pathname.startsWith("//")
      ? `${from.pathname}${typeof from.search === "string" ? from.search : ""}${typeof from.hash === "string" ? from.hash : ""}`
      : "/";

  function handleSignIn() {
    signIn();
    navigate(returnTo, { replace: true });
  }

  if (isAuthenticated) {
    return (
      <section className="mx-auto w-full max-w-md rounded-card border border-slate-200/80 bg-panel p-6 shadow-card sm:p-8">
        <h1 className="text-2xl font-bold">You are signed in</h1>
        <Link className="mt-4 inline-block text-sm font-semibold text-accent hover:underline" to="/chat">
          Continue to chat
        </Link>
      </section>
    );
  }

  return (
    <section className="mx-auto w-full max-w-md rounded-card border border-slate-200/80 bg-panel p-6 shadow-card sm:p-8">
      <p className="text-xs font-bold uppercase tracking-[0.16em] text-accent">
        Demo authentication
      </p>
      <h1 className="mt-2 text-2xl font-bold">Sign in to Atlas</h1>
      <p className="mt-2 text-sm leading-6 text-muted">
        This learning demo creates an in-memory token. It is not production
        authentication.
      </p>
      <button
        className="mt-6 w-full rounded-lg bg-accent px-4 py-3 text-sm font-semibold text-white hover:bg-blue-700"
        onClick={handleSignIn}
        type="button"
      >
        Sign in with demo account
      </button>
    </section>
  );
}

function RequireAuth({ children }: { children: ReactNode }) {
  const { isAuthenticated } = useAuth();
  const location = useLocation();

  if (!isAuthenticated) {
    return <Navigate replace to="/login" state={{ from: location }} />;
  }

  return children;
}

function NotFoundPage() {
  return (
    <section className="rounded-card border border-slate-200/80 bg-panel p-6 shadow-card">
      <h1 className="text-xl font-bold">Page not found</h1>
      <Link className="mt-3 inline-block text-sm font-semibold text-accent hover:underline" to="/">
        Return home
      </Link>
    </section>
  );
}

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<HomePage />} />
        <Route path="documents" element={<DocumentsPage />} />
        <Route path="documents/:docId" element={<DocumentDetailPage />} />
        <Route
          path="performance"
          element={
            <Suspense
              fallback={
                <p className="rounded-card bg-panel p-6 text-sm text-muted" role="status">
                  Loading performance demo...
                </p>
              }
            >
              <PerformancePage />
            </Suspense>
          }
        />
        <Route path="login" element={<LoginPage />} />
        <Route
          path="chat"
          element={
            <RequireAuth>
              <Suspense
                fallback={
                  <p className="rounded-card bg-panel p-6 text-sm text-muted" role="status">
                    Loading chat...
                  </p>
                }
              >
                <ChatPage />
              </Suspense>
            </RequireAuth>
          }
        />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </AuthProvider>
  );
}
