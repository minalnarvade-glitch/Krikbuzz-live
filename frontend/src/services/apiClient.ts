import { getApiBaseUrl } from "@/lib/config";
import type { ApiErrorBody } from "@/types/api";

export type ApiErrorCode =
  | "NETWORK_ERROR"
  | "UNAUTHORIZED"
  | "FORBIDDEN"
  | "NOT_FOUND"
  | "VALIDATION_ERROR"
  | "CONFLICT"
  | "RATE_LIMITED"
  | "SERVER_ERROR"
  | "REQUEST_ERROR";

export class ApiError extends Error {
  public readonly status: number;
  public readonly code: ApiErrorCode;
  public readonly fieldErrors: Record<string, string>;

  constructor(
    message: string,
    status: number,
    code: ApiErrorCode,
    fieldErrors: Record<string, string> = {}
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.fieldErrors = fieldErrors;
  }
}

export interface RequestOptions extends Omit<RequestInit, "body"> {
  body?: unknown;
  token?: string | null;
}

function classifyStatus(status: number): ApiErrorCode {
  if (status === 401) return "UNAUTHORIZED";
  if (status === 403) return "FORBIDDEN";
  if (status === 404) return "NOT_FOUND";
  if (status === 409) return "CONFLICT";
  if (status === 422) return "VALIDATION_ERROR";
  if (status === 429) return "RATE_LIMITED";
  if (status >= 500) return "SERVER_ERROR";
  return "REQUEST_ERROR";
}

function defaultMessageForStatus(status: number): string {
  switch (status) {
    case 401:
      return "Your session is invalid or has expired. Please sign in again.";
    case 403:
      return "You do not have permission to perform this action.";
    case 404:
      return "The requested resource was not found.";
    case 409:
      return "This request conflicts with existing data.";
    case 422:
      return "Please check your input and try again.";
    case 429:
      return "Too many requests. Please wait a moment and try again.";
    default:
      if (status >= 500) {
        return "Server error. Please try again shortly.";
      }
      return "Unable to complete the request.";
  }
}

function parseErrorBody(
  body: ApiErrorBody | null,
  status: number
): { message: string; fieldErrors: Record<string, string> } {
  const fieldErrors: Record<string, string> = {};

  if (body && typeof body.detail === "string" && body.detail.trim().length > 0) {
    return { message: body.detail.trim(), fieldErrors };
  }

  if (body && Array.isArray(body.detail) && body.detail.length > 0) {
    const messages: string[] = [];
    for (const item of body.detail) {
      const msg = typeof item.msg === "string" ? item.msg.trim() : "";
      if (msg) {
        messages.push(msg);
      }
      if (Array.isArray(item.loc) && item.loc.length > 0) {
        const lastKey = String(item.loc[item.loc.length - 1]);
        if (lastKey && lastKey !== "body" && msg) {
          fieldErrors[lastKey] = msg;
        }
      }
    }
    return {
      message: messages.length > 0 ? messages.join(" ") : defaultMessageForStatus(status),
      fieldErrors,
    };
  }

  if (body && typeof body.message === "string" && body.message.trim().length > 0) {
    return { message: body.message.trim(), fieldErrors };
  }

  return { message: defaultMessageForStatus(status), fieldErrors };
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { body, token, headers, ...rest } = options;
  const url = `${getApiBaseUrl()}${path.startsWith("/") ? path : `/${path}`}`;

  const requestHeaders = new Headers(headers);
  if (body !== undefined && !requestHeaders.has("Content-Type")) {
    requestHeaders.set("Content-Type", "application/json");
  }
  if (!requestHeaders.has("Accept")) {
    requestHeaders.set("Accept", "application/json");
  }
  if (token) {
    requestHeaders.set("Authorization", `Bearer ${token}`);
  }

  let response: Response;
  try {
    response = await fetch(url, {
      ...rest,
      headers: requestHeaders,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError(
      "Unable to reach the server. Check your connection and try again.",
      0,
      "NETWORK_ERROR"
    );
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const contentType = response.headers.get("content-type") ?? "";
  let parsed: unknown = null;
  if (contentType.includes("application/json")) {
    try {
      parsed = await response.json();
    } catch {
      parsed = null;
    }
  } else {
    try {
      const text = await response.text();
      parsed = text ? { message: text } : null;
    } catch {
      parsed = null;
    }
  }

  if (!response.ok) {
    const errorBody = parsed && typeof parsed === "object" ? (parsed as ApiErrorBody) : null;
    const { message, fieldErrors } = parseErrorBody(errorBody, response.status);
    throw new ApiError(message, response.status, classifyStatus(response.status), fieldErrors);
  }

  return parsed as T;
}
