import { act, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { renderApp } from "./renderApp";
import { server } from "./server";

const streamUrl = "http://127.0.0.1:8000/api/chat/stream";

describe("app user flows", () => {
  it("shows documents returned by the backend", async () => {
    renderApp("/documents");

    expect(
      await screen.findByRole("link", { name: "VPN setup guide" }),
    ).toBeVisible();
    expect(
      screen.getByText("Install the secure client and connect."),
    ).toBeVisible();
  });

  it("redirects an unauthenticated chat visit to sign-in", async () => {
    renderApp("/chat");

    expect(
      await screen.findByRole("heading", { name: "Sign in to Atlas" }),
    ).toBeVisible();
  });

  it("renders streamed text as tokens arrive, then shows completion", async () => {
    let streamController: ReadableStreamDefaultController<Uint8Array> | undefined;
    let requestBody: unknown;

    server.use(
      http.post(streamUrl, async ({ request }) => {
        requestBody = await request.json();
        return new HttpResponse(
          new ReadableStream<Uint8Array>({
            start(controller) {
              streamController = controller;
            },
          }),
          { headers: { "Content-Type": "text/event-stream" } },
        );
      }),
    );

    const user = userEvent.setup();
    renderApp("/");
    await user.type(
      screen.getByRole("textbox", { name: "Your message" }),
      "Help with VPN",
    );
    await user.click(screen.getByRole("button", { name: "Stream" }));
    expect(await screen.findByText("Thinking...")).toBeVisible();

    await act(async () => {
      streamController?.enqueue(
        new TextEncoder().encode('event: token\ndata: {"text":"Hello"}\n\n'),
      );
    });
    expect(await screen.findByText("Hello")).toBeVisible();

    await act(async () => {
      streamController?.enqueue(
        new TextEncoder().encode(
          'event: token\ndata: {"text":" world"}\n\nevent: done\ndata: {"message":"Response complete."}\n\n',
        ),
      );
      streamController?.close();
    });
    expect(await screen.findByText("Hello world")).toBeVisible();
    expect(await screen.findByText("Stream completed successfully.")).toBeVisible();
    expect(requestBody).toEqual({
      messages: [{ role: "user", content: "Help with VPN" }],
    });
  });
});
