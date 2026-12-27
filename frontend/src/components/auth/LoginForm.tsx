"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { zodResolver } from "@hookform/resolvers/zod";
import { AlertCircle, Eye, EyeOff, LogIn } from "lucide-react";
import { useForm } from "react-hook-form";

import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Input } from "@/components/ui/Input";
import { loginSchema, type LoginFormValues } from "@/lib/validation";
import { ApiError } from "@/services/apiClient";
import { authService } from "@/services/authService";
import { useAuthStore } from "@/store/authStore";
import { useToastStore } from "@/store/toastStore";

function resolveSafeRedirect(rawNext: string | null): string {
  if (!rawNext || !rawNext.startsWith("/") || rawNext.startsWith("//")) {
    return "/matches";
  }
  return rawNext;
}

export function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const setAuth = useAuthStore((s) => s.setAuth);
  const pushToast = useToastStore((s) => s.push);

  const [showPassword, setShowPassword] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<LoginFormValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { email: "", password: "" },
  });

  const onSubmit = async (values: LoginFormValues) => {
    setFormError(null);
    try {
      const response = await authService.login(values);
      setAuth(response.token, response.user);
      pushToast({
        variant: "success",
        title: `Welcome back, ${response.user.name}`,
        description: "Redirecting to live matches.",
      });
      const target = resolveSafeRedirect(searchParams.get("next"));
      router.replace(target);
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.fieldErrors.email) {
          setError("email", { message: err.fieldErrors.email });
        }
        if (err.fieldErrors.password) {
          setError("password", { message: err.fieldErrors.password });
        }
        setFormError(err.message);
      } else {
        setFormError("Unable to sign in right now. Please try again.");
      }
    }
  };

  return (
    <Card className="mx-auto w-full max-w-md p-6 sm:p-8">
      <div className="mb-6 space-y-1.5 text-center">
        <h1 className="font-display text-2xl font-bold text-white">Welcome back</h1>
        <p className="text-sm text-slate-400">Sign in to follow every ball live.</p>
      </div>

      {formError && (
        <div
          role="alert"
          className="mb-5 flex items-start gap-2.5 rounded-xl border border-red-500/40 bg-red-950/30 p-3 text-sm text-red-200"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-400" aria-hidden="true" />
          <span>{formError}</span>
        </div>
      )}

      <form onSubmit={handleSubmit(onSubmit)} noValidate className="space-y-4">
        <Input
          label="Email"
          type="email"
          autoComplete="email"
          placeholder="you@example.com"
          error={errors.email?.message}
          {...register("email")}
        />

        <Input
          label="Password"
          type={showPassword ? "text" : "password"}
          autoComplete="current-password"
          placeholder="Enter your password"
          error={errors.password?.message}
          rightSlot={
            <button
              type="button"
              onClick={() => setShowPassword((prev) => !prev)}
              aria-label={showPassword ? "Hide password" : "Show password"}
              className="rounded-md p-1.5 text-slate-400 transition-colors hover:bg-navy-700 hover:text-slate-100"
            >
              {showPassword ? (
                <EyeOff className="h-4 w-4" aria-hidden="true" />
              ) : (
                <Eye className="h-4 w-4" aria-hidden="true" />
              )}
            </button>
          }
          {...register("password")}
        />

        <Button type="submit" fullWidth size="lg" isLoading={isSubmitting}>
          <LogIn className="h-4 w-4" aria-hidden="true" />
          {isSubmitting ? "Signing in..." : "Log in"}
        </Button>
      </form>

      <p className="mt-6 text-center text-sm text-slate-400">
        New to Krikbuzz Live?{" "}
        <Link href="/signup" className="font-semibold text-pitch-400 hover:text-pitch-300 hover:underline">
          Create a fan account
        </Link>
      </p>
    </Card>
  );
}
