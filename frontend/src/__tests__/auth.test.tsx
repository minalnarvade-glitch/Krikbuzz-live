import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const replaceMock = vi.fn();
const pushMock = vi.fn();
let currentPathname = "/login";
let currentSearchParams = new URLSearchParams();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: replaceMock, push: pushMock }),
  usePathname: () => currentPathname,
  useSearchParams: () => currentSearchParams,
}));

import { AuthProvider } from "@/components/auth/AuthProvider";
import { LoginForm } from "@/components/auth/LoginForm";
import { ProtectedRoute } from "@/components/auth/ProtectedRoute";
import { SignupForm } from "@/components/auth/SignupForm";
import { Navigation } from "@/components/layout/Navigation";
import { AUTH_STORAGE_KEY, useAuthStore } from "@/store/authStore";
import { useToastStore } from "@/store/toastStore";

function jsonResponse(body: unknown, status: number): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

beforeEach(() => {
  replaceMock.mockReset();
  pushMock.mockReset();
  currentPathname = "/login";
  currentSearchParams = new URLSearchParams();
  useAuthStore.setState({ token: null, user: null, isAuthenticated: false, isHydrated: true });
  useToastStore.setState({ toasts: [] });
});

describe("Authentication flows", () => {
  it("validates login form fields before calling API", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const user = userEvent.setup();
    render(<LoginForm />);

    await user.click(screen.getByRole("button", { name: /log in/i }));
    expect(await screen.findByText("Email is required.")).toBeInTheDocument();
    expect(screen.getByText("Password is required.")).toBeInTheDocument();

    await user.type(screen.getByLabelText(/^email$/i), "bad-email");
    await user.click(screen.getByRole("button", { name: /log in/i }));
    expect(await screen.findByText("Enter a valid email address.")).toBeInTheDocument();
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("validates signup form fields and password confirmation without role selector", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const user = userEvent.setup();
    render(<SignupForm />);

    // No role selector should ever be exposed in public signup
    expect(screen.queryByLabelText(/role/i)).not.toBeInTheDocument();

    await user.type(screen.getByLabelText(/^name$/i), "Fan One");
    await user.type(screen.getByLabelText(/^email$/i), "fan@example.com");
    await user.type(screen.getByLabelText(/^password$/i), "short");
    await user.type(screen.getByLabelText(/^confirm password$/i), "different");
    await user.click(screen.getByRole("button", { name: /sign up/i }));

    expect(await screen.findByText("Password must be at least 8 characters.")).toBeInTheDocument();
    expect(screen.getByText("Passwords do not match.")).toBeInTheDocument();
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("handles successful login, persists auth, and redirects to /matches", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      jsonResponse(
        {
          token: "login-jwt",
          user: { id: 10, name: "Virat Fan", email: "fan@example.com", role: "fan" },
        },
        200
      )
    );
    const user = userEvent.setup();
    render(<LoginForm />);

    await user.type(screen.getByLabelText(/^email$/i), "fan@example.com");
    await user.type(screen.getByLabelText(/^password$/i), "StrongPassword123");
    await user.click(screen.getByRole("button", { name: /log in/i }));

    await waitFor(() => {
      expect(replaceMock).toHaveBeenCalledWith("/matches");
    });

    expect(useAuthStore.getState().isAuthenticated).toBe(true);
    expect(useAuthStore.getState().token).toBe("login-jwt");
    expect(localStorage.getItem(AUTH_STORAGE_KEY)).toContain("login-jwt");
  });

  it("displays backend error on invalid login credentials", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      jsonResponse({ detail: "Invalid email or password." }, 401)
    );
    const user = userEvent.setup();
    render(<LoginForm />);

    await user.type(screen.getByLabelText(/^email$/i), "fan@example.com");
    await user.type(screen.getByLabelText(/^password$/i), "WrongPass!");
    await user.click(screen.getByRole("button", { name: /log in/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid email or password.");
    expect(useAuthStore.getState().isAuthenticated).toBe(false);
    expect(replaceMock).not.toHaveBeenCalled();
  });

  it("handles successful signup without sending role and redirects to /matches", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      jsonResponse(
        {
          token: "signup-jwt",
          user: { id: 11, name: "New Fan", email: "newfan@example.com", role: "fan" },
        },
        201
      )
    );
    const user = userEvent.setup();
    render(<SignupForm />);

    await user.type(screen.getByLabelText(/^name$/i), "New Fan");
    await user.type(screen.getByLabelText(/^email$/i), "newfan@example.com");
    await user.type(screen.getByLabelText(/^password$/i), "StrongPassword123");
    await user.type(screen.getByLabelText(/^confirm password$/i), "StrongPassword123");
    await user.click(screen.getByRole("button", { name: /sign up/i }));

    await waitFor(() => {
      expect(replaceMock).toHaveBeenCalledWith("/matches");
    });

    const sentBody = JSON.parse(String(fetchSpy.mock.calls[0]?.[1]?.body));
    expect(sentBody).toEqual({
      name: "New Fan",
      email: "newfan@example.com",
      password: "StrongPassword123",
    });
    expect("role" in sentBody).toBe(false);
    expect(useAuthStore.getState().token).toBe("signup-jwt");
  });

  it("restores persisted authentication on reload and verifies via /api/auth/me", async () => {
    localStorage.setItem(
      AUTH_STORAGE_KEY,
      JSON.stringify({
        token: "persisted-jwt",
        user: { id: 7, name: "Stored Fan", email: "stored@example.com", role: "fan" },
      })
    );
    useAuthStore.setState({ token: null, user: null, isAuthenticated: false, isHydrated: false });

    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      jsonResponse({ id: 7, name: "Stored Fan", email: "stored@example.com", role: "fan" }, 200)
    );

    render(
      <AuthProvider>
        <div>App Ready</div>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(useAuthStore.getState().isHydrated).toBe(true);
      expect(useAuthStore.getState().isAuthenticated).toBe(true);
      expect(fetchSpy).toHaveBeenCalledTimes(1);
    });
    expect(String(fetchSpy.mock.calls[0]?.[0])).toMatch(/\/api\/auth\/me$/);
  });

  it("redirects unauthenticated users from protected routes to /login", async () => {
    currentPathname = "/matches";
    render(
      <ProtectedRoute>
        <div>Secret Matches</div>
      </ProtectedRoute>
    );

    await waitFor(() => {
      expect(replaceMock).toHaveBeenCalledWith("/login?next=%2Fmatches");
    });
    expect(screen.queryByText("Secret Matches")).not.toBeInTheDocument();
  });

  it("logs out cleanly, clears localStorage, and navigates to /login", async () => {
    useAuthStore
      .getState()
      .setAuth("logout-jwt", { id: 1, name: "Demo Fan", email: "demo@example.com", role: "fan" });
    const user = userEvent.setup();

    render(<Navigation />);
    expect(screen.getByTestId("nav-user-name")).toHaveTextContent("Demo Fan");

    await user.click(screen.getByRole("button", { name: /log out/i }));

    expect(useAuthStore.getState().isAuthenticated).toBe(false);
    expect(useAuthStore.getState().token).toBeNull();
    expect(localStorage.getItem(AUTH_STORAGE_KEY)).toBeNull();
    expect(pushMock).toHaveBeenCalledWith("/login");
  });
});
