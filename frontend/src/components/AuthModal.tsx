import { useState, type FormEvent } from "react";
import { Loader2, X, Zap } from "lucide-react";
import {
  DATASET_ALLERGENS,
  SUPPORTED_CITIES,
  type DietType,
  type EvalTokenPayload,
  type SignupPayload,
} from "../types";

interface AuthModalProps {
  open: boolean;
  onClose: () => void;
  onLogin: (email: string, password: string) => Promise<void>;
  onSignup: (payload: SignupPayload) => Promise<void>;
  onQuickDemo: (preset?: EvalTokenPayload) => Promise<void>;
}

const DEMO_PRESETS: Array<{ label: string; payload: EvalTokenPayload }> = [
  {
    label: "Veg · No Peanut · Bengaluru · ₹500",
    payload: { diet: "veg", allergens: ["peanut"], city: "Bengaluru", budget: 500 },
  },
  {
    label: "Jain · No Dairy · Mumbai · ₹400",
    payload: { diet: "jain", allergens: ["dairy"], city: "Mumbai", budget: 400 },
  },
  {
    label: "Non-Veg · No Shellfish · Chennai · ₹600",
    payload: { diet: "nonveg", allergens: ["shellfish"], city: "Chennai", budget: 600 },
  },
];

export function AuthModal({
  open,
  onClose,
  onLogin,
  onSignup,
  onQuickDemo,
}: AuthModalProps) {
  const [mode, setMode] = useState<"login" | "signup">("login");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [address, setAddress] = useState("");
  const [city, setCity] = useState<string>("Bengaluru");
  const [diet, setDiet] = useState<DietType>("veg");
  const [allergens, setAllergens] = useState<string[]>(["peanut"]);
  const [budget, setBudget] = useState<string>("500");

  if (!open) return null;

  const toggleAllergen = (item: string) => {
    setAllergens((prev) =>
      prev.includes(item) ? prev.filter((a) => a !== item) : [...prev, item]
    );
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      if (mode === "login") {
        await onLogin(email, password);
      } else {
        await onSignup({
          email,
          name: name.trim() || email.split("@")[0] || "Twiggy User",
          password,
          address: address.trim() || undefined,
          city,
          diet,
          allergens,
          budget: budget.trim() ? Number(budget) : null,
        });
      }
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setLoading(false);
    }
  };

  const handlePreset = async (preset: EvalTokenPayload) => {
    setError(null);
    setLoading(true);
    try {
      await onQuickDemo(preset);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create demo profile.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-sm">
      <div className="w-full max-w-lg rounded-2xl border border-slate-200 bg-white shadow-2xl overflow-hidden max-h-[92vh] flex flex-col">
        {/* Top bar */}
        <div className="flex items-center justify-between border-b border-slate-100 px-5 py-4">
          <div>
            <h2 className="text-base font-bold text-slate-900">
              {mode === "login" ? "Sign in to Twiggy Genie" : "Create your profile"}
            </h2>
            <p className="text-xs text-slate-500">
              Dietary rules &amp; allergens are enforced server-side on every request.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="overflow-y-auto nice-scroll px-5 py-4 space-y-4">
          {/* Quick Demo presets */}
          <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-3">
            <div className="flex items-center gap-1.5 text-xs font-bold text-amber-900 mb-2">
              <Zap className="h-3.5 w-3.5 text-twiggy-600" />
              One-click Eval / Demo Profiles
            </div>
            <div className="flex flex-col gap-1.5">
              {DEMO_PRESETS.map((p) => (
                <button
                  key={p.label}
                  type="button"
                  disabled={loading}
                  onClick={() => handlePreset(p.payload)}
                  className="w-full rounded-lg border border-amber-200 bg-white px-3 py-1.5 text-left text-xs font-semibold text-slate-800 hover:border-twiggy-400 hover:bg-twiggy-50 transition-colors disabled:opacity-50"
                >
                  {p.label}
                </button>
              ))}
            </div>
          </div>

          {/* Mode tabs */}
          <div className="grid grid-cols-2 rounded-xl bg-slate-100 p-1 text-xs font-semibold">
            <button
              type="button"
              onClick={() => {
                setMode("login");
                setError(null);
              }}
              className={`rounded-lg py-1.5 transition-all ${
                mode === "login"
                  ? "bg-white text-slate-900 shadow-sm"
                  : "text-slate-500 hover:text-slate-700"
              }`}
            >
              Login
            </button>
            <button
              type="button"
              onClick={() => {
                setMode("signup");
                setError(null);
              }}
              className={`rounded-lg py-1.5 transition-all ${
                mode === "signup"
                  ? "bg-white text-slate-900 shadow-sm"
                  : "text-slate-500 hover:text-slate-700"
              }`}
            >
              Sign Up
            </button>
          </div>

          <form onSubmit={handleSubmit} className="space-y-3">
            {mode === "signup" && (
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Full Name
                </label>
                <input
                  type="text"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Aarav Sharma"
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-twiggy-500 focus:outline-none focus:ring-2 focus:ring-twiggy-100"
                />
              </div>
            )}

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Email
                </label>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@example.com"
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-twiggy-500 focus:outline-none focus:ring-2 focus:ring-twiggy-100"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Password
                </label>
                <input
                  type="password"
                  required
                  minLength={mode === "signup" ? 8 : 1}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder={mode === "signup" ? "Min 8 chars" : "••••••••"}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-twiggy-500 focus:outline-none focus:ring-2 focus:ring-twiggy-100"
                />
              </div>
            </div>

            {mode === "signup" && (
              <>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      City
                    </label>
                    <select
                      value={city}
                      onChange={(e) => setCity(e.target.value)}
                      className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm focus:border-twiggy-500 focus:outline-none focus:ring-2 focus:ring-twiggy-100"
                    >
                      {SUPPORTED_CITIES.map((c) => (
                        <option key={c} value={c}>
                          {c}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Diet
                    </label>
                    <select
                      value={diet}
                      onChange={(e) => setDiet(e.target.value as DietType)}
                      className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm focus:border-twiggy-500 focus:outline-none focus:ring-2 focus:ring-twiggy-100"
                    >
                      <option value="veg">Veg</option>
                      <option value="jain">Jain</option>
                      <option value="eggetarian">Eggetarian</option>
                      <option value="nonveg">Non-Veg</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Budget (₹)
                    </label>
                    <input
                      type="number"
                      min={0}
                      value={budget}
                      onChange={(e) => setBudget(e.target.value)}
                      placeholder="500"
                      className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-twiggy-500 focus:outline-none focus:ring-2 focus:ring-twiggy-100"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Delivery Address (optional)
                  </label>
                  <input
                    type="text"
                    value={address}
                    onChange={(e) => setAddress(e.target.value)}
                    placeholder="Defaults to central city address if blank"
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-twiggy-500 focus:outline-none focus:ring-2 focus:ring-twiggy-100"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1.5">
                    Allergens to strictly block
                  </label>
                  <div className="flex flex-wrap gap-1.5">
                    {DATASET_ALLERGENS.map((a) => {
                      const active = allergens.includes(a);
                      return (
                        <button
                          key={a}
                          type="button"
                          onClick={() => toggleAllergen(a)}
                          className={`rounded-full px-2.5 py-1 text-xs font-semibold border transition-colors ${
                            active
                              ? "border-rose-500 bg-rose-50 text-rose-700"
                              : "border-slate-200 bg-slate-50 text-slate-600 hover:bg-slate-100"
                          }`}
                        >
                          {a.replace("_", " ")}
                        </button>
                      );
                    })}
                  </div>
                </div>
              </>
            )}

            {error && (
              <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-700">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={loading}
              className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-slate-900 px-4 py-2.5 text-sm font-bold text-white hover:bg-slate-800 disabled:opacity-60 transition-colors"
            >
              {loading && <Loader2 className="h-4 w-4 animate-spin" />}
              {mode === "login" ? "Login" : "Create Account"}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}
