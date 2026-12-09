import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ServerStreamPanel } from "../playground/ServerStreamPanel";

afterEach(() => {
  vi.unstubAllGlobals();
});

function makeSseResponse(...frames: string[]) {
  const encoder = new TextEncoder();
  return new Response(
    new ReadableStream({
      start(controller) {
        for (const frame of frames) {
          controller.enqueue(encoder.encode(frame));
        }
        controller.close();
      },
    }),
    { status: 200, headers: { "Content-Type": "text/event-stream" } },
  );
}

describe("ServerStreamPanel", () => {
  it("renders streamed tokens and completion feedback", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
      makeSseResponse(
        'event: token\ndata: {"text":"Hello"}\n\n',
        'event: token\ndata: {"text":" world"}\n\n',
        'event: done\ndata: {"message":"Stream complete."}\n\n',
      ),
    );
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    render(<ServerStreamPanel />);
    await user.type(screen.getByLabelText("Your message"), "VPN drops daily");
    await user.click(screen.getByRole("button", { name: "Stream" }));

    expect(await screen.findByText("VPN drops daily")).toBeVisible();
    expect(screen.getByText("You")).toBeVisible();
    expect(screen.getByText("Atlas")).toBeVisible();
    expect(await screen.findByText("Hello world")).toBeVisible();
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Stream completed successfully.",
    );
    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/api/chat/stream",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          messages: [{ role: "user", content: "VPN drops daily" }],
        }),
      }),
    );
  });

  it("keeps earlier turns when another message is streamed", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(
        makeSseResponse(
          'event: token\ndata: {"text":"First response"}\n\n',
          'event: done\ndata: {"message":"Stream complete."}\n\n',
        ),
      )
      .mockResolvedValueOnce(
        makeSseResponse(
          'event: token\ndata: {"text":"Second response"}\n\n',
          'event: done\ndata: {"message":"Stream complete."}\n\n',
        ),
      );
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    render(<ServerStreamPanel />);
    const input = screen.getByLabelText("Your message");
    await user.type(input, "First question");
    await user.click(screen.getByRole("button", { name: "Stream" }));
    expect(await screen.findByText("First response")).toBeVisible();

    await user.type(input, "Second question");
    await user.click(screen.getByRole("button", { name: "Stream" }));

    expect(await screen.findByText("Second response")).toBeVisible();
    expect(screen.getByText("First question")).toBeVisible();
    expect(screen.getByText("First response")).toBeVisible();
    expect(screen.getByText("Second question")).toBeVisible();
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(fetchMock.mock.calls[1][1]?.body).toBe(
      JSON.stringify({
        messages: [
          { role: "user", content: "First question" },
          { role: "assistant", content: "First response" },
          { role: "user", content: "Second question" },
        ],
      }),
    );
  });

  it("parses SSE events split across network chunks", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>().mockResolvedValue(
        makeSseResponse(
          "event: tok",
          'en\ndata: {"text":"Split ',
          'frame"}\n\n',
          'event: done\ndata: {"message":"Response complete."}\n\n',
        ),
      ),
    );
    const user = userEvent.setup();

    render(<ServerStreamPanel />);
    await user.type(screen.getByLabelText("Your message"), "Split the event");
    await user.click(screen.getByRole("button", { name: "Stream" }));

    expect(await screen.findByText("Split frame")).toBeVisible();
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Stream completed successfully.",
    );
  });

  it("shows a live chunk count while the response is still streaming", async () => {
    let streamController: ReadableStreamDefaultController<Uint8Array> | undefined;
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
      new Response(
        new ReadableStream<Uint8Array>({
          start(controller) {
            streamController = controller;
          },
        }),
        { status: 200, headers: { "Content-Type": "text/event-stream" } },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    render(<ServerStreamPanel />);
    await user.type(screen.getByLabelText("Your message"), "Show progress");
    await user.click(screen.getByRole("button", { name: "Stream" }));
    expect(await screen.findByText("Thinking...")).toBeVisible();

    await act(async () => {
      streamController?.enqueue(
        new TextEncoder().encode('event: token\ndata: {"text":"First"}\n\n'),
      );
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Connecting to Atlas... · 1 chunk received",
    );

    await act(async () => {
      streamController?.enqueue(
        new TextEncoder().encode(
          'event: token\ndata: {"text":" word"}\n\nevent: done\ndata: {"message":"Response complete."}\n\n',
        ),
      );
      streamController?.close();
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
    expect(await screen.findByText("First word")).toBeVisible();
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Stream completed successfully.",
    );
  });

  it("preserves partial output when the server sends an error event", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>().mockResolvedValue(
        makeSseResponse(
          'event: token\ndata: {"text":"Partial"}\n\n',
          'event: error\ndata: {"message":"The AI provider could not complete the response."}\n\n',
        ),
      ),
    );
    const user = userEvent.setup();

    render(<ServerStreamPanel />);
    await user.type(screen.getByLabelText("Your message"), "Help me");
    await user.click(screen.getByRole("button", { name: "Stream" }));

    expect(await screen.findByText("Partial")).toBeVisible();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The AI provider could not complete the response.",
    );
  });

  it("aborts the request when Cancel stream is clicked", async () => {
    const fetchMock = vi.fn<typeof fetch>(
      (_input, init) =>
        new Promise((_, reject) => {
          init?.signal?.addEventListener("abort", () => {
            reject(new DOMException("Aborted", "AbortError"));
          });
        }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    render(<ServerStreamPanel />);
    await user.type(screen.getByLabelText("Your message"), "Help me");
    await user.click(screen.getByRole("button", { name: "Stream" }));
    await user.click(await screen.findByRole("button", { name: "Stop" }));

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Response cancelled. Any text already received is kept.",
    );
    expect(fetchMock.mock.calls[0][1]?.signal?.aborted).toBe(true);
  });

  it("retries a failed response with the same conversation and keeps partial text", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(
        makeSseResponse(
          'event: token\ndata: {"text":"Partial"}\n\n',
          'event: error\ndata: {"message":"Provider disconnected."}\n\n',
        ),
      )
      .mockResolvedValueOnce(
        makeSseResponse(
          'event: token\ndata: {"text":"Recovered response"}\n\n',
          'event: done\ndata: {"message":"Response complete."}\n\n',
        ),
      );
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    render(<ServerStreamPanel />);
    await user.type(screen.getByLabelText("Your message"), "Help with VPN");
    await user.click(screen.getByRole("button", { name: "Stream" }));

    expect(await screen.findByText("Partial")).toBeVisible();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Provider disconnected.",
    );
    await user.click(screen.getByRole("button", { name: "Retry response" }));

    expect(await screen.findByText("Recovered response")).toBeVisible();
    expect(screen.getByText("Partial")).toBeVisible();
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(fetchMock.mock.calls[0][1]?.body).toBe(
      fetchMock.mock.calls[1][1]?.body,
    );
  });
});
