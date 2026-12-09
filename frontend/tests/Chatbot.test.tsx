import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Chatbot } from "../src/components/Chatbot";
import type { ChatTransport } from "../src/hooks/useAskPanel";

afterEach(() => {
  vi.unstubAllGlobals();
});

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((resolvePromise, rejectPromise) => {
    resolve = resolvePromise;
    reject = rejectPromise;
  });

  return { promise, resolve, reject };
}

describe("Chatbot", () => {
  it("sends chat requests directly to the backend", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
      new Response(JSON.stringify({ reply: "Reconnect to the VPN." }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    render(<Chatbot />);

    await user.type(
      screen.getByRole("textbox", { name: "Your question for Atlas" }),
      "How do I reset my VPN?",
    );
    await user.click(screen.getByRole("button", { name: "Send" }));

    expect(await screen.findByText("Reconnect to the VPN.")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledOnce();
    const request = fetchMock.mock.calls[0][0];
    expect(request).toBeInstanceOf(Request);
    expect(request instanceof Request ? request.url : request).toBe(
      "http://127.0.0.1:8000/api/chat",
    );
  });

  it("adds the question optimistically and displays the successful reply", async () => {
    const user = userEvent.setup();
    const request = deferred<string>();
    const transport: ChatTransport = vi.fn(() => request.promise);
    render(<Chatbot transport={transport} />);

    await user.type(
      screen.getByRole("textbox", { name: "Your question for Atlas" }),
      "How do I reset my VPN?",
    );
    await user.click(screen.getByRole("button", { name: "Send" }));

    expect(transport).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("listitem")).toHaveTextContent(
      "How do I reset my VPN?",
    );
    expect(
      screen.getByRole("textbox", { name: "Your question for Atlas" }),
    ).toHaveValue("");
    expect(screen.getByRole("status")).toHaveTextContent("Atlas is thinking");
    expect(screen.getByRole("button", { name: "Sending..." })).toBeDisabled();

    request.resolve("Reconnect to the VPN.");

    expect(
      await screen.findByText("Reconnect to the VPN."),
    ).toBeInTheDocument();
    expect(screen.getByText("Atlas replied below.")).toBeInTheDocument();
    expect(
      screen.getByRole("textbox", { name: "Your question for Atlas" }),
    ).toHaveValue("");
  });

  it("rolls back a failed optimistic message and restores the original draft", async () => {
    const user = userEvent.setup();
    const request = deferred<string>();
    const transport: ChatTransport = vi.fn(() => request.promise);
    render(<Chatbot transport={transport} />);
    const textbox = screen.getByRole("textbox", {
      name: "Your question for Atlas",
    });

    await user.type(textbox, "  Help me please  ");
    await user.click(screen.getByRole("button", { name: "Send" }));

    expect(screen.getByRole("listitem")).toHaveTextContent("Help me please");
    expect(textbox).toHaveValue("");
    request.reject(new Error("Service unavailable."));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Service unavailable.",
    );
    expect(screen.queryByRole("listitem")).not.toBeInTheDocument();
    expect(textbox).toHaveValue("  Help me please  ");
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Your draft is still here.",
    );
  });

  it("validates a blank or too-short question without sending it", async () => {
    const user = userEvent.setup();
    const transport: ChatTransport = vi.fn().mockResolvedValue("A reply");
    render(<Chatbot transport={transport} />);

    await user.click(screen.getByRole("button", { name: "Send" }));
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Enter a question before sending.",
    );

    const textbox = screen.getByRole("textbox", {
      name: "Your question for Atlas",
    });
    await user.type(textbox, "No");
    await user.click(screen.getByRole("button", { name: "Send" }));

    expect(screen.getByRole("alert")).toHaveTextContent(
      "Your question must be at least 3 characters.",
    );
    expect(transport).not.toHaveBeenCalled();
  });

  it("does not start a second request while one is already in flight", async () => {
    const user = userEvent.setup();
    const request = deferred<string>();
    const transport: ChatTransport = vi.fn(() => request.promise);
    render(<Chatbot transport={transport} />);

    await user.type(
      screen.getByRole("textbox", { name: "Your question for Atlas" }),
      "Please help",
    );
    const form = screen.getByRole("textbox", {
      name: "Your question for Atlas",
    }).closest("form");
    if (!form) {
      throw new Error("Chat form was not rendered.");
    }

    fireEvent.submit(form);
    fireEvent.submit(form);

    await waitFor(() => expect(transport).toHaveBeenCalledTimes(1));
    request.resolve("Done.");
    expect(await screen.findByText("Done.")).toBeInTheDocument();
  });
});
