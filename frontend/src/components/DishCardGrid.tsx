import { Clock, Flame, Minus, Plus, Star } from "lucide-react";
import type { CartItem, SuggestedDish } from "../types";

interface DishCardGridProps {
  dishes: SuggestedDish[];
  cartItems: CartItem[];
  busy: boolean;
  onAddDish: (dish: SuggestedDish) => void;
  onUpdateQty: (dishId: string, quantity: number) => void;
}

const VEG_DOT: Record<string, { border: string; dot: string }> = {
  veg: { border: "border-emerald-600", dot: "bg-emerald-600" },
  egg: { border: "border-amber-500", dot: "bg-amber-500" },
  nonveg: { border: "border-rose-600", dot: "bg-rose-600" },
};

export function DishCardGrid({
  dishes,
  cartItems,
  busy,
  onAddDish,
  onUpdateQty,
}: DishCardGridProps) {
  if (!dishes || dishes.length === 0) return null;

  const qtyByDish = new Map(cartItems.map((i) => [i.dish_id, i.quantity]));

  return (
    <div className="mt-3 grid grid-cols-1 gap-2.5 sm:grid-cols-2">
      {dishes.map((dish) => {
        const qty = qtyByDish.get(dish.id) || 0;
        const badge = VEG_DOT[dish.veg_type] || VEG_DOT.veg;
        const flames = Math.max(0, Math.min(5, dish.spice_level));

        return (
          <div
            key={dish.id}
            className={`group flex flex-col justify-between rounded-xl border bg-white p-3 transition-all ${
              qty > 0
                ? "border-twiggy-400 ring-1 ring-twiggy-200 shadow-sm"
                : "border-slate-200/90 hover:border-twiggy-300 hover:shadow-md"
            }`}
          >
            <div>
              {/* Top row: Veg dot + Jain badge + Rating */}
              <div className="flex items-center justify-between gap-2 mb-1.5">
                <div className="flex items-center gap-1.5">
                  <span
                    className={`inline-flex h-3.5 w-3.5 items-center justify-center rounded-[3px] border ${badge.border}`}
                    title={dish.veg_type}
                  >
                    <span className={`h-1.5 w-1.5 rounded-full ${badge.dot}`} />
                  </span>
                  {dish.jain_friendly && (
                    <span className="rounded bg-lime-100 px-1.5 py-0.5 text-[10px] font-bold text-lime-800">
                      Jain
                    </span>
                  )}
                  <code className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold text-slate-500">
                    {dish.id}
                  </code>
                </div>
                <span className="inline-flex items-center gap-0.5 rounded-md bg-emerald-50 border border-emerald-200/70 px-1.5 py-0.5 text-[11px] font-bold text-emerald-700">
                  <Star className="h-3 w-3 fill-emerald-600 text-emerald-600" />
                  {dish.rating.toFixed(1)}
                </span>
              </div>

              {/* Dish name & restaurant */}
              <h4 className="text-[13px] font-bold text-slate-900 leading-snug line-clamp-1">
                {dish.name}
              </h4>
              <p className="mt-0.5 text-[11px] text-slate-500 truncate">
                {dish.restaurant_name} &middot; {dish.cuisine}
              </p>

              {/* Meta chips: spice + ETA */}
              <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-slate-600">
                <span
                  className="inline-flex items-center gap-0.5 font-semibold text-orange-700"
                  title={`Spice level ${flames} out of 5`}
                >
                  <Flame className="h-3 w-3 fill-orange-500 text-orange-500" />
                  {flames}/5
                </span>
                <span className="inline-flex items-center gap-1 text-slate-500">
                  <Clock className="h-3 w-3 text-slate-400" />
                  {dish.eta_minutes ? `${dish.eta_minutes} min` : `${dish.prep_minutes} min prep`}
                </span>
              </div>
            </div>

            {/* Bottom row: Price + One-click Add / Stepper */}
            <div className="mt-3 flex items-center justify-between border-t border-slate-100 pt-2.5">
              <span className="text-sm font-extrabold text-slate-900">
                ₹{dish.price}
              </span>

              {qty > 0 ? (
                <div className="inline-flex items-center rounded-lg border border-twiggy-400 bg-twiggy-50">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => onUpdateQty(dish.id, Math.max(0, qty - 1))}
                    className="px-2 py-1 text-twiggy-700 hover:bg-twiggy-100 rounded-l-lg disabled:opacity-50"
                    title="Decrease quantity"
                  >
                    <Minus className="h-3 w-3" />
                  </button>
                  <span className="min-w-[24px] text-center text-xs font-extrabold text-twiggy-800">
                    {qty}
                  </span>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => onUpdateQty(dish.id, qty + 1)}
                    className="px-2 py-1 text-twiggy-700 hover:bg-twiggy-100 rounded-r-lg disabled:opacity-50"
                    title="Increase quantity"
                  >
                    <Plus className="h-3 w-3" />
                  </button>
                </div>
              ) : (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => onAddDish(dish)}
                  className="inline-flex items-center gap-1 rounded-lg bg-gradient-to-r from-twiggy-500 to-amber-500 px-3 py-1.5 text-xs font-bold text-white shadow-sm hover:from-twiggy-600 hover:to-amber-600 active:scale-[0.98] disabled:opacity-50 transition-all"
                >
                  <Plus className="h-3.5 w-3.5" />
                  Add
                </button>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}
