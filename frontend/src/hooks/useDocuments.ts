import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../api";
import { DocumentsApiError } from "../queryClient";
import type { components } from "../api/schema";

type Document = components["schemas"]["DocumentOut"];
type DocumentInput = components["schemas"]["DocumentIn"];

export const documentsQueryKey = ["documents"] as const;

export class DocumentRequestTimeoutError extends Error {
  constructor() {
    super("The document request timed out after 3 seconds. Please retry.");
    this.name = "DocumentRequestTimeoutError";
  }
}

export function useDocument(documentId: string, throwOnError = true) {
  return useQuery({
    queryKey: ["document", documentId],
    enabled: Boolean(documentId),
    retry: false,
    throwOnError,
    queryFn: async ({ signal }): Promise<Document> => {
      const controller = new AbortController();
      const abortRequest = () => controller.abort(signal.reason);
      if (signal.aborted) {
        abortRequest();
      } else {
        signal.addEventListener("abort", abortRequest, { once: true });
      }

      let timeoutId: ReturnType<typeof setTimeout> | undefined;
      let timedOut = false;
      const timeout = new Promise<never>((_, reject) => {
        timeoutId = setTimeout(() => {
          timedOut = true;
          reject(new DocumentRequestTimeoutError());
          controller.abort();
        }, 3_000);
      });

      const request = (async () => {
        const { data, error, response } = await apiClient.GET(
          "/documents/{doc_id}",
          {
            params: { path: { doc_id: documentId } },
            signal: controller.signal,
          },
        );

        if (error) {
          throw new DocumentsApiError(
            `The document API returned HTTP ${response.status}.`,
            response.status,
          );
        }
        if (!data) {
          throw new Error("The document API returned an empty response.");
        }

        return data;
      })();

      try {
        return await Promise.race([request, timeout]);
      } catch (error) {
        if (timedOut) {
          throw new DocumentRequestTimeoutError();
        }
        throw error;
      } finally {
        if (timeoutId !== undefined) {
          clearTimeout(timeoutId);
        }
        signal.removeEventListener("abort", abortRequest);
      }
    },
  });
}

export function useDocuments() {
  return useQuery({
    queryKey: documentsQueryKey,
    queryFn: async ({ signal }) => {
      const { data, error, response } = await apiClient.GET("/documents", {
        signal,
      });

      if (error) {
        throw new DocumentsApiError(
          `The documents API returned HTTP ${response.status}.`,
          response.status,
        );
      }
      if (!data) {
        throw new Error("The documents API returned an empty response.");
      }

      return data;
    },
  });
}

export function useCreateDocument() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (document: DocumentInput): Promise<Document> => {
      const { data, error, response } = await apiClient.POST("/documents", {
        body: document,
      });

      if (error) {
        throw new DocumentsApiError(
          `The documents API returned HTTP ${response.status}.`,
          response.status,
        );
      }
      if (!data) {
        throw new Error("The documents API returned an empty response.");
      }

      return data;
    },
    retry: false,
    onSuccess: async (document) => {
      queryClient.setQueryData(["document", document.id], document);
      await queryClient.invalidateQueries({ queryKey: documentsQueryKey });
    },
  });
}

export function useClearDocuments() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (): Promise<void> => {
      const { response } = await apiClient.DELETE("/documents");

      if (!response.ok) {
        throw new DocumentsApiError(
          `The documents API returned HTTP ${response.status}.`,
          response.status,
        );
      }
    },
    retry: false,
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: documentsQueryKey });
    },
  });
}
