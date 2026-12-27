"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { LogOut } from "lucide-react";

import { Button } from "@/components/ui/Button";
import { cn } from "@/lib/cn";
import { useAuthStore } from "@/store/authStore";
import { useToastStore } from "@/store/toastStore";

interface NavigationProps {
  onNavigate?: () => void;
  mobile?: boolean;
}

export function Navigation({ onNavigate, mobile = false }: NavigationProps) {
  const pathname = usePathname();
  const router = useRouter();
  const isHydrated = useAuthStore((s) => s.isHydrated);
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const user = useAuthStore((s) => s.user);
  const clearAuth = useAuthStore((s) => s.clearAuth);
  const pushToast = useToastStore((s) => s.push);

  const handleLogout = () => {
    clearAuth();
    pushToast({
      variant: "info",
      title: "Signed out",
      description: "You have been logged out of Krikbuzz Live.",
    });
    onNavigate?.();
    router.push("/login");
  };

  const navLinks = [
    { href: "/", label: "Home", badge: null },
    { href: "/matches", label: "Matches", badge: null },
    { href: "/matches/demo", label: "Live Demo", badge: "SIMULATED" },
  ];

  return (
    <nav
      aria-label="Primary navigation"
      className={cn(
        mobile ? "flex flex-col gap-2 py-3" : "flex items-center gap-2"
      )}
    >
      {navLinks.map((link) => {
        const active =
          link.href === "/"
            ? pathname === "/"
            : link.href === "/matches/demo"
            ? pathname === "/matches/demo"
            : pathname === link.href ||
              (pathname.startsWith(`${link.href}/`) && pathname !== "/matches/demo");
        return (
          <Link
            key={link.href}
            href={link.href}
            onClick={onNavigate}
            title={link.badge ? "Simulated Demo Match Centre" : undefined}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
              active
                ? "bg-navy-700/90 text-pitch-400"
                : "text-slate-300 hover:bg-navy-800 hover:text-white"
            )}
          >
            <span>{link.label}</span>
            {link.badge && (
              <span className="rounded-full border border-amber-500/40 bg-amber-500/15 px-1.5 py-0.5 text-[9px] font-bold tracking-wider text-amber-300">
                {link.badge}
              </span>
            )}
          </Link>
        );
      })}

      <div
        className={cn(
          mobile
            ? "mt-2 flex flex-col gap-2 border-t border-navy-700 pt-3"
            : "ml-2 flex items-center gap-2 border-l border-navy-700 pl-3"
        )}
      >
        {!isHydrated ? (
          <span className="h-9 w-24 rounded-lg bg-navy-800/80" aria-hidden="true" />
        ) : isAuthenticated && user ? (
          <>
            <span className="truncate px-2 text-sm text-slate-300" data-testid="nav-user-name">
              {user.name}
            </span>
            <Button
              variant="secondary"
              size="sm"
              onClick={handleLogout}
              className={mobile ? "w-full justify-center" : ""}
            >
              <LogOut className="h-4 w-4" aria-hidden="true" />
              Log out
            </Button>
          </>
        ) : (
          <>
            <Link href="/login" onClick={onNavigate} className={mobile ? "w-full" : ""}>
              <Button variant="ghost" size="sm" fullWidth={mobile}>
                Log in
              </Button>
            </Link>
            <Link href="/signup" onClick={onNavigate} className={mobile ? "w-full" : ""}>
              <Button variant="primary" size="sm" fullWidth={mobile}>
                Sign up
              </Button>
            </Link>
          </>
        )}
      </div>
    </nav>
  );
}
