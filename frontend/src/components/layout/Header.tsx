"use client";

import { useState } from "react";
import Link from "next/link";
import { Menu, X } from "lucide-react";

import { Navigation } from "@/components/layout/Navigation";
import { APP_NAME, APP_TAGLINE } from "@/lib/config";

export function Header() {
  const [menuOpen, setMenuOpen] = useState(false);

  return (
    <header className="sticky top-0 z-40 border-b border-navy-700/80 bg-navy-950/85 backdrop-blur-md">
      <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4 sm:px-6 lg:px-8">
        <Link
          href="/"
          className="flex items-center gap-2.5 rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-pitch-400"
        >
          <span
            aria-hidden="true"
            className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-pitch-400 to-pitch-700 text-sm font-black text-navy-950 shadow-glow"
          >
            KB
          </span>
          <div className="flex flex-col leading-tight">
            <span className="font-display text-sm font-extrabold tracking-wider text-white sm:text-base">
              {APP_NAME}
            </span>
            <span className="hidden text-[11px] font-medium text-slate-400 sm:block">
              {APP_TAGLINE}
            </span>
          </div>
        </Link>

        <div className="hidden md:block">
          <Navigation />
        </div>

        <button
          type="button"
          onClick={() => setMenuOpen((prev) => !prev)}
          aria-expanded={menuOpen}
          aria-controls="mobile-nav"
          aria-label={menuOpen ? "Close navigation menu" : "Open navigation menu"}
          className="inline-flex h-10 w-10 items-center justify-center rounded-lg border border-navy-700 bg-navy-800/80 text-slate-200 transition-colors hover:bg-navy-700 md:hidden"
        >
          {menuOpen ? <X className="h-5 w-5" aria-hidden="true" /> : <Menu className="h-5 w-5" aria-hidden="true" />}
        </button>
      </div>

      {menuOpen && (
        <div id="mobile-nav" className="border-t border-navy-700/80 bg-navy-900/95 px-4 md:hidden">
          <Navigation mobile onNavigate={() => setMenuOpen(false)} />
        </div>
      )}
    </header>
  );
}
