"use client";

import {
  createContext,
  useContext,
  useEffect,
  useSyncExternalStore,
  type ReactNode,
} from "react";

import {
  apiRequest,
  clearAccessToken,
  getAccessTokenSnapshot,
  getServerAccessTokenSnapshot,
  storeAccessToken,
  subscribeToAccessToken,
  type LoginRequest,
  type LoginResponse,
  type RegistrationRequest,
} from "@/lib/api-client";

type AuthContextValue = {
  isAuthenticated: boolean;
  isLoading: boolean;
  login: (request: LoginRequest) => Promise<void>;
  register: (request: RegistrationRequest) => Promise<void>;
  logout: () => void;
};

const AuthContext = createContext<AuthContextValue | null>(null);

function hasValidUnexpiredToken(token: string): boolean {
  try {
    const payloadPart = token.split(".")[1];
    if (!payloadPart) return false;

    const base64 = payloadPart.replace(/-/g, "+").replace(/_/g, "/");
    const paddedBase64 = base64.padEnd(
      base64.length + ((4 - (base64.length % 4)) % 4),
      "=",
    );
    const payload: unknown = JSON.parse(window.atob(paddedBase64));

    if (
      typeof payload !== "object" ||
      payload === null ||
      !("sub" in payload) ||
      typeof payload.sub !== "string" ||
      !/^[1-9]\d*$/.test(payload.sub) ||
      !("exp" in payload) ||
      typeof payload.exp !== "number"
    ) {
      return false;
    }

    return payload.exp * 1000 > Date.now();
  } catch {
    return false;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const accessToken = useSyncExternalStore(
    subscribeToAccessToken,
    getAccessTokenSnapshot,
    getServerAccessTokenSnapshot,
  );
  const isLoading = accessToken === undefined;
  const isAuthenticated =
    typeof accessToken === "string" && hasValidUnexpiredToken(accessToken);

  useEffect(() => {
    if (accessToken && !hasValidUnexpiredToken(accessToken)) {
      clearAccessToken();
    }
  }, [accessToken]);

  async function login(request: LoginRequest) {
    const response = await apiRequest<LoginResponse>("/api/auth/login", {
      method: "POST",
      authenticated: false,
      body: JSON.stringify(request),
    });

    if (
      response.token_type !== "bearer" ||
      !hasValidUnexpiredToken(response.access_token)
    ) {
      throw new Error("The server returned an invalid access token.");
    }

    storeAccessToken(response.access_token);
  }

  async function register(request: RegistrationRequest) {
    await apiRequest<unknown>("/api/auth/register", {
      method: "POST",
      authenticated: false,
      body: JSON.stringify(request),
    });
  }

  function logout() {
    clearAccessToken();
  }

  return (
    <AuthContext.Provider
      value={{ isAuthenticated, isLoading, login, register, logout }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return context;
}
