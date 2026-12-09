import { focusManager, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DocumentsPanel } from "../src/components/DocumentsPanel";
import { createQueryClient } from "../src/queryClient";

afterEach(() => {
  vi.unstubAllGlobals();
});

function renderDocumentsPanel() {
  const queryClient = createQueryClient();
  return render(
    <QueryClientProvider client={queryClient}>
      <DocumentsPanel />
    </QueryClientProvider>,
  );
}

describe("DocumentsPanel", () => {
  it("loads and displays documents from the backend", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
      new Response(
        JSON.stringify([
          {
            id: "doc-1",
            title: "VPN setup",
            text: "Install the client.",
            source: "markdown",
            created_at: "2026-11-20T00:00:00Z",
          },
        ]),
        {
          status: 200,
          headers: { "Content-Type": "application/json" },
        },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);

    renderDocumentsPanel();

    expect(await screen.findByRole("heading", { name: "VPN setup" })).toBeVisible();
    expect(screen.getByText("Install the client.")).toBeVisible();
    expect(fetchMock).toHaveBeenCalledOnce();
    const request = fetchMock.mock.calls[0][0];
    expect(request).toBeInstanceOf(Request);
    expect(request instanceof Request ? request.url : request).toBe(
      "http://127.0.0.1:8000/documents",
    );
  });

  it("does not refetch when refocused before the stale time", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
      new Response(JSON.stringify([]), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    renderDocumentsPanel();
    expect(await screen.findByText("The API responded successfully, but there are no documents yet.")).toBeVisible();
    act(() => {
      focusManager.setFocused(false);
      focusManager.setFocused(true);
    });

    expect(fetchMock).toHaveBeenCalledOnce();
  });

  it("refreshes the document list when the refresh button is clicked", async () => {
    const firstDocument = {
      id: "doc-1",
      title: "VPN setup",
      text: "Install the client.",
      source: "markdown",
      created_at: "2026-11-20T00:00:00Z",
    };
    const secondDocument = {
      id: "doc-2",
      title: "On-call guide",
      text: "Escalation steps.",
      source: "markdown",
      created_at: "2026-11-20T00:00:00Z",
    };
    const fetchMock = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(
        new Response(JSON.stringify([firstDocument]), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify([firstDocument, secondDocument]), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      );
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    renderDocumentsPanel();
    expect(await screen.findByRole("heading", { name: "VPN setup" })).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Refresh" }));

    expect(await screen.findByRole("heading", { name: "On-call guide" })).toBeVisible();
    expect(await screen.findByRole("button", { name: "Refreshed" })).toBeVisible();
    expect(screen.getByRole("status")).toHaveTextContent(
      "Documents refreshed successfully.",
    );
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("adds a created document to the list by invalidating the cached query", async () => {
    const documents: Array<{
      id: string;
      title: string;
      text: string;
      source: string;
      created_at: string;
    }> = [];
    const requestMethods: string[] = [];
    const createdDocuments: Array<{
      title: string;
      text: string;
      source: string;
    }> = [];
    const fetchMock = vi.fn<typeof fetch>(async (input) => {
      const request = input instanceof Request ? input : new Request(input);
      requestMethods.push(request.method);
      if (request.method === "POST") {
        const body = (await request.json()) as {
          title: string;
          text: string;
          source: string;
        };
        createdDocuments.push(body);
        documents.unshift({
          ...body,
          id: "doc-created",
          created_at: "2026-11-20T00:00:00Z",
        });
        return new Response(JSON.stringify(documents[0]), {
          status: 201,
          headers: { "Content-Type": "application/json" },
        });
      }

      return new Response(JSON.stringify(documents), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    renderDocumentsPanel();
    await screen.findByText("The API responded successfully, but there are no documents yet.");
    for (const format of [
      "Word document",
      "PDF",
      "Excel spreadsheet",
      "PowerPoint presentation",
      "Plain text",
    ]) {
      expect(screen.getByRole("option", { name: format })).toBeInTheDocument();
    }
    await user.type(screen.getByLabelText("Title"), "Runbook");
    await user.selectOptions(screen.getByLabelText("Source"), "pdf");
    await user.click(screen.getByRole("button", { name: "Create document" }));

    expect(await screen.findByRole("heading", { name: "Runbook" })).toBeVisible();
    expect(await screen.findByRole("button", { name: "Refreshed" })).toBeVisible();
    expect(screen.getByRole("status")).toHaveTextContent(
      "Documents refreshed successfully.",
    );
    expect(createdDocuments).toEqual([
      { title: "Runbook", text: "", source: "pdf" },
    ]);
    expect(requestMethods).toEqual(["GET", "POST", "GET"]);
  });

  it("deletes all backend documents and refreshes the list", async () => {
    const documents = [
      {
        id: "doc-1",
        title: "VPN setup",
        text: "Install the client.",
        source: "markdown",
        created_at: "2026-11-20T00:00:00Z",
      },
    ];
    const requestMethods: string[] = [];
    const fetchMock = vi.fn<typeof fetch>(async (input) => {
      const request = input instanceof Request ? input : new Request(input);
      requestMethods.push(request.method);

      if (request.method === "DELETE") {
        documents.length = 0;
        return new Response(null, { status: 204 });
      }

      return new Response(JSON.stringify(documents), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });
    vi.stubGlobal("fetch", fetchMock);
    const confirmMock = vi.fn(() => true);
    vi.stubGlobal("confirm", confirmMock);
    const user = userEvent.setup();

    renderDocumentsPanel();
    expect(await screen.findByRole("heading", { name: "VPN setup" })).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Clear all" }));

    expect(await screen.findByRole("button", { name: "Cleared" })).toBeVisible();
    expect(screen.queryByRole("heading", { name: "VPN setup" })).not.toBeInTheDocument();
    expect(
      screen.getByText("The API responded successfully, but there are no documents yet."),
    ).toBeVisible();
    expect(screen.getByRole("status")).toHaveTextContent(
      "All documents cleared from the backend.",
    );
    expect(confirmMock).toHaveBeenCalledOnce();
    expect(requestMethods).toEqual(["GET", "DELETE", "GET"]);
  });

  it("does not retry a 422 response", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
      new Response(JSON.stringify({ detail: "Invalid request" }), {
        status: 422,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    renderDocumentsPanel();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The documents API returned HTTP 422.",
    );
    expect(fetchMock).toHaveBeenCalledOnce();
  });

  it("shows a clear error if the documents request fails", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockRejectedValue(new TypeError("Failed to fetch"));
    vi.stubGlobal("fetch", fetchMock);

    renderDocumentsPanel();

    await waitFor(
      () => {
        expect(screen.getByRole("alert")).toHaveTextContent(
          "Check that the backend is running and allows requests from this frontend origin.",
        );
      },
      { timeout: 5_000 },
    );
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });
});
