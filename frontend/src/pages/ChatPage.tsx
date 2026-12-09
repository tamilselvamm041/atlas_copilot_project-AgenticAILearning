import { Chatbot } from "../components/Chatbot";
import { ServerStreamPanel } from "../../playground/ServerStreamPanel";

export default function ChatPage() {
  return (
    <>
      <div>
        <h1 className="text-2xl font-bold">Chat</h1>
        <p className="mt-1 text-sm text-muted">
          This route requires the demo sign-in. API requests include its bearer
          token.
        </p>
      </div>
      <ServerStreamPanel />
      <Chatbot />
    </>
  );
}
