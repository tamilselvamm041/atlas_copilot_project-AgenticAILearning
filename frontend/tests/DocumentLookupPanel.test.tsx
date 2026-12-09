import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DocumentLookupPanel } from "../src/components/DocumentLookupPanel";
import { createQueryClient } from "../src/queryClient";

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function renderDocumentLookupPanel() {
  const queryClient = createQueryClient();
  return render(
    <QueryClientProvider client={queryClient}>
      <DocumentLookupPanel />
    </QueryClientProvider>,
  );
}

function documentResponse(id: string) {
  return new Response(
    JSON.stringify({
      id,
      title: `Document ${id}`,
      text: "Document contents",
      source: "markdown",
      created_at: "2026-11-20T00:00:00Z",
    }),
    {
      status: 200,
      headers: { "Content-Type": "application/json" },
    },
  );
}

function documentsListResponse() {
  return new Response(
    JSON.stringify([
      {
        id: "doc-1",
        title: "VPN setup",
        text: "Install the client.",
        source: "markdown",
        created_at: "2026-11-20T00:00:00Z",
      },
      {
        id: "doc-2",
        title: "On-call guide",
        text: "Escalation steps.",
        source: "markdown",
        created_at: "2026-11-20T00:00:00Z",
      },
    ]),
    {
      status: 200,
      headers: { "Content-Type": "application/json" },
    },
  );
}

function requestUrl(input: RequestInfo | URL) {
  return input instanceof Request ? input.url : String(input);
}

describe("DocumentLookupPanel", () => {
  it("cancels the previous request when another ID is submitted", async () => {
    const requestSignals: AbortSignal[] = [];
    let detailRequestCount = 0;
    const fetchMock = vi.fn<typeof fetch>((input) => {
      if (new URL(requestUrl(input)).pathname === "/documents") {
        return Promise.resolve(documentsListResponse());
      }

      detailRequestCount += 1;
      const signal = input instanceof Request ? input.signal : undefined;
      if (!signal) {
        throw new Error("Expected the document request to have an abort signal.");
      }

      requestSignals.push(signal);
      if (detailRequestCount === 1) {
        return new Promise<Response>((_resolve, reject) => {
          signal.addEventListener(
            "abort",
            () => reject(new DOMException("Aborted", "AbortError")),
            { once: true },
          );
        });
      }

      return Promise.resolve(documentResponse("doc-2"));
    });
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    renderDocumentLookupPanel();
    const documentSelect = await screen.findByRole("combobox", {
      name: "Select a document",
    });
    expect(await screen.findByRole("option", { name: "VPN setup (doc-1)" })).toBeVisible();
    const loadButton = screen.getByRole("button", { name: "Load document" });

    await user.selectOptions(documentSelect, "doc-1");
    await user.click(loadButton);
    await waitFor(() => expect(requestSignals).toHaveLength(1));

    await user.selectOptions(documentSelect, "doc-2");
    await user.click(loadButton);

    expect(await screen.findByRole("heading", { name: "Document doc-2" })).toBeVisible();
    expect(requestSignals[0].aborted).toBe(true);
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it("shows a timeout error after 3 seconds", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    const fetchMock = vi.fn<typeof fetch>((input) => {
      if (new URL(requestUrl(input)).pathname === "/documents") {
        return Promise.resolve(documentsListResponse());
      }

      const signal = input instanceof Request ? input.signal : undefined;
      return new Promise<Response>((_resolve, reject) => {
        signal?.addEventListener(
          "abort",
          () => reject(new DOMException("Aborted", "AbortError")),
          { once: true },
        );
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    renderDocumentLookupPanel();
    const documentSelect = await screen.findByRole("combobox", {
      name: "Select a document",
    });
    await screen.findByRole("option", { name: "VPN setup (doc-1)" });
    fireEvent.change(documentSelect, { target: { value: "doc-1" } });
    fireEvent.click(screen.getByRole("button", { name: "Load document" }));

    expect(await screen.findByRole("alert", {}, { timeout: 6_000 })).toHaveTextContent(
      "The document request timed out after 3 seconds. Please retry.",
    );
    expect(fetchMock).toHaveBeenCalledTimes(2);
  }, 8_000);

  it("recovers from an API error by retrying without reloading the page", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    let detailRequestCount = 0;
    const fetchMock = vi.fn<typeof fetch>((input) => {
      if (new URL(requestUrl(input)).pathname === "/documents") {
        return Promise.resolve(documentsListResponse());
      }

      detailRequestCount += 1;
      return detailRequestCount === 1
        ? Promise.resolve(
            new Response(JSON.stringify({ detail: "Not found" }), {
          status: 404,
          headers: { "Content-Type": "application/json" },
            }),
          )
        : Promise.resolve(documentResponse("doc-1"));
    });
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    renderDocumentLookupPanel();
    await screen.findByRole("option", { name: "VPN setup (doc-1)" });
    await user.selectOptions(
      await screen.findByRole("combobox", { name: "Select a document" }),
      "doc-1",
    );
    await user.click(screen.getByRole("button", { name: "Load document" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The document API returned HTTP 404.",
    );
    await user.click(screen.getByRole("button", { name: "Retry" }));

    expect(await screen.findByRole("heading", { name: "Document doc-1" })).toBeVisible();
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });
});