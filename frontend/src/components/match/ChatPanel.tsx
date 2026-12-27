"use client";

import { useState, type FormEvent } from "react";
import { AlertCircle, Send } from "lucide-react";

import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { ApiError } from "@/services/apiClient";
import { matchCentreService } from "@/services/matchCentreService";
import { useAuthStore } from "@/store/authStore";
import { useMatchStore } from "@/store/matchStore";
import type { ChatMessageItem } from "@/types/match";

interface ChatPanelProps {
  matchRef: string;
  messages: ChatMessageItem[];
  hasMore: boolean;
  nextBefore: number | null;
}

function formatTime(iso: string | null): string {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  } catch {
    return "";
  }
}

export function ChatPanel({ matchRef, messages, hasMore, nextBefore }: ChatPanelProps) {
  const token = useAuthStore((s) => s.token);
  const addChatMessage = useMatchStore((s) => s.addChatMessage);
  const prependChatHistory = useMatchStore((s) => s.prependChatHistory);

  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleLoadOlder = async () => {
    if (!hasMore || !nextBefore || loadingMore) return;
    setLoadingMore(true);
    try {
      const res = await matchCentreService.getChatHistory(matchRef, { limit: 50, before: nextBefore });
      prependChatHistory(res.messages, res.has_more, res.next_before);
    } catch {
      setError("Could not load older messages.");
    } finally {
      setLoadingMore(false);
    }
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!token || sending) return;
    const cleaned = text.trim();
    if (!cleaned) {
      setError("Enter a message before sending.");
      return;
    }

    setError(null);
    setSending(true);
    try {
      const saved = await matchCentreService.postChatMessage(matchRef, cleaned, token);
      // Show only after server acceptance; deduplicated by message id against WS echo
      addChatMessage(saved);
      setText("");
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 429) {
          setError(`Rate limit reached: ${err.message}`);
        } else if (err.status === 422) {
          setError(
            err.message.toLowerCase().includes("moderation")
              ? err.message
              : `Moderation blocked: ${err.message}`
          );
        } else {
          setError(err.message);
        }
      } else {
        setError("Failed to send message.");
      }
    } finally {
      setSending(false);
    }
  };

  return (
    <Card className="flex h-full flex-col gap-3">
      <div className="flex items-center justify-between gap-2">
        <h2 className="font-display text-lg font-bold text-white">Fan chat</h2>
        <span className="text-[11px] text-slate-400">Moderated • 5 msgs / 10s</span>
      </div>

      {hasMore && (
        <Button
          variant="ghost"
          size="sm"
          onClick={() => void handleLoadOlder()}
          isLoading={loadingMore}
          className="self-center text-xs"
        >
          Load older messages
        </Button>
      )}

      <div
        className="max-h-[320px] min-h-[180px] flex-1 space-y-2.5 overflow-y-auto rounded-xl border border-navy-700/70 bg-navy-950/50 p-3"
        data-testid="chat-list"
      >
        {messages.length === 0 ? (
          <p className="py-8 text-center text-xs text-slate-400">
            No messages yet. Start the match conversation.
          </p>
        ) : (
          messages.map((m) => (
            <div key={m.id} className="space-y-0.5 rounded-lg bg-navy-800/80 px-3 py-2 text-sm">
              <div className="flex items-baseline justify-between gap-2">
                <span className="font-semibold text-pitch-400">{m.user_name || m.name}</span>
                <span className="text-[10px] text-slate-500">{formatTime(m.created_at)}</span>
              </div>
              <p className="break-words text-slate-100">{m.text}</p>
            </div>
          ))
        )}
      </div>

      {error && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-lg border border-red-500/40 bg-red-950/30 p-2.5 text-xs text-red-200"
        >
          <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-red-400" aria-hidden="true" />
          <span>{error}</span>
        </div>
      )}

      <form onSubmit={handleSubmit} className="flex gap-2">
        <input
          type="text"
          value={text}
          onChange={(e) => setText(e.target.value)}
          maxLength={500}
          placeholder={token ? "Share your reaction..." : "Log in to chat"}
          aria-label="Chat message"
          disabled={!token || sending}
          className="min-w-0 flex-1 rounded-lg border border-navy-600 bg-navy-900 px-3 py-2 text-sm text-white placeholder:text-slate-500 focus:border-pitch-400 focus:outline-none disabled:opacity-50"
        />
        <Button type="submit" size="sm" isLoading={sending} disabled={!token || sending}>
          <Send className="h-4 w-4" aria-hidden="true" />
          <span className="sr-only sm:not-sr-only">Send</span>
        </Button>
      </form>
    </Card>
  );
}
