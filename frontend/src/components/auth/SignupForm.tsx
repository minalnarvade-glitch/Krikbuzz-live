"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { zodResolver } from "@hookform/resolvers/zod";
import { AlertCircle, Eye, EyeOff, UserPlus } from "lucide-react";
import { useForm } from "react-hook-form";

import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Input } from "@/components/ui/Input";
import { signupSchema, type SignupFormValues } from "@/lib/validation";
import { ApiError } from "@/services/apiClient";
import { authService } from "@/services/authService";
import { useAuthStore } from "@/store/authStore";
import { useToastStore } from "@/store/toastStore";

export function SignupForm() {
  const router = useRouter();
  const setAuth = useAuthStore((s) => s.setAuth);
  const pushToast = useToastStore((s) => s.push);

  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<SignupFormValues>({
    resolver: zodResolver(signupSchema),
    defaultValues: { name: "", email: "", password: "", confirmPassword: "" },
  });

  const onSubmit = async (values: SignupFormValues) => {
    setFormError(null);
    try {
      // Role is strictly enforced as `fan` on the server; never sent from the client.
      const response = await authService.signup({
        name: values.name,
        email: values.email,
        password: values.password,
      });
      setAuth(response.token, response.user);
      pushToast({
        variant: "success",
        title: "Fan account created",
        description: `Welcome to Krikbuzz Live, ${response.user.name}!`,
      });
      router.replace("/matches");
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.fieldErrors.name) {
          setError("name", { message: err.fieldErrors.name });
        }
        if (err.fieldErrors.email) {
          setError("email", { message: err.fieldErrors.email });
        }
        if (err.fieldErrors.password) {
          setError("password", { message: err.fieldErrors.password });
        }
        setFormError(err.message);
      } else {
        setFormError("Unable to create your account right now. Please try again.");
      }
    }
  };

  return (
    <Card className="mx-auto w-full max-w-md p-6 sm:p-8">
      <div className="mb-6 space-y-1.5 text-center">
        <h1 className="font-display text-2xl font-bold text-white">Join as a fan</h1>
        <p className="text-sm text-slate-400">
          Create your free Krikbuzz Live account to unlock live matches, predictions, and chat.
        </p>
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
          label="Name"
          type="text"
          autoComplete="name"
          placeholder="Your display name"
          error={errors.name?.message}
          {...register("name")}
        />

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
          autoComplete="new-password"
          placeholder="Minimum 8 characters"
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

        <Input
          label="Confirm password"
          type={showConfirmPassword ? "text" : "password"}
          autoComplete="new-password"
          placeholder="Re-enter your password"
          error={errors.confirmPassword?.message}
          rightSlot={
            <button
              type="button"
              onClick={() => setShowConfirmPassword((prev) => !prev)}
              aria-label={showConfirmPassword ? "Hide confirm password" : "Show confirm password"}
              className="rounded-md p-1.5 text-slate-400 transition-colors hover:bg-navy-700 hover:text-slate-100"
            >
              {showConfirmPassword ? (
                <EyeOff className="h-4 w-4" aria-hidden="true" />
              ) : (
                <Eye className="h-4 w-4" aria-hidden="true" />
              )}
            </button>
          }
          {...register("confirmPassword")}
        />

        <Button type="submit" fullWidth size="lg" isLoading={isSubmitting}>
          <UserPlus className="h-4 w-4" aria-hidden="true" />
          {isSubmitting ? "Creating account..." : "Sign up"}
        </Button>
      </form>

      <p className="mt-6 text-center text-sm text-slate-400">
        Already have an account?{" "}
        <Link href="/login" className="font-semibold text-pitch-400 hover:text-pitch-300 hover:underline">
          Log in
        </Link>
      </p>
    </Card>
  );
}
