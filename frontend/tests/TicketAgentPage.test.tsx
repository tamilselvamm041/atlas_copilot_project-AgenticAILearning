import { cleanup, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";
import { renderApp } from "./renderApp";
import { server } from "./server";

const apiBaseUrl = "http://127.0.0.1:8000";
const threadStorageKey = "atlas-ticket-agent-thread-id";

function awaitingApproval(ticketFound: boolean) {
  return {
    thread_id: "ticket-ui-thread",
    status: "awaiting_approval",
    approval: {
      type: "ticket_answer_approval",
      ticket_id: ticketFound ? "T-1042" : "T-9999",
      question: "How much time remains on my ticket?",
      ticket_found: ticketFound,
      draft_answer: ticketFound
        ? "T-1042 is open. Approximately 280 SLA minutes remain."
        : "I couldn't find T-9999 in the sample records.",
      instructions: ticketFound
        ? "Reply 'approve' to send this answer."
        : "Provide verified ticket details or reject the response.",
    },
    answer: null,
  };
}

afterEach(() => {
  cleanup();
  window.localStorage.removeItem(threadStorageKey);
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("ticket agent UI", () => {
  it("restores a pending review after reload and submits approval", async () => {
    const user = userEvent.setup();
    const requestBodies: unknown[] = [];
    vi.stubGlobal("crypto", { randomUUID: () => "ticket-ui-thread" });
    server.use(
      http.post(`${apiBaseUrl}/api/tickets/agent`, async ({ request }) => {
        requestBodies.push(await request.json());
        return HttpResponse.json(awaitingApproval(true));
      }),
      http.get(`${apiBaseUrl}/api/tickets/agent/:thread_id`, () =>
        HttpResponse.json(awaitingApproval(true)),
      ),
      http.post(
        `${apiBaseUrl}/api/tickets/agent/:thread_id/feedback`,
        async ({ request, params }) => {
          expect(params.thread_id).toBe("ticket-ui-thread");
          expect(await request.json()).toEqual({ feedback: "approve" });
          return HttpResponse.json({
            thread_id: "ticket-ui-thread",
            status: "completed",
            approval: null,
            answer: "T-1042 is open. Approximately 280 SLA minutes remain.",
          });
        },
      ),
    );

    const firstPage = renderApp("/tickets");
    await user.click(
      await screen.findByRole("button", { name: "Look up and draft answer" }),
    );
    expect(await screen.findByRole("heading", { name: "Review the proposed answer" })).toBeVisible();
    expect(requestBodies).toEqual([
      {
        thread_id: "ticket-ui-thread",
        ticket_id: "T-1042",
        question: "How much time remains on my ticket?",
      },
    ]);
    expect(window.localStorage.getItem(threadStorageKey)).toBe("ticket-ui-thread");

    firstPage.unmount();
    renderApp("/tickets");
    expect(
      await screen.findByRole("heading", { name: "Review the proposed answer" }),
    ).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Approve and send" }));

    expect(
      await screen.findByRole("heading", { name: "Response" }),
    ).toBeVisible();
    expect(
      screen.getByText("T-1042 is open. Approximately 280 SLA minutes remain."),
    ).toBeVisible();
  });

  it("requests human-provided details for an unknown ticket", async () => {
    const user = userEvent.setup();
    vi.stubGlobal("crypto", { randomUUID: () => "unknown-ticket-thread" });
    server.use(
      http.post(`${apiBaseUrl}/api/tickets/agent`, () =>
        HttpResponse.json(awaitingApproval(false)),
      ),
      http.get(`${apiBaseUrl}/api/tickets/agent/:thread_id`, () =>
        HttpResponse.json(awaitingApproval(false)),
      ),
      http.post(
        `${apiBaseUrl}/api/tickets/agent/:thread_id/feedback`,
        async ({ request }) => {
          const body = await request.json();
          expect(body).toEqual({
            feedback: "Verified: ticket is open with priority P2.",
          });
          return HttpResponse.json({
            thread_id: "unknown-ticket-thread",
            status: "completed",
            approval: null,
            answer:
              "T-9999 is not in the local sample records. Human-provided details: Verified: ticket is open with priority P2.",
          });
        },
      ),
    );

    renderApp("/tickets");
    await user.click(
      await screen.findByRole("button", { name: "Look up and draft answer" }),
    );

    expect(
      await screen.findByText(/not found in the demo data/i),
    ).toBeVisible();
    expect(
      screen.queryByRole("button", { name: "Approve and send" }),
    ).not.toBeInTheDocument();

    await user.type(
      screen.getByRole("textbox", { name: "Verified ticket details" }),
      "Verified: ticket is open with priority P2.",
    );
    await user.click(
      screen.getByRole("button", { name: "Submit verified details" }),
    );

    expect(
      await screen.findByText(/Human-provided details: Verified: ticket is open with priority P2\./),
    ).toBeVisible();
  });
});
