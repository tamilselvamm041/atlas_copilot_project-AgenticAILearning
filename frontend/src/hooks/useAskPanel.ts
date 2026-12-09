import { useReducer, useRef } from "react";
import { apiClient } from "../api";

export type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
};

export type ChatTransport = (messages: ChatMessage[]) => Promise<string>;

type AskPanelState = {
  messages: ChatMessage[];
  draft: string;
  status: "idle" | "sending" | "success" | "error";
  error: string | null;
  pendingMessageId: string | null;
};

type AskPanelAction =
  | { type: "draft_changed"; draft: string }
  | { type: "send_started"; message: ChatMessage }
  | { type: "send_succeeded"; messageId: string; reply: string }
  | {
      type: "send_failed";
      messageId: string;
      error: string;
      draft: string;
    };

const initialState: AskPanelState = {
  messages: [],
  draft: "",
  status: "idle",
  error: null,
  pendingMessageId: null,
};

function askPanelReducer(
  state: AskPanelState,
  action: AskPanelAction,
): AskPanelState {
  switch (action.type) {
    case "draft_changed":
      return {
        ...state,
        draft: action.draft,
        status: state.status === "error" ? "idle" : state.status,
        error: null,
      };
    case "send_started":
      return {
        ...state,
        messages: [...state.messages, action.message],
        draft: "",
        status: "sending",
        error: null,
        pendingMessageId: action.message.id,
      };
    case "send_succeeded":
      if (state.pendingMessageId !== action.messageId) {
        return state;
      }

      return {
        ...state,
        messages: [
          ...state.messages,
          {
            id: crypto.randomUUID(),
            role: "assistant",
            content: action.reply,
          },
        ],
        draft: "",
        status: "success",
        pendingMessageId: null,
      };
    case "send_failed":
      if (state.pendingMessageId !== action.messageId) {
        return state;
      }

      return {
        ...state,
        messages: state.messages.filter(
          (message) => message.id !== action.messageId,
        ),
        draft: action.draft,
        status: "error",
        error: action.error,
        pendingMessageId: null,
      };
  }
}

async function sendChatRequest(messages: ChatMessage[]): Promise<string> {
  const { data, error, response } = await apiClient.POST("/api/chat", {
    body: {
      messages: messages.slice(-30).map(({ role, content }) => ({
        role,
        content,
      })),
    },
  });

  if (error) {
    const detail = "detail" in error ? error.detail : undefined;
    throw new Error(
      typeof detail === "string"
        ? detail
        : `The chat request failed (HTTP ${response.status}).`,
    );
  }

  const reply = data?.reply;
  if (typeof reply !== "string" || !reply.trim()) {
    throw new Error("The chat service returned an empty reply.");
  }

  return reply.trim();
}

export function useAskPanel(transport: ChatTransport = sendChatRequest) {
  const [state, dispatch] = useReducer(askPanelReducer, initialState);
  const isSendingRef = useRef(false);

  function setDraft(draft: string) {
    dispatch({ type: "draft_changed", draft });
  }

  async function submit(question: string) {
    if (isSendingRef.current) {
      return;
    }

    const message: ChatMessage = {
      id: crypto.randomUUID(),
      role: "user",
      content: question.trim(),
    };
    const draftToRestore = state.draft;
    const nextMessages = [...state.messages, message];

    isSendingRef.current = true;
    dispatch({ type: "send_started", message });

    try {
      const reply = await transport(nextMessages);
      dispatch({ type: "send_succeeded", messageId: message.id, reply });
    } catch (requestError) {
      dispatch({
        type: "send_failed",
        messageId: message.id,
        error:
          requestError instanceof Error
            ? requestError.message
            : "Could not reach the chat service. Please try again.",
        draft: draftToRestore,
      });
    } finally {
      isSendingRef.current = false;
    }
  }

  return { state, setDraft, submit };
}
