import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../src/App";
import { AuthProvider } from "../src/auth";
import { createQueryClient } from "../src/queryClient";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function CurrentPath() {
  const location = useLocation();
  return (
    <output data-testid="current-path">
      {location.pathname}
      {location.search}
      {location.hash}
    </output>
  );
}

function renderRoutes(path: string) {
  const queryClient = createQueryClient();
  return render(
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <MemoryRouter initialEntries={[path]}>
          <AppRoutes />
          <CurrentPath />
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  );
}

describe("application routes", () => {
  it("opens the responsive navigation and routes to the knowledge base", async () => {
    const user = userEvent.setup();
    renderRoutes("/tickets");

    await user.click(
      screen.getByRole("button", { name: "Open navigation" }),
    );
    expect(
      screen.getByRole("button", { name: "Close navigation" }),
    ).toHaveAttribute("aria-expanded", "true");

    await user.click(
      within(
        screen.getByRole("navigation", { name: "Mobile navigation" }),
      ).getByRole("link", { name: "Knowledge base" }),
    );
    expect(screen.getByTestId("current-path")).toHaveTextContent("/documents");
    expect(
      screen.getByRole("button", { name: "Open navigation" }),
    ).toHaveAttribute("aria-expanded", "false");
  });

  it("redirects unauthenticated chat visits to sign-in and returns after login", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const request = input instanceof Request ? input : new Request(input, init);
      if (request.url.endsWith("/documents")) {
        return new Response(JSON.stringify([]), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (request.url.endsWith("/api/chat/stream")) {
        return new Response(
          'event: token\ndata: {"text":"A streamed reply."}\n\nevent: done\ndata: {"message":"Response complete."}\n\n',
          {
            headers: { "Content-Type": "text/event-stream" },
          },
        );
      }

      return new Response(JSON.stringify({ reply: "A chat reply." }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });
    vi.stubGlobal("fetch", fetchMock);
    renderRoutes("/chat?topic=vpn#start");

    expect(
      await screen.findByRole("heading", { name: "Sign in to Atlas" }),
    ).toBeVisible();
    expect(screen.getByTestId("current-path")).toHaveTextContent("/login");

    await user.click(
      screen.getByRole("button", { name: "Sign in with demo account" }),
    );
    expect(screen.getByTestId("current-path")).toHaveTextContent(
      "/chat?topic=vpn#start",
    );
    expect(
      await screen.findByRole("heading", { name: "Chat", level: 1 }),
    ).toBeVisible();
    expect(screen.getByTestId("current-path")).toHaveTextContent(
      "/chat?topic=vpn#start",
    );

    await user.type(
      screen.getByRole("textbox", { name: "Your question for Atlas" }),
      "Help me",
    );
    await user.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText("A chat reply.")).toBeVisible();

    const chatRequest = fetchMock.mock.calls[0][0];
    expect(
      chatRequest instanceof Request
        ? chatRequest.headers.get("Authorization")
        : new Headers(fetchMock.mock.calls[0][1]?.headers).get("Authorization"),
    ).toBe("Bearer atlas-demo-access-token");

    await user.type(
      screen.getByRole("textbox", { name: "Your message" }),
      "Stream this",
    );
    await user.click(screen.getByRole("button", { name: "Stream" }));
    expect(await screen.findByText("Stream completed successfully.")).toBeVisible();
    expect(new Headers(fetchMock.mock.calls[1][1]?.headers).get("Authorization")).toBe(
      "Bearer atlas-demo-access-token",
    );

    await user.click(screen.getByRole("button", { name: "Sign out" }));
    expect(screen.getByTestId("current-path")).toHaveTextContent("/");
  });

  it("loads a document from a direct parameterized route", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
      new Response(
        JSON.stringify({
          id: "doc-42",
          title: "VPN guide",
          text: "Connect with the secure client.",
          source: "markdown",
          created_at: "2026-11-20T00:00:00Z",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);
    renderRoutes("/documents/doc-42");

    expect(
      await screen.findByRole("heading", { name: "VPN guide" }),
    ).toBeVisible();
    expect(screen.getByText("Connect with the secure client.")).toBeVisible();
    expect(fetchMock).toHaveBeenCalledOnce();
  });

  it("renders a virtualized 10,000-row list and reports a Profiler measurement", async () => {
    const user = userEvent.setup();
    vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(448);
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(800);
    renderRoutes("/performance");

    expect(
      await screen.findByRole("heading", { name: "Frontend performance" }),
    ).toBeVisible();
    const eventsList = screen.getByRole("list", {
      name: "10,000 support events",
    });
    const mountedRows = screen.getAllByRole("listitem");
    expect(mountedRows.length).toBeGreaterThan(0);
    expect(mountedRows.length).toBeLessThan(10_000);
    expect(eventsList).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Measure render" }));
    expect(
      await screen.findByText(/Last update: \d+\.\d{2} ms actual/),
    ).toBeVisible();
  });
});
