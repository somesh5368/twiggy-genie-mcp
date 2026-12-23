import {
  LogOut,
  MapPin,
  ShieldAlert,
  Sparkles,
  UserCircle2,
  Wallet,
  Zap,
} from "lucide-react";
import type { UserProfile } from "../types";

interface HeaderProps {
  user: UserProfile | null;
  connected: boolean | null;
  demoLoading: boolean;
  onQuickDemo: () => void;
  onOpenAuth: () => void;
  onLogout: () => void;
}

const DIET_LABELS: Record<string, string> = {
  veg: "VEG",
  jain: "JAIN",
  eggetarian: "EGG",
  nonveg: "NON-VEG",
};

const DIET_STYLES: Record<string, string> = {
  veg: "bg-emerald-500/15 text-emerald-300 border-emerald-400/30",
  jain: "bg-lime-500/15 text-lime-300 border-lime-400/30",
  eggetarian: "bg-amber-500/15 text-amber-300 border-amber-400/30",
  nonveg: "bg-rose-500/15 text-rose-300 border-rose-400/30",
};

export function Header({
  user,
  connected,
  demoLoading,
  onQuickDemo,
  onOpenAuth,
  onLogout,
}: HeaderProps) {
  return (
    <header className="sticky top-0 z-30 border-b border-slate-800/80 bg-slate-950/95 text-white backdrop-blur-md">
      <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
        {/* Branding + Live badge */}
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-twiggy-500 to-amber-500 shadow-lg shadow-twiggy-600/30">
            <Sparkles className="h-5 w-5 text-white" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-lg font-extrabold tracking-tight leading-none">
                Twiggy <span className="text-twiggy-400">Genie</span>
              </h1>
              <span
                className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[10px] font-semibold border ${
                  connected === true
                    ? "border-emerald-500/30 bg-emerald-500/15 text-emerald-300"
                    : connected === false
                      ? "border-rose-500/30 bg-rose-500/15 text-rose-300"
                      : "border-slate-700 bg-slate-800 text-slate-300"
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    connected === true
                      ? "bg-emerald-400 animate-pulse"
                      : connected === false
                        ? "bg-rose-400"
                        : "bg-slate-400"
                  }`}
                />
                {connected === true
                  ? "Live"
                  : connected === false
                    ? "Offline"
                    : "Checking"}
              </span>
            </div>
            <p className="text-[11px] text-slate-400 mt-0.5">
              Guardrail-first AI Ordering &middot; MCP Streamable HTTP
            </p>
          </div>
        </div>

        {/* Active profile pill */}
        {user && (
          <div className="order-3 flex w-full flex-wrap items-center gap-2 rounded-xl border border-slate-800 bg-slate-900/90 px-3 py-1.5 text-xs md:order-2 md:w-auto">
            <span
              className={`rounded-md border px-1.5 py-0.5 text-[10px] font-bold tracking-wide ${
                DIET_STYLES[user.diet] || DIET_STYLES.veg
              }`}
            >
              {DIET_LABELS[user.diet] || user.diet.toUpperCase()}
            </span>
            <span className="inline-flex items-center gap-1 text-slate-200 font-medium">
              <MapPin className="h-3 w-3 text-twiggy-400" />
              {user.city}
            </span>
            {user.allergens.length > 0 && (
              <span className="inline-flex items-center gap-1 rounded-md bg-rose-500/15 border border-rose-500/30 px-1.5 py-0.5 text-[11px] text-rose-200">
                <ShieldAlert className="h-3 w-3" />
                No {user.allergens.join(", ")}
              </span>
            )}
            {user.budget !== null && (
              <span className="inline-flex items-center gap-1 text-amber-300 font-medium">
                <Wallet className="h-3 w-3" />
                ₹{user.budget}
              </span>
            )}
            {user.is_eval && (
              <span className="rounded-md bg-indigo-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-indigo-300 border border-indigo-400/30">
                DEMO
              </span>
            )}
          </div>
        )}

        {/* Actions */}
        <div className="order-2 flex items-center gap-2 md:order-3">
          <button
            type="button"
            onClick={onQuickDemo}
            disabled={demoLoading}
            className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-twiggy-500 to-amber-500 px-3 py-2 text-xs font-bold text-white shadow-md shadow-twiggy-600/25 hover:from-twiggy-600 hover:to-amber-600 disabled:opacity-60 transition-all"
          >
            <Zap className="h-3.5 w-3.5" />
            {demoLoading ? "Creating..." : "Quick Demo Profile"}
          </button>

          <button
            type="button"
            onClick={onOpenAuth}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-900 px-3 py-2 text-xs font-semibold text-slate-200 hover:bg-slate-800 hover:text-white transition-colors"
          >
            <UserCircle2 className="h-3.5 w-3.5 text-slate-400" />
            {user ? "Account" : "Login / Sign Up"}
          </button>

          {user && (
            <button
              type="button"
              onClick={onLogout}
              title="Sign out"
              className="inline-flex items-center justify-center rounded-xl border border-slate-700 bg-slate-900 p-2 text-slate-400 hover:border-rose-500/50 hover:bg-rose-500/10 hover:text-rose-300 transition-colors"
            >
              <LogOut className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </div>
    </header>
  );
}
