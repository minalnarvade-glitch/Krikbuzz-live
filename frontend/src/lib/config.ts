/**
 * Public frontend configuration.
 * NEVER add secrets or backend API keys here (NEXT_PUBLIC_* values ship to the browser).
 */

export const APP_NAME = "KRIKBUZZ LIVE";
export const APP_TAGLINE = "Every Ball. Every Fan. Every Moment.";

export function getApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_BASE_URL?.trim();
  if (configured && configured.length > 0) {
    return configured.replace(/\/+$/, "");
  }
  // On production deployments (e.g. Vercel multi-service), use same-origin `/api/*` rewrites.
  if (process.env.NODE_ENV === "production") {
    return "";
  }
  return "http://localhost:8000";
}

export function getWsBaseUrl(): string {
  const configuredWs = process.env.NEXT_PUBLIC_WS_BASE_URL?.trim();
  if (configuredWs && configuredWs.length > 0) {
    return configuredWs.replace(/\/+$/, "");
  }
  const apiBase = getApiBaseUrl();
  if (apiBase.length > 0) {
    return apiBase.replace(/^https:/i, "wss:").replace(/^http:/i, "ws:");
  }
  if (typeof window !== "undefined" && window.location?.host) {
    const wsProto = window.location.protocol === "https:" ? "wss:" : "ws:";
    return `${wsProto}//${window.location.host}`;
  }
  return "ws://localhost:8000";
}

export function getWsUrl(matchRef: string, since: number): string {
  const base = getWsBaseUrl();
  const safeSince = Number.isFinite(since) && since >= 0 ? Math.floor(since) : 0;
  return `${base}/ws?matchId=${encodeURIComponent(matchRef)}&since=${safeSince}`;
}
