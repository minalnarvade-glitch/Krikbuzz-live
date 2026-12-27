/**
 * Public frontend configuration.
 * NEVER add secrets or backend API keys here (NEXT_PUBLIC_* values ship to the browser).
 */

export const APP_NAME = "KRIKBUZZ LIVE";
export const APP_TAGLINE = "Every Ball. Every Fan. Every Moment.";

export function getApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_BASE_URL?.trim();
  const base = configured && configured.length > 0 ? configured : "http://localhost:8000";
  return base.replace(/\/+$/, "");
}

export function getWsUrl(matchRef: string, since: number): string {
  const configuredWs = process.env.NEXT_PUBLIC_WS_BASE_URL?.trim();
  const base = configuredWs && configuredWs.length > 0
    ? configuredWs.replace(/\/+$/, "")
    : getApiBaseUrl().replace(/^http/i, "ws");
  const safeSince = Number.isFinite(since) && since >= 0 ? Math.floor(since) : 0;
  return `${base}/ws?matchId=${encodeURIComponent(matchRef)}&since=${safeSince}`;
}
