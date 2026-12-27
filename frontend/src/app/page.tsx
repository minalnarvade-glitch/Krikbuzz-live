"use client";

import Link from "next/link";
import { motion } from "framer-motion";
import {
  Activity,
  ArrowRight,
  BarChart3,
  MessageSquare,
  Sparkles,
  Trophy,
} from "lucide-react";

import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { PageContainer } from "@/components/ui/PageContainer";
import { APP_NAME, APP_TAGLINE } from "@/lib/config";
import { useAuthStore } from "@/store/authStore";

const FEATURES = [
  {
    title: "Live Ball-by-Ball Scores",
    description:
      "Authoritative scoring backed by persistent events with zero-gap WebSocket replay on reconnect.",
    icon: Activity,
  },
  {
    title: "Over Predictions & Leaderboard",
    description:
      "Predict runs before each over begins, earn points for accuracy, and climb the live fan standings.",
    icon: Trophy,
  },
  {
    title: "Moderated Fan Chat",
    description:
      "Real-time match rooms protected by rate limiting and automated content moderation.",
    icon: MessageSquare,
  },
  {
    title: "AI Commentary & Ask the Match",
    description:
      "Asynchronous ball-by-ball commentary plus grounded Q&A driven strictly by stored match facts.",
    icon: Sparkles,
  },
  {
    title: "Match Analytics",
    description:
      "Batter and bowler figures, over-by-over progression, powerplay totals, extras, and win estimates.",
    icon: BarChart3,
  },
];

export default function HomePage() {
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);

  return (
    <div className="broadcast-grid">
      <PageContainer className="py-14 sm:py-20">
        <motion.section
          initial={{ opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.35 }}
          className="mx-auto max-w-3xl text-center"
        >
          <span className="inline-flex items-center gap-2 rounded-full border border-pitch-500/40 bg-pitch-500/10 px-3.5 py-1 text-xs font-semibold tracking-wider text-pitch-400">
            REAL-TIME CRICKET PLATFORM
          </span>

          <h1 className="mt-5 font-display text-4xl font-extrabold tracking-tight text-white sm:text-6xl">
            {APP_NAME}
          </h1>

          <p className="mt-3 font-display text-lg font-semibold text-pitch-400 sm:text-2xl">
            {APP_TAGLINE}
          </p>

          <p className="mx-auto mt-5 max-w-2xl text-base leading-relaxed text-slate-300 sm:text-lg">
            Follow live cricket with reliable real-time scoring, fan predictions, moderated match
            chat, grounded AI commentary, and transparent match analytics — all powered by a single
            authoritative event stream.
          </p>

          <div className="mt-8 flex flex-col items-center justify-center gap-3 sm:flex-row">
            {isAuthenticated ? (
              <Link href="/matches">
                <Button size="lg">
                  Browse Matches
                  <ArrowRight className="h-4 w-4" aria-hidden="true" />
                </Button>
              </Link>
            ) : (
              <>
                <Link href="/signup">
                  <Button size="lg">
                    Create fan account
                    <ArrowRight className="h-4 w-4" aria-hidden="true" />
                  </Button>
                </Link>
                <Link href="/login">
                  <Button variant="secondary" size="lg">
                    Log in
                  </Button>
                </Link>
              </>
            )}
          </div>

          <div className="mt-6 flex flex-col items-center gap-2">
            <Link
              href="/matches/demo"
              className="inline-flex flex-wrap items-center justify-center gap-2.5 rounded-xl border border-amber-500/45 bg-amber-500/10 px-5 py-3 text-sm font-bold text-amber-200 transition-colors hover:border-amber-400 hover:bg-amber-500/20 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-400"
            >
              <span className="rounded-full border border-amber-400/50 bg-amber-500/20 px-2 py-0.5 text-[10px] font-extrabold tracking-wider text-amber-300">
                SIMULATED DEMO
              </span>
              <span>Explore Live Demo Match Centre</span>
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Link>
            <p className="max-w-xl text-xs text-slate-400">
              Try live WebSocket replay, over predictions, leaderboard, moderated fan chat, AI
              commentary, and Ask the Match using our separate simulated match.
            </p>
          </div>
        </motion.section>

        <section aria-labelledby="features-heading" className="mt-16 sm:mt-24">
          <div className="mb-8 text-center">
            <h2 id="features-heading" className="font-display text-2xl font-bold text-white sm:text-3xl">
              Built for real fans
            </h2>
            <p className="mt-2 text-sm text-slate-400 sm:text-base">
              Sign in to view live matches returned by the backend — no fabricated scores or mock fixtures.
            </p>
          </div>

          <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {FEATURES.map((feature, index) => {
              const Icon = feature.icon;
              return (
                <motion.div
                  key={feature.title}
                  initial={{ opacity: 0, y: 12 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.25, delay: 0.05 * index }}
                >
                  <Card className="h-full space-y-3">
                    <div className="inline-flex h-10 w-10 items-center justify-center rounded-xl bg-pitch-500/15 text-pitch-400">
                      <Icon className="h-5 w-5" aria-hidden="true" />
                    </div>
                    <h3 className="font-display text-lg font-semibold text-white">
                      {feature.title}
                    </h3>
                    <p className="text-sm leading-relaxed text-slate-400">
                      {feature.description}
                    </p>
                  </Card>
                </motion.div>
              );
            })}
          </div>
        </section>
      </PageContainer>
    </div>
  );
}
