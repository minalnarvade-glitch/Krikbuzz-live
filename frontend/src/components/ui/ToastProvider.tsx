"use client";

import { AnimatePresence, motion } from "framer-motion";
import { AlertCircle, CheckCircle2, Info, X } from "lucide-react";

import { cn } from "@/lib/cn";
import { useToastStore, type ToastVariant } from "@/store/toastStore";

const variantStyles: Record<ToastVariant, string> = {
  success: "border-pitch-500/50 bg-navy-800 text-slate-100",
  error: "border-red-500/50 bg-navy-800 text-slate-100",
  info: "border-sky-500/50 bg-navy-800 text-slate-100",
};

function ToastIcon({ variant }: { variant: ToastVariant }) {
  if (variant === "success") {
    return <CheckCircle2 className="h-5 w-5 shrink-0 text-pitch-400" aria-hidden="true" />;
  }
  if (variant === "error") {
    return <AlertCircle className="h-5 w-5 shrink-0 text-red-400" aria-hidden="true" />;
  }
  return <Info className="h-5 w-5 shrink-0 text-sky-400" aria-hidden="true" />;
}

export function ToastProvider() {
  const toasts = useToastStore((s) => s.toasts);
  const dismiss = useToastStore((s) => s.dismiss);

  return (
    <div
      aria-live="polite"
      aria-label="Notifications"
      className="pointer-events-none fixed bottom-4 right-4 z-50 flex w-full max-w-sm flex-col gap-2 px-4 sm:px-0"
    >
      <AnimatePresence>
        {toasts.map((toast) => (
          <motion.div
            key={toast.id}
            initial={{ opacity: 0, y: 16, scale: 0.96 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 8, scale: 0.96 }}
            transition={{ duration: 0.18 }}
            role={toast.variant === "error" ? "alert" : "status"}
            className={cn(
              "pointer-events-auto flex items-start gap-3 rounded-xl border p-3.5 shadow-card backdrop-blur-md",
              variantStyles[toast.variant]
            )}
          >
            <ToastIcon variant={toast.variant} />
            <div className="min-w-0 flex-1">
              <p className="text-sm font-semibold text-white">{toast.title}</p>
              {toast.description && (
                <p className="mt-0.5 text-xs text-slate-300">{toast.description}</p>
              )}
            </div>
            <button
              type="button"
              onClick={() => dismiss(toast.id)}
              aria-label="Dismiss notification"
              className="rounded-md p-1 text-slate-400 transition-colors hover:bg-navy-700 hover:text-white"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </motion.div>
        ))}
      </AnimatePresence>
    </div>
  );
}
