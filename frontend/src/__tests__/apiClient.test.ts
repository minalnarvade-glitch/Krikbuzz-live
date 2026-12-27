import { describe, expect, it, vi } from "vitest";

import { ApiError, apiRequest } from "@/services/apiClient";

function jsonResponse(body: unknown, status: number): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("apiClient", () => {
  it("attaches JSON Content-Type and Bearer Authorization header when token provided", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(jsonResponse({ ok: true }, 200));

    const result = await apiRequest<{ ok: boolean }>("/api/protected", {
      method: "POST",
      token: "jwt-123",
      body: { hello: "world" },
    });

    expect(result).toEqual({ ok: true });
    expect(fetchSpy).toHaveBeenCalledTimes(1);
    const [url, init] = fetchSpy.mock.calls[0]!;
    expect(String(url)).toMatch(/\/api\/protected$/);
    const headers = init?.headers as Headers;
    expect(headers.get("Authorization")).toBe("Bearer jwt-123");
    expect(headers.get("Content-Type")).toBe("application/json");
  });

  it.each([
    [401, "UNAUTHORIZED", { detail: "Invalid email or password." }, "Invalid email or password."],
    [403, "FORBIDDEN", { detail: "Admin access required." }, "Admin access required."],
    [404, "NOT_FOUND", { detail: "Match not found." }, "Match not found."],
    [429, "RATE_LIMITED", { detail: "Too many messages." }, "Too many messages."],
    [500, "SERVER_ERROR", {}, "Server error. Please try again shortly."],
  ] as const)("maps HTTP %i to ApiError(%s)", async (status, code, body, expectedMsg) => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(jsonResponse(body, status));

    await expect(apiRequest("/api/test")).rejects.toMatchObject({
      name: "ApiError",
      status,
      code,
      message: expectedMsg,
    });
  });

  it("extracts field-level validation errors from FastAPI 422 response", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      jsonResponse(
        {
          detail: [
            { loc: ["body", "email"], msg: "value is not a valid email address" },
            { loc: ["body", "password"], msg: "String should have at least 8 characters" },
          ],
        },
        422
      )
    );

    try {
      await apiRequest("/api/auth/signup", { method: "POST", body: {} });
      throw new Error("Expected ApiError");
    } catch (err) {
      expect(err).toBeInstanceOf(ApiError);
      const apiErr = err as ApiError;
      expect(apiErr.status).toBe(422);
      expect(apiErr.code).toBe("VALIDATION_ERROR");
      expect(apiErr.fieldErrors).toEqual({
        email: "value is not a valid email address",
        password: "String should have at least 8 characters",
      });
    }
  });

  it("maps network failure to NETWORK_ERROR", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValueOnce(new TypeError("Failed to fetch"));

    await expect(apiRequest("/api/matches")).rejects.toMatchObject({
      status: 0,
      code: "NETWORK_ERROR",
      message: "Unable to reach the server. Check your connection and try again.",
    });
  });
});
