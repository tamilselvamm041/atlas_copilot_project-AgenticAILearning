import { QueryClient } from "@tanstack/react-query";

export class DocumentsApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "DocumentsApiError";
  }
}

export function createQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        retry: (failureCount, error) =>
          failureCount < 2 &&
          !(
            error instanceof DocumentsApiError &&
            error.status >= 400 &&
            error.status < 500
          ) &&
          !(error instanceof Error && error.name === "AbortError"),
        retryDelay: (attemptIndex) => Math.min(1_000 * 2 ** attemptIndex, 5_000),
      },
    },
  });
}

export const queryClient = createQueryClient();
