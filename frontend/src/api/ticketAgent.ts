import { apiClient } from "../api";
import type { components } from "./schema";

export type TicketAgentResponse = components["schemas"]["TicketAgentResponse"];
export type TicketApproval = components["schemas"]["TicketApproval"];
export type StartTicketAgentRequest =
  components["schemas"]["TicketAgentStartRequest"];

function errorMessage(error: unknown, fallback: string): string {
  if (
    typeof error === "object" &&
    error !== null &&
    "detail" in error &&
    typeof error.detail === "string"
  ) {
    return error.detail;
  }
  return fallback;
}

export async function startTicketAgent(
  body: StartTicketAgentRequest,
): Promise<TicketAgentResponse> {
  const { data, error, response } = await apiClient.POST("/api/tickets/agent", {
    body,
  });
  if (error) {
    throw new Error(
      errorMessage(error, `Ticket agent request failed (HTTP ${response.status}).`),
    );
  }
  if (!data) {
    throw new Error("The ticket agent returned an empty response.");
  }
  return data;
}

export async function getTicketAgentThread(
  threadId: string,
  signal?: AbortSignal,
): Promise<TicketAgentResponse> {
  const { data, error, response } = await apiClient.GET(
    "/api/tickets/agent/{thread_id}",
    {
      params: { path: { thread_id: threadId } },
      signal,
    },
  );
  if (error) {
    throw new Error(
      errorMessage(error, `Could not restore ticket review (HTTP ${response.status}).`),
    );
  }
  if (!data) {
    throw new Error("The ticket agent returned an empty response.");
  }
  return data;
}

export async function resumeTicketAgent(
  threadId: string,
  feedback: string,
): Promise<TicketAgentResponse> {
  const { data, error, response } = await apiClient.POST(
    "/api/tickets/agent/{thread_id}/feedback",
    {
      params: { path: { thread_id: threadId } },
      body: { feedback },
    },
  );
  if (error) {
    throw new Error(
      errorMessage(error, `Could not submit review (HTTP ${response.status}).`),
    );
  }
  if (!data) {
    throw new Error("The ticket agent returned an empty response.");
  }
  return data;
}
