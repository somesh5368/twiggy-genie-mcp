import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Loader2,
  Send,
  Sparkles,
  Trash2,
  X,
  Zap,
} from "lucide-react";
import type { CartItem, ChatMessage, SuggestedDish, UserProfile } from "../types";
import { DishCardGrid } from "./DishCardGrid";
import { ToolTraceList } from "./ToolTraceList";

interface ChatPanelProps {
  user: UserProfile | null;
  messages: ChatMessage[];
  cartItems: CartItem[];
  sending: boolean;
  cartBusy: boolean;
  showConfirmBanner: boolean;
  isHighValueConfirm: boolean;
  cartTotal: number;
  onSend: (text: string) => void;
  onAddDish: (dish: SuggestedDish) => void;
  onUpdateQty: (dishId: string, quantity: number) => void;
  onClearChat: () => void;
  onQuickDemo: () => void;
  onOpenAuth: () => void;
}

function renderInlineBold(text: string) {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return (
        <strong key={idx} className="font-bold text-slate-900">
          {part.slice(2, -2)}
        </strong>
      );
    }
    return <span key={idx}>{part}</span>;
  });
}

function RichMessageText({ content }: { content: string }) {
  const lines = content.split(/\r?\n/);
  return (
    <div className="space-y-1">
      {lines.map((line, i) => {
        const trimmed = line.trim();
        if (!trimmed) return <div key={i} className="h-1" />;
        // Clean bullet lines
        if (/^[-*•]\s+/.test(trimmed)) {
          return (
            <div key={i} className="flex items-start gap-1.5 pl-1">
              <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-twiggy-500" />
              <span>{renderInlineBold(trimmed.replace(/^[-*•]\s+/, ""))}</span>
            </div>
          );
        }
        return (
          <p key={i} className="break-words">
            {renderInlineBold(line)}
          </p>
        );
      })}
    </div>
  );
}

const STARTER_CHIPS = [
  "Spicy veg under ₹300, no peanuts",
  "Order Chinese veg, no soy",
  "Make it two",
  "Order something nice",
  "Track my last order",
];

export function ChatPanel({
  user,
  messages,
  cartItems,
  sending,
  cartBusy,
  showConfirmBanner,
  isHighValueConfirm,
  cartTotal,
  onSend,
  onAddDish,
  onUpdateQty,
  onClearChat,
  onQuickDemo,
  onOpenAuth,
}: ChatPanelProps) {
  const [input, setInput] = useState("");
  const endRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending]);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    const trimmed = input.trim();
    if (!trimmed || sending || !user) return;
    setInput("");
    onSend(trimmed);
  };

  return (
    <section className="flex flex-col rounded-2xl border border-slate-200/90 bg-white shadow-sm overflow-hidden min-h-[540px] lg:h-[calc(100vh-112px)]">
      {/* Panel header */}
      <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3 bg-gradient-to-r from-twiggy-50/70 via-white to-amber-50/50">
        <div className="flex items-center gap-2">
          <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-twiggy-100 text-twiggy-600">
            <Sparkles className="h-4 w-4" />
          </div>
          <div>
            <h2 className="text-sm font-bold text-slate-900">Genie Concierge</h2>
            <p className="text-[11px] text-slate-500">
              Live SSE stream &middot; visible MCP tool traces
            </p>
          </div>
        </div>

        {messages.length > 0 && (
          <button
            type="button"
            onClick={onClearChat}
            disabled={sending}
            className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-medium text-slate-500 hover:bg-slate-100 hover:text-slate-800 disabled:opacity-50"
          >
            <Trash2 className="h-3.5 w-3.5" />
            New Chat
          </button>
        )}
      </div>

      {/* Messages area */}
      <div className="flex-1 overflow-y-auto nice-scroll px-4 py-4 space-y-4">
        {!user ? (
          <div className="flex h-full flex-col items-center justify-center text-center px-6 py-10">
            <div className="mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-twiggy-500 to-amber-500 text-white shadow-lg shadow-twiggy-500/25">
              <Sparkles className="h-7 w-7" />
            </div>
            <h3 className="text-lg font-extrabold text-slate-900">
              Order safely in English or Hinglish
            </h3>
            <p className="mt-1.5 max-w-md text-sm text-slate-500">
              Every diet rule, allergen check, overnight schedule, and confirmation
              gate runs deterministically on the backend before an order can go through.
            </p>
            <div className="mt-5 flex flex-wrap items-center justify-center gap-2.5">
              <button
                type="button"
                onClick={onQuickDemo}
                className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-twiggy-500 to-amber-500 px-4 py-2.5 text-sm font-bold text-white shadow-md shadow-twiggy-500/25 hover:from-twiggy-600 hover:to-amber-600"
              >
                <Zap className="h-4 w-4" />
                Start Quick Demo Profile
              </button>
              <button
                type="button"
                onClick={onOpenAuth}
                className="rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm font-semibold text-slate-700 hover:bg-slate-50"
              >
                Login / Sign Up
              </button>
            </div>
          </div>
        ) : messages.length === 0 ? (
          <div className="flex h-full flex-col items-center justify-center text-center px-4 py-8">
            <p className="text-xs font-bold uppercase tracking-wider text-twiggy-600 mb-1.5">
              Ready for {user.city}
            </p>
            <h3 className="text-base font-bold text-slate-900">
              What are you craving today?
            </h3>
            <p className="mt-1 max-w-sm text-xs text-slate-500">
              Try a starter prompt below — watch each MCP tool call run live under Genie&apos;s reply.
            </p>
            <div className="mt-4 flex flex-wrap justify-center gap-2 max-w-lg">
              {STARTER_CHIPS.map((chip) => (
                <button
                  key={chip}
                  type="button"
                  disabled={sending}
                  onClick={() => onSend(chip)}
                  className="rounded-full border border-twiggy-200 bg-twiggy-50/70 px-3 py-1.5 text-xs font-semibold text-twiggy-700 hover:bg-twiggy-100 hover:border-twiggy-300 transition-colors"
                >
                  {chip}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((msg) => (
            <div
              key={msg.id}
              className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}
            >
              <div
                className={`rounded-2xl px-3.5 py-2.5 text-sm leading-relaxed ${
                  msg.role === "user"
                    ? "max-w-[85%] bg-slate-900 text-white rounded-br-md shadow-sm"
                    : msg.suggestedDishes && msg.suggestedDishes.length > 0
                      ? "w-full max-w-[96%] bg-slate-100/75 text-slate-900 border border-slate-200/80 rounded-bl-md"
                      : "max-w-[88%] bg-slate-100/80 text-slate-900 border border-slate-200/70 rounded-bl-md"
                }`}
              >
                {msg.content ? (
                  msg.role === "user" ? (
                    <p className="whitespace-pre-wrap break-words">{msg.content}</p>
                  ) : (
                    <RichMessageText content={msg.content} />
                  )
                ) : msg.isStreaming ? (
                  <span className="inline-flex items-center gap-2 text-xs text-slate-500">
                    <Loader2 className="h-3.5 w-3.5 animate-spin text-twiggy-500" />
                    Thinking &amp; running tools...
                  </span>
                ) : null}

                {msg.role === "assistant" &&
                  msg.suggestedDishes &&
                  msg.suggestedDishes.length > 0 && (
                    <DishCardGrid
                      dishes={msg.suggestedDishes}
                      cartItems={cartItems}
                      busy={cartBusy || sending}
                      onAddDish={onAddDish}
                      onUpdateQty={onUpdateQty}
                    />
                  )}

                {msg.role === "assistant" && msg.toolTraces && (
                  <ToolTraceList traces={msg.toolTraces} />
                )}

                {msg.role === "assistant" && msg.meta && (
                  <div className="mt-2 flex flex-wrap items-center gap-2 text-[10px] text-slate-400">
                    <span>{msg.meta.latency_ms} ms</span>
                    <span>&middot;</span>
                    <span>{msg.meta.tool_calls_count} tool(s)</span>
                    <span>&middot;</span>
                    <span>${msg.meta.estimated_cost_usd.toFixed(5)}</span>
                  </div>
                )}
              </div>
            </div>
          ))
        )}
        <div ref={endRef} />
      </div>

      {/* Confirmation banner (normal preview or > ₹2,000 high-value gate) */}
      {user && showConfirmBanner && (
        <div
          className={`mx-3 mb-2 rounded-xl border p-3 flex flex-wrap items-center justify-between gap-2 ${
            isHighValueConfirm
              ? "border-amber-300 bg-amber-50 text-amber-950"
              : "border-emerald-200 bg-emerald-50 text-emerald-950"
          }`}
        >
          <div className="flex items-start gap-2 min-w-0">
            {isHighValueConfirm ? (
              <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600 mt-0.5" />
            ) : (
              <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600 mt-0.5" />
            )}
            <div className="text-xs">
              <p className="font-bold">
                {isHighValueConfirm
                  ? `High-value order: ₹${cartTotal} exceeds ₹2,000`
                  : `Ready to place order (₹${cartTotal})?`}
              </p>
              <p className="text-[11px] opacity-80">
                {isHighValueConfirm
                  ? "Explicit re-confirmation is required before placing this order."
                  : "Review your cart preview on the right, then confirm to place."}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              disabled={sending}
              onClick={() => onSend("Cancel, do not place the order yet.")}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              <X className="h-3.5 w-3.5" />
              Cancel
            </button>
            <button
              type="button"
              disabled={sending}
              onClick={() =>
                onSend(
                  isHighValueConfirm
                    ? `Yes, I explicitly confirm the high-value order of ₹${cartTotal}. Place the order.`
                    : "Yes, confirm and place the order."
                )
              }
              className={`inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-bold text-white disabled:opacity-50 ${
                isHighValueConfirm
                  ? "bg-amber-600 hover:bg-amber-700"
                  : "bg-emerald-600 hover:bg-emerald-700"
              }`}
            >
              <CheckCircle2 className="h-3.5 w-3.5" />
              {isHighValueConfirm ? "Confirm >₹2,000 & Place" : "Yes, place order"}
            </button>
          </div>
        </div>
      )}

      {/* Starter chips bar when conversation is active */}
      {user && messages.length > 0 && (
        <div className="flex gap-1.5 overflow-x-auto px-3 pb-2 nice-scroll">
          {STARTER_CHIPS.map((chip) => (
            <button
              key={chip}
              type="button"
              disabled={sending}
              onClick={() => onSend(chip)}
              className="shrink-0 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-[11px] font-medium text-slate-600 hover:border-twiggy-300 hover:bg-twiggy-50 hover:text-twiggy-700 disabled:opacity-50 transition-colors"
            >
              {chip}
            </button>
          ))}
        </div>
      )}

      {/* Composer */}
      <form
        onSubmit={handleSubmit}
        className="flex items-center gap-2 border-t border-slate-100 bg-slate-50/70 p-3"
      >
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          disabled={!user || sending}
          placeholder={
            user
              ? 'Ask Genie… e.g. "Spicy veg under ₹300, no peanuts" or "haan order kar do"'
              : "Sign in or start a Quick Demo Profile to chat"
          }
          className="flex-1 rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm placeholder:text-slate-400 focus:border-twiggy-500 focus:outline-none focus:ring-2 focus:ring-twiggy-100 disabled:bg-slate-100 disabled:text-slate-400"
        />
        <button
          type="submit"
          disabled={!user || sending || !input.trim()}
          className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-twiggy-500 to-amber-500 text-white shadow-sm hover:from-twiggy-600 hover:to-amber-600 disabled:opacity-50 transition-all"
          title="Send message"
        >
          {sending ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <Send className="h-4 w-4" />
          )}
        </button>
      </form>
    </section>
  );
}
