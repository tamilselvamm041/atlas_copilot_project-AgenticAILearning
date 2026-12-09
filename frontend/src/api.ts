import createClient from "openapi-fetch";
import type { paths } from "./api/schema";
import { getAccessToken } from "./auth";

const configuredApiBaseUrl = import.meta.env.VITE_API_BASE_URL?.trim();

export const API_BASE_URL = (
  configuredApiBaseUrl || "http://127.0.0.1:8000"
).replace(/\/+$/, "");

export const apiClient = createClient<paths>({
  baseUrl: API_BASE_URL,
  fetch: (input: Request) => {
    const headers = new Headers(input.headers);
    const token = getAccessToken();
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }

    return globalThis.fetch(new Request(input, { headers }));
  },
});
