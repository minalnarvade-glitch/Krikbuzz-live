"use client";

import { useRef, useState, type FormEvent } from "react";
import { HelpCircle, Mic, MicOff, Send } from "lucide-react";

import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { cn } from "@/lib/cn";
import { ApiError } from "@/services/apiClient";
import { matchCentreService } from "@/services/matchCentreService";
import { useAuthStore } from "@/store/authStore";
import { useMatchStore } from "@/store/matchStore";

const SUGGESTED_QUESTIONS = [
  "What is the current score?",
  "How many runs are needed?",
  "Who is batting?",
  "What happened in the last over?",
  "What is the current run rate?",
];

interface AskMatchPanelProps {
  matchRef: string;
}

interface SpeechRecognitionAlternativeLike {
  transcript: string;
}

interface SpeechRecognitionResultLike {
  0: SpeechRecognitionAlternativeLike;
}

interface SpeechRecognitionEventLike {
  results: ArrayLike<SpeechRecognitionResultLike>;
}

interface SpeechRecognitionLike {
  lang: string;
  interimResults: boolean;
  maxAlternatives: number;
  onresult: ((ev: SpeechRecognitionEventLike) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

type SpeechRecognitionCtor = new () => SpeechRecognitionLike;

function getSpeechRecognitionCtor(): SpeechRecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as {
    SpeechRecognition?: SpeechRecognitionCtor;
    webkitSpeechRecognition?: SpeechRecognitionCtor;
  };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

export function AskMatchPanel({ matchRef }: AskMatchPanelProps) {
  const token = useAuthStore((s) => s.token);
  const history = useMatchStore((s) => s.askHistory);
  const addAskTurn = useMatchStore((s) => s.addAskTurn);

  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [voiceSupported] = useState<boolean>(() => Boolean(getSpeechRecognitionCtor()));
  const [listening, setListening] = useState(false);
  const [voiceNotice, setVoiceNotice] = useState<string | null>(null);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const turnSeqRef = useRef(0);

  const submitQuestion = async (raw: string) => {
    const cleaned = raw.trim();
    if (!token || !cleaned || asking) return;
    setAsking(true);
    setQuestion("");

    turnSeqRef.current += 1;
    const turnId = `ask-${turnSeqRef.current}`;
    try {
      const res = await matchCentreService.askMatch(matchRef, cleaned, token);
      addAskTurn({
        id: turnId,
        question: cleaned,
        answer: res.answer,
        grounded: res.sources?.grounded,
      });
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "Could not answer that question right now.";
      addAskTurn({
        id: turnId,
        question: cleaned,
        answer: msg,
        error: true,
      });
    } finally {
      setAsking(false);
    }
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    void submitQuestion(question);
  };

  const handleVoiceToggle = () => {
    if (!token) return;
    if (listening && recognitionRef.current) {
      recognitionRef.current.stop();
      setListening(false);
      return;
    }
    const Ctor = getSpeechRecognitionCtor();
    if (!Ctor) {
      setVoiceNotice("Voice input is not supported in this browser. Please type your question.");
      return;
    }
    setVoiceNotice(null);
    const rec = new Ctor();
    rec.lang = "en-US";
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    rec.onresult = (ev) => {
      const transcript = ev.results?.[0]?.[0]?.transcript?.trim() ?? "";
      setListening(false);
      if (transcript) {
        setQuestion(transcript);
        void submitQuestion(transcript);
      }
    };
    rec.onerror = () => {
      setListening(false);
      setVoiceNotice("Could not capture voice input. You can still type your question below.");
    };
    rec.onend = () => {
      setListening(false);
    };
    recognitionRef.current = rec;
    setListening(true);
    try {
      rec.start();
    } catch {
      setListening(false);
      setVoiceNotice("Microphone could not start. Please type your question instead.");
    }
  };

  return (
    <Card className="space-y-3">
      <div className="flex items-center gap-2">
        <HelpCircle className="h-4 w-4 text-pitch-400" aria-hidden="true" />
        <h2 className="font-display text-lg font-bold text-white">Ask the Match</h2>
      </div>
      <p className="text-xs text-slate-400">
        Answers are grounded strictly in persisted match data returned by the backend.
      </p>

      <div className="flex flex-wrap gap-1.5">
        {SUGGESTED_QUESTIONS.map((q) => (
          <button
            key={q}
            type="button"
            disabled={!token || asking}
            onClick={() => void submitQuestion(q)}
            className="rounded-full border border-navy-600 bg-navy-900 px-2.5 py-1 text-[11px] text-slate-300 transition-colors hover:border-pitch-500/60 hover:text-white disabled:opacity-50"
          >
            {q}
          </button>
        ))}
      </div>

      <div className="max-h-[260px] space-y-2.5 overflow-y-auto pr-1" data-testid="ask-history">
        {history.length === 0 ? (
          <p className="py-4 text-center text-xs text-slate-500">
            Ask a question above to query live match facts.
          </p>
        ) : (
          history.map((turn) => (
            <div key={turn.id} className="space-y-1.5 rounded-xl border border-navy-700 bg-navy-900/60 p-3 text-xs">
              <p className="font-semibold text-white">Q: {turn.question}</p>
              <p
                className={cn(
                  "leading-relaxed",
                  turn.error ? "text-red-300" : turn.grounded === false ? "text-amber-300" : "text-slate-200"
                )}
              >
                {turn.answer}
              </p>
            </div>
          ))
        )}
      </div>

      {voiceNotice && (
        <p className="text-[11px] text-amber-300" data-testid="voice-ask-notice">
          {voiceNotice}
        </p>
      )}
      {!voiceSupported && (
        <p className="text-[11px] text-slate-500" data-testid="voice-ask-unsupported">
          Voice input unavailable in this browser — type any question below.
        </p>
      )}

      <form onSubmit={handleSubmit} className="flex gap-2">
        <input
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder={token ? "Ask about score, batters, overs..." : "Log in to ask"}
          aria-label="Ask the match question"
          disabled={!token || asking}
          className="min-w-0 flex-1 rounded-lg border border-navy-600 bg-navy-900 px-3 py-2 text-sm text-white placeholder:text-slate-500 focus:border-pitch-400 focus:outline-none disabled:opacity-50"
        />
        <Button
          type="button"
          variant="secondary"
          size="sm"
          onClick={handleVoiceToggle}
          disabled={!token || asking}
          aria-label={listening ? "Stop voice input" : "Ask by voice"}
          data-testid="voice-ask-button"
          title={
            voiceSupported
              ? "Speak your question (converts to text for Ask the Match)"
              : "Voice input not supported in this browser"
          }
        >
          {listening ? (
            <MicOff className="h-4 w-4 text-red-300" aria-hidden="true" />
          ) : (
            <Mic className="h-4 w-4" aria-hidden="true" />
          )}
        </Button>
        <Button type="submit" size="sm" isLoading={asking} disabled={!token || asking || !question.trim()}>
          <Send className="h-4 w-4" aria-hidden="true" />
          <span className="sr-only sm:not-sr-only">Ask</span>
        </Button>
      </form>
    </Card>
  );
}
