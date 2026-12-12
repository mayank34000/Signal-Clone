const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000"
).replace(/\/+$/, "");
export const API_URL = API_BASE_URL;

const ACCESS_TOKEN_KEY = "signal_access_token";
const accessTokenListeners = new Set<() => void>();

export type LoginRequest = {
  username: string;
  password: string;
};

export type LoginResponse = {
  access_token: string;
  token_type: "bearer";
};

export type RegistrationRequest = {
  username: string;
  display_name: string;
  password: string;
  phone_number?: string;
};

type ApiRequestOptions = RequestInit & {
  authenticated?: boolean;
};

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
    public readonly fieldErrors: Record<string, string> = {},
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export function getAccessTokenSnapshot(): string | null {
  if (typeof window === "undefined") return null;

  try {
    return window.sessionStorage.getItem(ACCESS_TOKEN_KEY);
  } catch {
    return null;
  }
}

export function getServerAccessTokenSnapshot(): undefined {
  return undefined;
}

export function subscribeToAccessToken(listener: () => void) {
  accessTokenListeners.add(listener);
  return () => accessTokenListeners.delete(listener);
}

function notifyAccessTokenChange() {
  for (const listener of accessTokenListeners) {
    listener();
  }
}

export function storeAccessToken(token: string) {
  try {
    window.sessionStorage.setItem(ACCESS_TOKEN_KEY, token);
  } catch {
    throw new Error(
      "Could not save your session in this browser. Please enable session storage and try again.",
    );
  }

  notifyAccessTokenChange();
}

export function clearAccessToken() {
  try {
    window.sessionStorage.removeItem(ACCESS_TOKEN_KEY);
  } catch {
    // Storage can be unavailable in restricted browser contexts.
  } finally {
    notifyAccessTokenChange();
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function readValidationErrors(detail: unknown): Record<string, string> {
  if (!Array.isArray(detail)) return {};

  const errors: Record<string, string> = {};
  for (const issue of detail) {
    if (!isRecord(issue) || typeof issue.msg !== "string") continue;

    const location = Array.isArray(issue.loc) ? issue.loc : [];
    const field = location.length > 0 ? String(location[location.length - 1]) : "form";
    errors[field] ??= issue.msg;
  }
  return errors;
}

function readErrorMessage(body: unknown, status: number): string {
  if (isRecord(body)) {
    if (typeof body.detail === "string") return body.detail;
    if (Array.isArray(body.detail)) {
      const firstIssue = body.detail.find(
        (issue): issue is Record<string, unknown> =>
          isRecord(issue) && typeof issue.msg === "string",
      );
      if (firstIssue && typeof firstIssue.msg === "string") {
        return firstIssue.msg;
      }
    }
  }

  if (status >= 500) return "The server could not complete the request.";
  return "The request could not be completed. Please check your information and try again.";
}

export async function apiRequest<T>(
  path: string,
  options: ApiRequestOptions = {},
): Promise<T> {
  const { authenticated = true, ...requestOptions } = options;
  const headers = new Headers(requestOptions.headers);
  headers.set("Accept", "application/json");
  if (requestOptions.body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const token = authenticated ? getAccessTokenSnapshot() : null;
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  } else if (!authenticated) {
    headers.delete("Authorization");
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...requestOptions,
      headers,
      cache: "no-store",
    });
  } catch (error) {
    if (
      requestOptions.signal?.aborted ||
      (error instanceof Error && error.name === "AbortError")
    ) {
      throw error;
    }
    throw new ApiError(
      error instanceof TypeError
        ? "Unable to connect to the server. Check your connection and try again."
        : "The request could not be completed. Please try again.",
      0,
    );
  }

  let body: unknown;
  if (response.headers.get("content-type")?.includes("json")) {
    try {
      body = await response.json();
    } catch {
      body = undefined;
    }
  }

  if (!response.ok) {
    if (response.status === 401 && token) {
      clearAccessToken();
    }

    const detail = isRecord(body) ? body.detail : undefined;
    throw new ApiError(
      readErrorMessage(body, response.status),
      response.status,
      readValidationErrors(detail),
    );
  }

  return body as T;
}
