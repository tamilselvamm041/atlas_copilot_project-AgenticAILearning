import { setupServer } from "msw/node";
import { http, HttpResponse } from "msw";

const API_BASE_URL = "http://127.0.0.1:8000";

export const handlers = [
  http.get(`${API_BASE_URL}/documents`, () =>
    HttpResponse.json([
      {
        id: "doc-1",
        title: "VPN setup guide",
        text: "Install the secure client and connect.",
        source: "markdown",
        created_at: "2026-11-20T00:00:00Z",
      },
    ]),
  ),
  http.post(`${API_BASE_URL}/api/chat/stream`, () =>
    new HttpResponse(
      new ReadableStream({
        start(controller) {
          const encoder = new TextEncoder();
          controller.enqueue(
            encoder.encode('event: token\ndata: {"text":"Hello"}\n\n'),
          );
          controller.enqueue(
            encoder.encode('event: token\ndata: {"text":" world"}\n\n'),
          );
          controller.enqueue(
            encoder.encode(
              'event: done\ndata: {"message":"Response complete."}\n\n',
            ),
          );
          controller.close();
        },
      }),
      { headers: { "Content-Type": "text/event-stream" } },
    ),
  ),
];

export const server = setupServer(...handlers);
