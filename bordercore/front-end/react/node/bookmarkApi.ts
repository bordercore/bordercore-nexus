import axios from "axios";
import { getCsrfToken } from "../utils/reactUtils";

export async function postBookmarkAction(url: string, values: Record<string, string>) {
  const response = await axios.post<{ layout: string; warning?: string }>(
    url,
    new URLSearchParams(values),
    { headers: { "X-CSRFToken": getCsrfToken() }, withCredentials: true }
  );
  return response.data;
}

export function bookmarkError(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const data = error.response?.data;
    if (typeof data?.detail === "string") return data.detail;
    if (data && typeof data === "object") {
      return Object.entries(data)
        .map(([field, messages]) => `${field.replaceAll("_", " ")}: ${String(messages)}`)
        .join(" ");
    }
  }
  return "Could not update the bookmark. Please try again.";
}

export function safeLink(value: string | null | undefined): string {
  if (!value) return "";
  try {
    const url = new URL(value);
    return ["https:", "http:"].includes(url.protocol) && !url.username && !url.password
      ? value
      : "";
  } catch {
    return "";
  }
}
