import { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  Bot,
  Loader2,
  MessageSquareText,
  Send,
  Sparkles,
  User as UserIcon,
  X,
} from "lucide-react";
import { api } from "../api/client";
import type { ChatMessage } from "../api/types";

interface ForensicChatDrawerProps {
  caseId: number | null;
  caseNumber?: string;
  messages: ChatMessage[];
  onMessagesChange: React.Dispatch<React.SetStateAction<ChatMessage[]>>;
}

const SUGGESTED_PROMPTS = [
  "What weapon or anomaly was detected?",
  "Summarize the suspect verification results",
  "Is there evidence of audio or image manipulation?",
  "What should the examiner review next?",
];

export default function ForensicChatDrawer({
  caseId,
  caseNumber,
  messages,
  onMessagesChange,
}: ForensicChatDrawerProps) {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [lastModel, setLastModel] = useState<string>("Qwen2.5-0.5B-Instruct");
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.length, drawerOpen]);

  const ask = async (overridePrompt?: string) => {
    const q = (overridePrompt ?? input).trim();
    if (!q || busy || !caseId) return;
    if (!overridePrompt) setInput("");
    setBusy(true);
    const snapshot = [...messages, { role: "user" as const, content: q }];
    onMessagesChange(snapshot);

    try {
      const response = await api.caseChat(caseId, {
        question: q,
        history: messages.slice(-6),
      });
      setLastModel(response.model);
      onMessagesChange((curr) => [
        ...curr,
        { role: "assistant", content: response.answer },
      ]);
    } catch (err) {
      onMessagesChange((curr) => [
        ...curr,
        {
          role: "assistant",
          content:
            err instanceof Error
              ? `Copilot error: ${err.message}`
              : "Could not reach forensic chat endpoint.",
        },
      ]);
    } finally {
      setBusy(false);
    }
  };

  const renderMessageList = (compact = false) => (
    <div
      className={`space-y-2.5 overflow-y-auto ${
        compact ? "max-h-[340px]" : "max-h-[320px]"
      } pr-1`}
    >
      {!messages.length && (
        <div className="rounded-xl border border-dashed border-slate-400/20 bg-[#090D16]/60 p-4 text-xs text-slate-400">
          <p className="font-medium text-slate-200">
            Forensic Copilot Ready {caseNumber ? `· ${caseNumber}` : ""}
          </p>
          <p className="mt-1">
            Ask grounded follow-up questions about uploaded evidence, biometric
            match scores, weapon detections, or audio transcripts. Answers are
            strictly grounded in stored case results.
          </p>
        </div>
      )}

      {messages.map((msg, idx) => (
        <motion.div
          key={idx}
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          className={`flex gap-2.5 rounded-xl border px-3.5 py-2.5 text-xs leading-relaxed ${
            msg.role === "user"
              ? "ml-6 border-cyan-400/30 bg-cyan-500/10 text-cyan-50"
              : "mr-4 border-slate-400/15 bg-[#090D16]/85 text-slate-200"
          }`}
        >
          <span
            className={`mt-0.5 grid h-6 w-6 shrink-0 place-items-center rounded-lg border ${
              msg.role === "user"
                ? "border-cyan-400/40 bg-cyan-500/20 text-cyan-300"
                : "border-emerald-400/40 bg-emerald-500/15 text-emerald-300"
            }`}
          >
            {msg.role === "user" ? (
              <UserIcon className="h-3.5 w-3.5" />
            ) : (
              <Bot className="h-3.5 w-3.5" />
            )}
          </span>
          <div className="min-w-0 flex-1 whitespace-pre-wrap">{msg.content}</div>
        </motion.div>
      ))}
      <div ref={endRef} />
    </div>
  );

  return (
    <>
      {/* Inline "Ask Follow-Up Questions About This Evidence" Section */}
      <section className="panel-glow overflow-hidden">
        <div className="panel-head">
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-cyan-400" />
            <div>
              <h3 className="text-sm font-semibold text-slate-100">
                Ask Follow-Up Questions About This Evidence
              </h3>
              <p className="font-mono text-[10.5px] text-slate-400">
                Grounded Forensic AI Copilot · {lastModel}
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={() => setDrawerOpen(true)}
            className="btn-ghost !py-1 !text-[11px]"
          >
            <MessageSquareText className="h-3.5 w-3.5 text-cyan-300" />
            Pop-Out Drawer
          </button>
        </div>

        <div className="space-y-3 p-4">
          {/* Quick forensic prompt pills */}
          <div className="flex flex-wrap gap-1.5">
            {SUGGESTED_PROMPTS.map((prompt) => (
              <button
                key={prompt}
                type="button"
                disabled={!caseId || busy}
                onClick={() => void ask(prompt)}
                className="rounded-full border border-cyan-400/25 bg-cyan-500/10 px-3 py-1 text-[11px] text-cyan-200 transition hover:border-cyan-400/55 hover:bg-cyan-500/20 disabled:opacity-40"
              >
                {prompt}
              </button>
            ))}
          </div>

          {renderMessageList(false)}

          <div className="flex gap-2 border-t border-slate-400/15 pt-3">
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") void ask();
              }}
              disabled={!caseId || busy}
              placeholder={
                caseId
                  ? "Ask e.g. 'What caliber weapon was detected?' or 'Summarize prior records'…"
                  : "Upload evidence or select a case to ask grounded forensic questions…"
              }
              className="input flex-1 text-xs"
            />
            <button
              type="button"
              disabled={!caseId || busy || !input.trim()}
              onClick={() => void ask()}
              className="btn-primary !px-4 !text-xs"
            >
              {busy ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Send className="h-3.5 w-3.5" />
              )}
              {busy ? "Thinking…" : "Ask"}
            </button>
          </div>
        </div>
      </section>

      {/* Floating Collapsible Forensic AI Copilot Trigger */}
      <motion.button
        whileHover={{ scale: 1.05 }}
        whileTap={{ scale: 0.96 }}
        type="button"
        onClick={() => setDrawerOpen((o) => !o)}
        aria-label="Toggle Forensic AI Copilot"
        className="fixed bottom-5 right-5 z-40 flex items-center gap-2 rounded-full border border-cyan-400/50 bg-[#0F172A]/95 px-4 py-3 text-xs font-semibold text-cyan-200 shadow-[0_0_30px_rgba(6,182,212,0.3)] backdrop-blur-xl transition hover:border-cyan-300"
      >
        <Bot className="h-4 w-4 text-cyan-300" />
        <span>Forensic Copilot</span>
        {messages.length > 0 && (
          <span className="grid h-5 min-w-[20px] place-items-center rounded-full bg-cyan-500 px-1 font-mono text-[10px] font-bold text-slate-950">
            {messages.length}
          </span>
        )}
      </motion.button>

      {/* Floating Slide-In Drawer */}
      <AnimatePresence>
        {drawerOpen && (
          <motion.aside
            initial={{ opacity: 0, x: 360 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: 360 }}
            transition={{ type: "spring", stiffness: 320, damping: 30 }}
            className="fixed bottom-4 right-4 top-[72px] z-50 flex w-[calc(100vw-2rem)] max-w-md flex-col overflow-hidden rounded-2xl border border-cyan-400/35 bg-[#0B111E]/95 shadow-2xl shadow-black/70 backdrop-blur-xl"
          >
            <div className="flex items-center justify-between border-b border-slate-400/15 bg-[#0F172A] px-4 py-3">
              <div className="flex items-center gap-2">
                <span className="grid h-8 w-8 place-items-center rounded-lg border border-cyan-400/40 bg-cyan-500/15 text-cyan-300">
                  <Bot className="h-4 w-4" />
                </span>
                <div>
                  <h4 className="text-sm font-semibold text-slate-100">
                    Forensic AI Copilot
                  </h4>
                  <p className="font-mono text-[10px] text-emerald-300">
                    {caseNumber ? `GROUNDED: ${caseNumber}` : "SELECT A CASE"}
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setDrawerOpen(false)}
                className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="flex-1 overflow-y-auto p-4">
              <div className="mb-3 flex flex-wrap gap-1.5">
                {SUGGESTED_PROMPTS.slice(0, 3).map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    disabled={!caseId || busy}
                    onClick={() => void ask(prompt)}
                    className="rounded-full border border-cyan-400/25 bg-cyan-500/10 px-2.5 py-1 text-[10.5px] text-cyan-200 hover:border-cyan-400/50 disabled:opacity-40"
                  >
                    {prompt}
                  </button>
                ))}
              </div>
              {renderMessageList(true)}
            </div>

            <div className="border-t border-slate-400/15 bg-[#0F172A]/90 p-3">
              <div className="flex gap-2">
                <input
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") void ask();
                  }}
                  disabled={!caseId || busy}
                  placeholder={
                    caseId
                      ? "Ask about this investigation…"
                      : "Open or create a case first…"
                  }
                  className="input flex-1 text-xs"
                />
                <button
                  type="button"
                  disabled={!caseId || busy || !input.trim()}
                  onClick={() => void ask()}
                  className="btn-primary !px-3 !text-xs"
                >
                  {busy ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Send className="h-3.5 w-3.5" />
                  )}
                </button>
              </div>
              <p className="mt-1.5 text-[10px] text-slate-500">
                Offline local Qwen2.5 model · Decision support only.
              </p>
            </div>
          </motion.aside>
        )}
      </AnimatePresence>
    </>
  );
}
