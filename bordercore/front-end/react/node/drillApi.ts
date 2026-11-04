import axios from "axios";
import { getCsrfToken } from "../utils/reactUtils";

export async function postDrillAction(url: string, values: Record<string, string>) {
  const response = await axios.post<{ layout: string }>(url, new URLSearchParams(values), {
    headers: { "X-CSRFToken": getCsrfToken() },
    withCredentials: true,
  });
  return response.data;
}

export function drillError(error: unknown): string {
  if (axios.isAxiosError(error) && typeof error.response?.data?.detail === "string") {
    return error.response.data.detail;
  }
  return "Could not update the drill card. Please try again.";
}
