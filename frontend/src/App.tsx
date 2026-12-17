import { lazy, Suspense, useState, type ReactNode } from "react";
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
import { DocumentLookupPanel } from "./components/DocumentLookupPanel";
import { DocumentsPanel } from "./components/DocumentsPanel";
import { ServerStreamPanel } from "../playground/ServerStreamPanel";
import { useDocument } from "./hooks/useDocuments";
import { AuthProvider, useAuth } from "./auth";

const ChatPage = lazy(() => import("./pages/ChatPage"));
const TicketAgentPage = lazy(() => import("./pages/TicketAgentPage"));
const PerformancePage = lazy(() =>
  import("../playground/PerformancePage").then(({ PerformancePage: page }) => ({
    default: page,
  })),
);

const workspaceLinks = [
  { to: "/", label: "Home", icon: "home" },
  { to: "/documents", label: "Knowledge base", icon: "documents" },
  { to: "/chat", label: "AI assistant", icon: "chat" },
  { to: "/tickets", label: "Ticket reviews", icon: "tickets" },
  { to: "/performance", label: "Performance", icon: "performance" },
] as const;

function NavigationIcon({ name }: { name: string }) {
  const commonProps = {
    "aria-hidden": true as const,
    className: "size-[18px] shrink-0",
    fill: "none",
    stroke: "currentColor",
    strokeLinecap: "round" as const,
    strokeLinejoin: "round" as const,
    strokeWidth: 1.7,
    viewBox: "0 0 24 24",
  };

  switch (name) {
    case "home":
      return (
        <svg {...commonProps}>
          <path d="m3.5 10 8.5-7 8.5 7v9.5a1 1 0 0 1-1 1h-5v-6h-5v6h-5a1 1 0 0 1-1-1z" />
        </svg>
      );
    case "documents":
      return (
        <svg {...commonProps}>
          <path d="M7 3.75h7l4 4v12.5H7a2 2 0 0 1-2-2v-12.5a2 2 0 0 1 2-2Z" />
          <path d="M14 4v4h4M8.5 12h7M8.5 16h7" />
        </svg>
      );
    case "chat":
      return (
        <svg {...commonProps}>
          <path d="M20 11.5a7.5 7.5 0 0 1-7.5 7.5H6l-3 2v-9.5a7.5 7.5 0 1 1 17 0Z" />
          <path d="M8 11.5h8M8 8.5h5" />
        </svg>
      );
    case "tickets":
      return (
        <svg {...commonProps}>
          <path d="M5 4.5h14a1.5 1.5 0 0 1 1.5 1.5v3a3 3 0 0 0 0 6v3a1.5 1.5 0 0 1-1.5 1.5H5A1.5 1.5 0 0 1 3.5 18v-3a3 3 0 0 0 0-6V6A1.5 1.5 0 0 1 5 4.5Z" />
          <path d="M9 8h6M9 12h6M9 16h3" />
        </svg>
      );
    default:
      return (
        <svg {...commonProps}>
          <path d="M4 19V5M4 19h17M8 15l4-4 3 2 5-6" />
          <path d="M16 7h4v4" />
        </svg>
      );
  }
}

function WorkspaceNavigation({
  ariaLabel = "Main navigation",
  onNavigate,
}: {
  ariaLabel?: string;
  onNavigate?: () => void;
}) {
  return (
    <nav aria-label={ariaLabel}>
      <p className="mb-3 px-3 text-[10px] font-bold uppercase tracking-[0.18em] text-slate-400">
        Workspace
      </p>
      <div className="space-y-1">
        {workspaceLinks.map((item) => (
          <NavLink
            className={({ isActive }) =>
              `group flex items-center gap-3 rounded-xl px-3 py-2.5 text-[13px] font-semibold transition ${
                isActive
                  ? "bg-accent-soft text-accent shadow-sm shadow-indigo-100/70"
                  : "text-slate-600 hover:bg-slate-50 hover:text-ink"
              }`
            }
            end={item.to === "/"}
            key={item.to}
            onClick={onNavigate}
            to={item.to}
          >
            <NavigationIcon name={item.icon} />
            {item.label}
            {item.to === "/tickets" && (
              <span className="ml-auto rounded-full bg-white px-2 py-0.5 text-[10px] font-bold text-muted shadow-sm">
                Review
              </span>
            )}
          </NavLink>
        ))}
      </div>
    </nav>
  );
}

function AppLayout() {
  const { isAuthenticated, signOut } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const pageTitle =
    location.pathname === "/"
      ? "Home"
      : location.pathname.startsWith("/documents/")
        ? "Document details"
        : (workspaceLinks.find((item) => item.to === location.pathname)?.label ??
          "Atlas workspace");

  function handleSignOut() {
    signOut();
    setMobileMenuOpen(false);
    navigate("/", { replace: true });
  }

  return (
    <div className="min-h-screen text-ink">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-[264px] flex-col border-r border-slate-200/80 bg-white/90 px-5 py-6 backdrop-blur-xl lg:flex">
        <Link className="flex items-center gap-3 px-2" to="/">
          <span className="grid size-10 place-items-center rounded-2xl bg-gradient-to-br from-indigo-500 to-violet-600 text-lg font-black text-white shadow-lg shadow-indigo-200">
            A
          </span>
          <span>
            <span className="block text-[15px] font-extrabold tracking-tight text-ink">
              Atlas
            </span>
            <span className="block text-[10px] font-semibold uppercase tracking-[0.16em] text-muted">
              Support workspace
            </span>
          </span>
        </Link>

        <div className="mt-10">
          <WorkspaceNavigation ariaLabel="Workspace navigation" />
        </div>

        <div className="mt-auto rounded-2xl bg-slate-50 p-4">
          <div className="flex items-center gap-2 text-xs font-bold text-ink">
            <span className="size-2 rounded-full bg-emerald-500" />
            Workspace ready
          </div>
          <p className="mt-2 text-xs leading-5 text-muted">
            Your support tools and knowledge are together in one place.
          </p>
          <Link
            className="mt-3 inline-flex text-xs font-bold text-accent hover:underline"
            to="/documents"
          >
            Explore knowledge base <span className="ml-1">→</span>
          </Link>
        </div>
        <p className="px-2 pt-5 text-[10px] font-medium text-slate-400">
          ATLAS SUPPORT · WORKSPACE
        </p>
      </aside>

      <div className="min-h-screen lg:pl-[264px]">
        <header className="sticky top-0 z-20 border-b border-slate-200/70 bg-white/85 backdrop-blur-xl">
          <div className="mx-auto flex h-[68px] max-w-[1440px] items-center gap-4 px-4 sm:px-7 lg:px-10">
            <button
              aria-expanded={mobileMenuOpen}
              aria-label={mobileMenuOpen ? "Close navigation" : "Open navigation"}
              className="grid size-10 place-items-center rounded-xl border border-slate-200 text-ink hover:bg-slate-50 lg:hidden"
              onClick={() => setMobileMenuOpen((open) => !open)}
              type="button"
            >
              <span className="text-xl leading-none">{mobileMenuOpen ? "×" : "☰"}</span>
            </button>
            <Link className="flex items-center gap-2.5 lg:hidden" to="/">
              <span className="grid size-9 place-items-center rounded-xl bg-gradient-to-br from-indigo-500 to-violet-600 text-sm font-black text-white">
                A
              </span>
              <span className="text-sm font-extrabold tracking-tight">Atlas</span>
            </Link>
            <div className="hidden items-center gap-2 text-sm sm:flex">
              <span className="text-muted">Workspace</span>
              <span className="text-slate-300">/</span>
              <span className="font-semibold text-ink">{pageTitle}</span>
            </div>
            <div className="ml-auto flex items-center gap-3">
              <span className="hidden items-center gap-2 rounded-full border border-emerald-100 bg-emerald-50 px-3 py-1.5 text-[11px] font-bold text-positive sm:inline-flex">
                <span className="size-1.5 rounded-full bg-emerald-500" />
                All systems ready
              </span>
              {isAuthenticated ? (
                <div className="flex items-center gap-2">
                  <span className="grid size-9 place-items-center rounded-full bg-indigo-100 text-xs font-bold text-indigo-700">
                    TM
                  </span>
                  <button
                    className="hidden rounded-lg px-3 py-2 text-xs font-semibold text-muted transition hover:bg-slate-100 hover:text-ink sm:inline-flex"
                    onClick={handleSignOut}
                    type="button"
                  >
                    Sign out
                  </button>
                </div>
              ) : (
                <NavLink
                  className="rounded-xl bg-ink px-4 py-2.5 text-xs font-bold text-white transition hover:bg-slate-700"
                  to="/login"
                >
                  Sign in
                </NavLink>
              )}
            </div>
          </div>
          {mobileMenuOpen && (
            <div className="border-t border-slate-100 bg-white px-4 py-4 lg:hidden">
              <WorkspaceNavigation
                ariaLabel="Mobile navigation"
                onNavigate={() => setMobileMenuOpen(false)}
              />
              {isAuthenticated && (
                <button
                  className="mt-4 w-full rounded-xl border border-slate-200 px-3 py-2.5 text-left text-sm font-semibold text-ink"
                  onClick={handleSignOut}
                  type="button"
                >
                  Sign out
                </button>
              )}
            </div>
          )}
        </header>
        <main className="page-enter mx-auto flex w-full max-w-[1440px] flex-col gap-7 px-4 py-6 sm:px-7 sm:py-8 lg:gap-9 lg:px-10 lg:py-10">
          <Outlet />
        </main>
        <footer className="mx-auto flex max-w-[1440px] flex-col gap-2 border-t border-slate-200/70 px-4 py-6 text-xs text-muted sm:flex-row sm:items-center sm:justify-between sm:px-7 lg:px-10">
          <span>Atlas support workspace</span>
          <span>Thoughtful support, clear answers.</span>
        </footer>
      </div>
    </div>
  );
}

function HomePage() {
  return (
    <div className="flex flex-col gap-7">
      <section className="relative isolate overflow-hidden rounded-[1.75rem] bg-gradient-to-br from-slate-950 via-slate-900 to-indigo-950 px-6 py-8 text-white shadow-2xl shadow-indigo-950/10 sm:px-9 sm:py-10 lg:px-12 lg:py-12">
        <div className="absolute -right-14 -top-20 -z-10 size-72 rounded-full bg-indigo-500/20 blur-3xl" />
        <div className="absolute -bottom-36 right-1/4 -z-10 size-72 rounded-full bg-violet-500/15 blur-3xl" />
        <div className="max-w-3xl">
          <span className="inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/10 px-3 py-1.5 text-[11px] font-bold uppercase tracking-[0.13em] text-indigo-100">
            <span className="size-1.5 rounded-full bg-emerald-400" />
            Support operations
          </span>
          <h1 className="mt-5 max-w-2xl text-3xl font-bold tracking-tight sm:text-4xl lg:text-5xl">
            Great support starts with a clearer picture.
          </h1>
          <p className="mt-4 max-w-2xl text-sm leading-7 text-slate-300 sm:text-base">
            Find trusted guidance, get help from Atlas, and review ticket
            responses with a human in the loop.
          </p>
          <div className="mt-7 flex flex-wrap gap-3">
            <Link
              className="rounded-xl bg-white px-4 py-3 text-sm font-bold text-indigo-950 shadow-lg shadow-black/10 transition hover:-translate-y-0.5 hover:bg-indigo-50"
              to="/tickets"
            >
              Review a ticket <span className="ml-2">→</span>
            </Link>
            <Link
              className="rounded-xl border border-white/20 bg-white/5 px-4 py-3 text-sm font-semibold text-white transition hover:bg-white/10"
              to="/documents"
            >
              Explore knowledge base
            </Link>
          </div>
        </div>
        <div className="mt-9 flex flex-wrap items-center gap-x-6 gap-y-3 border-t border-white/10 pt-5 text-xs font-medium text-slate-300">
          <span className="inline-flex items-center gap-2">
            <span className="grid size-5 place-items-center rounded-full bg-emerald-400/15 text-emerald-300">✓</span>
            Human-reviewed answers
          </span>
          <span className="inline-flex items-center gap-2">
            <span className="grid size-5 place-items-center rounded-full bg-indigo-400/15 text-indigo-200">↗</span>
            Saved review progress
          </span>
          <span className="inline-flex items-center gap-2">
            <span className="grid size-5 place-items-center rounded-full bg-violet-400/15 text-violet-200">✦</span>
            Knowledge-led support
          </span>
        </div>
      </section>

      <section aria-labelledby="workspace-tools-title">
        <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
          <div>
            <p className="text-xs font-bold uppercase tracking-[0.15em] text-accent">
              Your workspace
            </p>
            <h2 className="mt-1 text-xl font-bold tracking-tight sm:text-2xl" id="workspace-tools-title">
              Pick up where you need to
            </h2>
          </div>
          <span className="text-xs font-medium text-muted">Tools for your support workflow</span>
        </div>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {[
            {
              to: "/documents",
              icon: "KB",
              label: "Knowledge base",
              title: "Find trusted answers",
              description: "Browse support documents and practical guides.",
              color: "bg-sky-50 text-sky-700",
            },
            {
              to: "/chat",
              icon: "AI",
              label: "Atlas assistant",
              title: "Ask a question",
              description: "Get clear guidance from your configured assistant.",
              color: "bg-indigo-50 text-indigo-700",
            },
            {
              to: "/tickets",
              icon: "TK",
              label: "Ticket workflow",
              title: "Review a response",
              description: "Keep a person in control of ticket answers.",
              color: "bg-violet-50 text-violet-700",
            },
            {
              to: "/performance",
              icon: "↗",
              label: "Workspace health",
              title: "Explore performance",
              description: "Inspect how the interface handles large lists.",
              color: "bg-emerald-50 text-emerald-700",
            },
          ].map((item) => (
            <Link
              className="card-lift group rounded-2xl border border-slate-200/80 bg-white p-5 shadow-card"
              key={item.to}
              to={item.to}
            >
              <div className="flex items-center justify-between">
                <span className={`grid size-11 place-items-center rounded-2xl text-xs font-extrabold ${item.color}`}>
                  {item.icon}
                </span>
                <span className="text-slate-300 transition group-hover:translate-x-1 group-hover:text-accent">↗</span>
              </div>
              <p className="mt-5 text-[10px] font-bold uppercase tracking-[0.14em] text-muted">
                {item.label}
              </p>
              <h3 className="mt-1 text-base font-bold text-ink">{item.title}</h3>
              <p className="mt-2 text-xs leading-5 text-muted">{item.description}</p>
            </Link>
          ))}
        </div>
      </section>

      <ServerStreamPanel />
    </div>
  );
}

function DocumentsPage() {
  return (
    <div className="flex flex-col gap-6">
      <header className="rounded-card border border-white/80 bg-white p-6 shadow-card sm:p-8">
        <p className="text-xs font-bold uppercase tracking-[0.16em] text-accent">
          Knowledge management
        </p>
        <h1 className="mt-2 text-3xl font-bold tracking-tight">Knowledge base</h1>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-muted">
          Browse trusted guides, add a reference, or open a document for more
          detail.
        </p>
      </header>
      <DocumentsPanel linkDocumentTitles />
      <DocumentLookupPanel />
    </div>
  );
}

function DocumentDetailPage() {
  const { docId } = useParams();
  const documentQuery = useDocument(docId ?? "", false);

  return (
    <section className="rounded-card border border-slate-200/80 bg-white p-5 shadow-card sm:p-8">
      <Link className="inline-flex items-center gap-2 text-sm font-semibold text-accent transition hover:gap-3" to="/documents">
        <span aria-hidden="true">←</span> Knowledge base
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
          <p className="mt-6 inline-flex rounded-full bg-accent-soft px-3 py-1.5 text-[10px] font-bold uppercase tracking-[0.14em] text-accent">
            {documentQuery.data.source}
          </p>
          <h1 className="mt-4 text-2xl font-bold tracking-tight sm:text-3xl">{documentQuery.data.title}</h1>
          <div className="mt-6 h-px bg-slate-100" />
          <p className="mt-6 whitespace-pre-wrap break-words text-sm leading-7 text-muted">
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
      <section className="mx-auto w-full max-w-md rounded-card border border-slate-200/80 bg-white p-7 shadow-card sm:p-9">
        <h1 className="text-2xl font-bold">You are signed in</h1>
        <Link className="mt-4 inline-block text-sm font-semibold text-accent hover:underline" to="/chat">
          Continue to chat
        </Link>
      </section>
    );
  }

  return (
    <div className="mx-auto grid w-full max-w-4xl overflow-hidden rounded-[1.75rem] border border-slate-200/80 bg-white shadow-card md:grid-cols-[1.05fr_0.95fr]">
      <section className="relative isolate overflow-hidden bg-gradient-to-br from-slate-950 to-indigo-900 p-7 text-white sm:p-10">
        <div className="absolute -bottom-20 -right-20 -z-10 size-64 rounded-full bg-violet-500/20 blur-3xl" />
        <p className="text-xs font-bold uppercase tracking-[0.16em] text-indigo-200">
          Atlas support workspace
        </p>
        <h1 className="mt-5 text-3xl font-bold tracking-tight">
          Welcome back to better support.
        </h1>
        <p className="mt-4 max-w-sm text-sm leading-6 text-slate-300">
          Keep knowledge, conversations, and ticket reviews moving together.
        </p>
        <div className="mt-10 hidden space-y-3 text-xs font-medium text-slate-300 sm:block">
          <p>✓ Find trusted support guidance</p>
          <p>✓ Continue a saved ticket review</p>
          <p>✓ Get help from the Atlas assistant</p>
        </div>
      </section>
      <section className="p-7 sm:p-10">
        <p className="text-xs font-bold uppercase tracking-[0.16em] text-accent">
          Demo access
        </p>
        <h2 className="mt-2 text-2xl font-bold tracking-tight">Sign in to Atlas</h2>
        <p className="mt-3 text-sm leading-6 text-muted">
          Continue to your support workspace with a demo account.
        </p>
        <button
          aria-label="Sign in with demo account"
          className="mt-7 w-full rounded-xl bg-accent px-4 py-3 text-sm font-bold text-white shadow-lg shadow-indigo-200 transition hover:-translate-y-0.5 hover:bg-indigo-700"
          onClick={handleSignIn}
          type="button"
        >
          Sign in with demo account <span aria-hidden="true" className="ml-2">→</span>
        </button>
        <p className="mt-4 text-xs leading-5 text-muted">
          Demo sign-in uses an in-memory token and is not production
          authentication.
        </p>
      </section>
    </div>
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
    <section className="mx-auto w-full max-w-xl rounded-card border border-slate-200/80 bg-white p-8 text-center shadow-card sm:p-12">
      <span className="mx-auto grid size-14 place-items-center rounded-2xl bg-accent-soft text-xl font-black text-accent">
        404
      </span>
      <h1 className="mt-5 text-2xl font-bold">This page wandered off</h1>
      <p className="mt-2 text-sm leading-6 text-muted">
        The address may have changed, but your workspace is still here.
      </p>
      <Link className="mt-6 inline-flex rounded-xl bg-accent px-4 py-2.5 text-sm font-bold text-white hover:bg-indigo-700" to="/">
        Return to overview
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
          path="tickets"
          element={
            <Suspense
              fallback={
                <p className="rounded-card bg-panel p-6 text-sm text-muted" role="status">
                  Loading ticket review...
                </p>
              }
            >
              <TicketAgentPage />
            </Suspense>
          }
        />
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
