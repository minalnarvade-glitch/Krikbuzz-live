import { apiRequest } from "@/services/apiClient";
import type { AuthResponse, LoginPayload, SignupPayload, UserPublic } from "@/types/api";

export const authService = {
  signup(payload: SignupPayload): Promise<AuthResponse> {
    return apiRequest<AuthResponse>("/api/auth/signup", {
      method: "POST",
      body: {
        name: payload.name.trim(),
        email: payload.email.trim().toLowerCase(),
        password: payload.password,
      },
    });
  },

  login(payload: LoginPayload): Promise<AuthResponse> {
    return apiRequest<AuthResponse>("/api/auth/login", {
      method: "POST",
      body: {
        email: payload.email.trim().toLowerCase(),
        password: payload.password,
      },
    });
  },

  me(token: string): Promise<UserPublic> {
    return apiRequest<UserPublic>("/api/auth/me", {
      method: "GET",
      token,
    });
  },
};
