import { Chatbot } from "../components/Chatbot";
import { ServerStreamPanel } from "../../playground/ServerStreamPanel";

export default function ChatPage() {
  return (
    <div className="flex flex-col gap-6">
      <header className="rounded-card border border-white/80 bg-white p-6 shadow-card sm:p-8">
        <p className="text-xs font-bold uppercase tracking-[0.16em] text-accent">
          Atlas AI
        </p>
        <div className="mt-2 flex flex-wrap items-end justify-between gap-4">
          <div>
            <h1 className="text-3xl font-bold tracking-tight">Chat</h1>
            <p className="mt-2 max-w-2xl text-sm leading-6 text-muted">
              Ask for practical support guidance. Use standard replies or
              watch responses arrive live.
            </p>
          </div>
          <span className="inline-flex items-center gap-2 rounded-full bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-positive">
            <span className="size-1.5 rounded-full bg-emerald-500" />
            Assistant ready
          </span>
        </div>
      </header>
      <div className="grid items-start gap-6 2xl:grid-cols-2">
        <Chatbot />
        <ServerStreamPanel />
      </div>
    </div>
  );
}
