import { getApiBaseUrl, getAuthMode, isRelativeUrl } from "./config.ts";
import type { AuthSession, JwtPayloadHint, UserProfile } from "./types.ts";
import { parseApiErrorDetail } from "./validators.ts";

// In-memory-only auth state: ZERO localStorage and ZERO sessionStorage in both cookie and bearer modes.
let inMemoryAccessToken: string | null = null;
let inMemoryCsrfToken: string | null = null;
let inMemoryUser: UserProfile | null = null;
let singleFlightRefreshPromise: Promise<boolean> | null = null;

function decodeBase64Url(segment: string): string {
  const normalized = segment.replace(/-/g, "+").replace(/_/g, "/");
  const padded = normalized.padEnd(normalized.length + ((4 - (normalized.length % 4)) % 4), "=");
  if (typeof Buffer !== "undefined") {
    return Buffer.from(padded, "base64").toString("utf-8");
  }
  const binary = atob(padded);
  const bytes = Uint8Array.from(binary, (c) => c.charCodeAt(0));
  return new TextDecoder().decode(bytes);
}

export function decodeJwtPayload(token: string | null | undefined): JwtPayloadHint | null {
  if (!token) return null;
  const parts = token.split(".");
  if (parts.length < 2) return null;
  try {
    const parsed = JSON.parse(decodeBase64Url(parts[1])) as Record<string, unknown>;
    return {
      sub: typeof parsed.sub === "string" || typeof parsed.sub === "number" ? parsed.sub : undefined,
      tenant_id: typeof parsed.tenant_id === "number" ? parsed.tenant_id : undefined,
      role: typeof parsed.role === "string" ? parsed.role : undefined,
      exp: typeof parsed.exp === "number" ? parsed.exp : undefined,
    };
  } catch {
    return null;
  }
}

export function getSessionState(): AuthSession {
  return {
    mode: getAuthMode(),
    user: inMemoryUser,
    csrfToken: inMemoryCsrfToken,
    accessToken: inMemoryAccessToken,
  };
}

export function isTenantAdminHint(user: UserProfile | null = inMemoryUser): boolean {
  if (!user) return false;
  return user.role === "TENANT_ADMIN" || Boolean(user.is_superuser);
}

export function clearSession(): void {
  inMemoryAccessToken = null;
  inMemoryCsrfToken = null;
  inMemoryUser = null;
  singleFlightRefreshPromise = null;
}

export function getCredentialsForRequest(url: string): RequestCredentials {
  if (getAuthMode() === "cookie") {
    return "include";
  }
  return isRelativeUrl(url) ? "same-origin" : "omit";
}

export async function fetchCsrfToken(): Promise<string | null> {
  if (getAuthMode() !== "cookie") {
    return null;
  }
  const url = `${getApiBaseUrl()}/auth/csrf`;
  const res = await fetch(url, {
    method: "GET",
    credentials: "include",
  });
  if (!res.ok) {
    return null;
  }
  const data = (await res.json()) as { csrf_token?: string };
  if (data.csrf_token) {
    inMemoryCsrfToken = data.csrf_token;
  }
  return inMemoryCsrfToken;
}

export async function login(email: string, password: string): Promise<AuthSession> {
  const mode = getAuthMode();
  const url = `${getApiBaseUrl()}/auth/login`;
  const res = await fetch(url, {
    method: "POST",
    credentials: getCredentialsForRequest(url),
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ email, password }),
  });

  const data = (await res.json().catch(() => ({}))) as Record<string, unknown>;
  if (!res.ok) {
    const parsed = parseApiErrorDetail(data.detail, "Erro ao fazer login.");
    throw new Error(parsed.message);
  }

  if (mode === "cookie") {
    inMemoryAccessToken = null;
    inMemoryCsrfToken = typeof data.csrf_token === "string" ? data.csrf_token : null;
    inMemoryUser = (data.user as UserProfile) ?? null;
  } else {
    const token = typeof data.access_token === "string" ? data.access_token : null;
    if (!token) {
      throw new Error("Resposta de login inválida: access_token ausente no modo Bearer.");
    }
    inMemoryAccessToken = token;
    inMemoryCsrfToken = null;
    const hint = decodeJwtPayload(token);
    const parsedId = hint?.sub !== undefined ? Number(hint.sub) : null;
    inMemoryUser = {
      id: Number.isFinite(parsedId) ? parsedId : null,
      email,
      full_name: email,
      tenant_id: hint?.tenant_id ?? null,
      role: hint?.role ?? "MEMBER",
      is_superuser: false,
      is_active: true,
    };
  }

  return getSessionState();
}

export async function refreshSession(): Promise<boolean> {
  if (getAuthMode() !== "cookie") {
    return false;
  }

  if (singleFlightRefreshPromise) {
    return singleFlightRefreshPromise;
  }

  singleFlightRefreshPromise = (async () => {
    try {
      if (!inMemoryCsrfToken) {
        await fetchCsrfToken();
      }
      const headers: Record<string, string> = {};
      if (inMemoryCsrfToken) {
        headers["X-CSRF-Token"] = inMemoryCsrfToken;
      }

      const res = await fetch(`${getApiBaseUrl()}/auth/refresh`, {
        method: "POST",
        credentials: "include",
        headers,
      });

      if (!res.ok) {
        clearSession();
        return false;
      }

      const data = (await res.json()) as { user?: UserProfile; csrf_token?: string };
      if (data.user) {
        inMemoryUser = data.user;
      }
      if (data.csrf_token) {
        inMemoryCsrfToken = data.csrf_token;
      }
      return true;
    } catch {
      clearSession();
      return false;
    } finally {
      singleFlightRefreshPromise = null;
    }
  })();

  return singleFlightRefreshPromise;
}

export async function ensureSession(): Promise<AuthSession | null> {
  const mode = getAuthMode();
  if (mode === "bearer") {
    if (!inMemoryAccessToken) {
      return null;
    }
    return getSessionState();
  }

  const url = `${getApiBaseUrl()}/auth/me`;
  try {
    const res = await fetch(url, {
      method: "GET",
      credentials: "include",
    });

    if (res.ok) {
      const data = (await res.json()) as { user?: UserProfile; csrf_token?: string };
      inMemoryUser = data.user ?? null;
      inMemoryCsrfToken = data.csrf_token ?? inMemoryCsrfToken;
      return getSessionState();
    }

    if (res.status === 401) {
      const refreshed = await refreshSession();
      if (refreshed) {
        return getSessionState();
      }
    }

    clearSession();
    return null;
  } catch {
    return null;
  }
}

export async function logout(): Promise<void> {
  const mode = getAuthMode();
  if (mode === "cookie") {
    try {
      if (!inMemoryCsrfToken) {
        await fetchCsrfToken();
      }
      const headers: Record<string, string> = {};
      if (inMemoryCsrfToken) {
        headers["X-CSRF-Token"] = inMemoryCsrfToken;
      }
      await fetch(`${getApiBaseUrl()}/auth/logout`, {
        method: "POST",
        credentials: "include",
        headers,
      });
    } catch {
      // Clear local in-memory state even if network fails
    } finally {
      clearSession();
    }
    return;
  }

  clearSession();
}
