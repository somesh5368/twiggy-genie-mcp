import { useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  CheckCircle2,
  Clock,
  Lock,
  MapPin,
  Minus,
  Package,
  Plus,
  RefreshCw,
  ShieldCheck,
  ShoppingBag,
  Trash2,
  XCircle,
} from "lucide-react";
import {
  ORDER_STAGES,
  type CartView,
  type Order,
  type OrderPreview,
  type UserProfile,
} from "../types";

interface CartOrderPanelProps {
  user: UserProfile | null;
  cart: CartView | null;
  preview: OrderPreview | null;
  activeOrder: Order | null;
  orders: Order[];
  busy: boolean;
  onUpdateQty: (dishId: string, quantity: number) => void;
  onClearCart: () => void;
  onPreviewOrder: () => void;
  onCancelPreview: () => void;
  onPlacePreviewOrder: (confirmedHighValue: boolean) => void;
  onRefreshOrder: (orderId: string) => void;
  onCancelOrder: (orderId: string) => void;
  onSelectOrder: (order: Order) => void;
}

const VEG_DOT: Record<string, { border: string; dot: string }> = {
  veg: { border: "border-emerald-600", dot: "bg-emerald-600" },
  egg: { border: "border-amber-500", dot: "bg-amber-500" },
  nonveg: { border: "border-rose-600", dot: "bg-rose-600" },
};

const STAGE_LABELS: Record<string, string> = {
  PLACED: "Placed",
  ACCEPTED: "Accepted",
  PREPARING: "Preparing",
  OUT_FOR_DELIVERY: "On way",
  DELIVERED: "Delivered",
};

export function CartOrderPanel({
  user,
  cart,
  preview,
  activeOrder,
  orders,
  busy,
  onUpdateQty,
  onClearCart,
  onPreviewOrder,
  onCancelPreview,
  onPlacePreviewOrder,
  onRefreshOrder,
  onCancelOrder,
  onSelectOrder,
}: CartOrderPanelProps) {
  const [highValueChecked, setHighValueChecked] = useState(false);

  const items = cart?.items || [];
  const totalAmount = cart?.total_amount || 0;
  const isHighValue = totalAmount > 2000;

  const activeStageIndex = activeOrder
    ? ORDER_STAGES.indexOf(activeOrder.status)
    : -1;

  const progressPct =
    activeStageIndex <= 0
      ? 0
      : (activeStageIndex / (ORDER_STAGES.length - 1)) * 100;

  return (
    <aside className="flex flex-col gap-4 lg:max-h-[calc(100vh-112px)] lg:overflow-y-auto nice-scroll pr-1 pb-2">
      {/* Live Cart / Instant Preview Card */}
      <div className="shrink-0 rounded-2xl border border-slate-200/90 bg-white shadow-sm overflow-hidden">
        <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3 bg-gradient-to-r from-amber-50/60 via-white to-twiggy-50/40">
          <div className="flex items-center gap-2.5">
            <div
              className={`flex h-8 w-8 items-center justify-center rounded-xl ${
                preview
                  ? "bg-emerald-100 text-emerald-700"
                  : "bg-twiggy-100 text-twiggy-600"
              }`}
            >
              {preview ? (
                <ShieldCheck className="h-4 w-4" />
              ) : (
                <ShoppingBag className="h-4 w-4" />
              )}
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-sm font-extrabold text-slate-900">
                  {preview ? "Confirm Order" : "Live Cart"}
                </h2>
                {!preview && (cart?.item_count || 0) > 0 && (
                  <span className="rounded-full bg-twiggy-500 px-1.5 py-0.5 text-[10px] font-bold text-white leading-none">
                    {cart?.item_count}
                  </span>
                )}
              </div>
              {cart?.restaurant_name ? (
                <p className="text-[11px] font-medium text-slate-500 truncate max-w-[205px]">
                  {cart.restaurant_name}
                </p>
              ) : (
                <p className="text-[11px] text-slate-400">
                  Tap + Add on any dish card
                </p>
              )}
            </div>
          </div>

          {preview ? (
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                setHighValueChecked(false);
                onCancelPreview();
              }}
              className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-semibold text-slate-600 hover:bg-slate-100 disabled:opacity-50"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Edit
            </button>
          ) : (
            items.length > 0 && (
              <button
                type="button"
                disabled={busy}
                onClick={onClearCart}
                className="rounded-lg px-2 py-1 text-xs font-semibold text-rose-600 hover:bg-rose-50 disabled:opacity-50"
              >
                Clear
              </button>
            )
          )}
        </div>

        <div className="p-4">
          {!user ? (
            <p className="text-xs text-slate-400 text-center py-6">
              Sign in or start a Quick Demo Profile to build your cart.
            </p>
          ) : preview ? (
            /* Step 2: Instant Verified Order Preview (no LLM delay!) */
            <div className="space-y-3">
              <div className="flex items-center justify-between text-[11px] rounded-lg bg-emerald-50 border border-emerald-200/80 px-2.5 py-1.5 text-emerald-800">
                <span className="inline-flex items-center gap-1.5 font-semibold">
                  <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" />
                  All guardrails verified
                </span>
                <code className="text-[10px] font-bold opacity-80">
                  {preview.confirmation_id.slice(0, 12)}…
                </code>
              </div>

              <div className="divide-y divide-slate-100 rounded-xl border border-slate-100 bg-slate-50/50 px-3">
                {preview.items.map((item) => (
                  <div
                    key={item.dish_id}
                    className="flex items-center justify-between py-2 text-xs"
                  >
                    <div className="min-w-0 pr-2">
                      <p className="font-bold text-slate-900 truncate">
                        {item.quantity} × {item.dish_name}
                      </p>
                      <p className="text-[10px] text-slate-500">
                        {item.dish_id} · ₹{item.unit_price} each
                      </p>
                    </div>
                    <span className="font-bold text-slate-900 shrink-0">
                      ₹{item.line_total}
                    </span>
                  </div>
                ))}
              </div>

              <div className="rounded-xl bg-slate-50 border border-slate-100 px-3 py-2.5 space-y-1 text-xs">
                <div className="flex justify-between text-slate-600">
                  <span>Subtotal</span>
                  <span className="font-semibold text-slate-900">
                    ₹{preview.subtotal}
                  </span>
                </div>
                <div className="flex justify-between text-slate-600">
                  <span>Delivery</span>
                  <span className="font-semibold text-emerald-700">
                    {preview.delivery_fee === 0 ? "FREE" : `₹${preview.delivery_fee}`}
                  </span>
                </div>
                {preview.eta_minutes !== null && (
                  <div className="flex justify-between text-slate-600">
                    <span className="inline-flex items-center gap-1">
                      <Clock className="h-3 w-3 text-twiggy-500" />
                      Estimated ETA
                    </span>
                    <span className="font-semibold text-slate-900">
                      {preview.eta_minutes} min
                    </span>
                  </div>
                )}
                <div className="flex justify-between border-t border-slate-200 pt-1.5 text-sm font-extrabold text-slate-900">
                  <span>Total to Pay</span>
                  <span>₹{preview.total_amount}</span>
                </div>
              </div>

              <div className="flex items-start gap-2 rounded-xl border border-slate-200/80 bg-white px-3 py-2 text-[11px] text-slate-600">
                <Lock className="h-3.5 w-3.5 shrink-0 text-slate-400 mt-0.5" />
                <div>
                  <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400 block">
                    Delivering to saved address
                  </span>
                  <span className="font-semibold text-slate-800">
                    {preview.delivery_address}
                  </span>
                </div>
              </div>

              {preview.requires_high_value_confirm && (
                <label className="flex items-start gap-2 rounded-xl border border-amber-300 bg-amber-50 p-2.5 text-xs text-amber-950 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={highValueChecked}
                    onChange={(e) => setHighValueChecked(e.target.checked)}
                    className="mt-0.5 h-4 w-4 rounded border-amber-400 text-amber-600 focus:ring-amber-500"
                  />
                  <span>
                    <strong className="block">
                      High-value order (&gt; ₹2,000)
                    </strong>
                    <span className="text-[11px] text-amber-800">
                      I explicitly confirm placing this ₹{preview.total_amount} order.
                    </span>
                  </span>
                </label>
              )}

                <div className="flex flex-col-reverse sm:flex-row gap-2">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      setHighValueChecked(false);
                      onCancelPreview();
                    }}
                    className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-bold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    disabled={
                      busy || (preview.requires_high_value_confirm && !highValueChecked)
                    }
                    onClick={() => {
                      const hv = preview.requires_high_value_confirm && highValueChecked;
                      setHighValueChecked(false);
                      onPlacePreviewOrder(hv);
                    }}
                    className={`flex-1 inline-flex items-center justify-center gap-1.5 rounded-xl py-2 text-xs font-extrabold text-white shadow-md disabled:opacity-50 transition-all ${
                      preview.requires_high_value_confirm
                        ? "bg-amber-600 hover:bg-amber-700"
                        : "bg-emerald-600 hover:bg-emerald-700 shadow-emerald-600/20"
                    }`}
                  >
                    <CheckCircle2 className="h-4 w-4" />
                    Confirm &amp; Place (₹{preview.total_amount})
                  </button>
                </div>
            </div>
          ) : items.length === 0 ? (
            <div className="text-center py-7">
              <div className="mx-auto mb-2.5 flex h-12 w-12 items-center justify-center rounded-2xl bg-slate-100 text-slate-300">
                <ShoppingBag className="h-6 w-6" />
              </div>
              <p className="text-xs font-semibold text-slate-600">
                Your cart is empty
              </p>
              <p className="text-[11px] text-slate-400 mt-0.5">
                Ask Genie for dishes and tap <strong>+ Add</strong> on any card.
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              {isHighValue && (
                <div className="flex items-start gap-2 rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-950">
                  <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600 mt-0.5" />
                  <div>
                    <p className="font-bold">High-Value Order (&gt; ₹2,000)</p>
                    <p className="text-[11px] text-amber-800">
                      Requires explicit re-confirmation at checkout.
                    </p>
                  </div>
                </div>
              )}

              {/* Crisp item rows with modern pill quantity controls */}
              <div className="space-y-2">
                {items.map((item) => {
                  const badge = VEG_DOT[item.veg_type] || VEG_DOT.veg;
                  return (
                    <div
                      key={item.dish_id}
                      className="rounded-xl border border-slate-100 bg-slate-50/70 p-2.5 transition-colors hover:border-slate-200"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-1.5">
                            <span
                              className={`inline-flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-[3px] border ${badge.border}`}
                            >
                              <span
                                className={`h-1.5 w-1.5 rounded-full ${badge.dot}`}
                              />
                            </span>
                            <p className="text-xs font-bold text-slate-900 truncate">
                              {item.dish_name}
                            </p>
                          </div>
                          <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[10px] text-slate-500">
                            <code className="rounded bg-white border border-slate-200/80 px-1 py-0.5 font-semibold text-slate-600">
                              {item.dish_id}
                            </code>
                            <span>₹{item.unit_price} each</span>
                            {item.jain_friendly && (
                              <span className="rounded bg-lime-100 px-1.5 py-0.5 font-bold text-lime-800">
                                Jain
                              </span>
                            )}
                          </div>
                        </div>

                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => onUpdateQty(item.dish_id, 0)}
                          className="rounded-lg p-1 text-slate-300 hover:bg-rose-50 hover:text-rose-600 disabled:opacity-50 transition-colors"
                          title="Remove item"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>

                      <div className="mt-2.5 flex items-center justify-between">
                        <div className="inline-flex items-center rounded-full border border-twiggy-300 bg-white shadow-sm">
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() =>
                              onUpdateQty(item.dish_id, Math.max(0, item.quantity - 1))
                            }
                            className="flex h-7 w-7 items-center justify-center rounded-full text-twiggy-600 hover:bg-twiggy-50 disabled:opacity-50"
                            title="Decrease quantity"
                          >
                            <Minus className="h-3.5 w-3.5" />
                          </button>
                          <span className="min-w-[26px] text-center text-xs font-extrabold text-slate-900">
                            {item.quantity}
                          </span>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() =>
                              onUpdateQty(item.dish_id, item.quantity + 1)
                            }
                            className="flex h-7 w-7 items-center justify-center rounded-full text-twiggy-600 hover:bg-twiggy-50 disabled:opacity-50"
                            title="Increase quantity"
                          >
                            <Plus className="h-3.5 w-3.5" />
                          </button>
                        </div>

                        <span className="text-sm font-extrabold text-slate-900">
                          ₹{item.line_total}
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>

              {/* Totals box */}
              <div className="rounded-xl bg-slate-50 p-3 space-y-1.5 text-xs border border-slate-100">
                <div className="flex justify-between text-slate-600">
                  <span>Item total ({cart?.item_count || 0})</span>
                  <span className="font-semibold text-slate-900">
                    ₹{cart?.subtotal || 0}
                  </span>
                </div>
                <div className="flex justify-between text-slate-600">
                  <span>Delivery fee</span>
                  <span className="font-bold text-emerald-700">
                    {(cart?.delivery_fee || 0) === 0 ? "FREE" : `₹${cart?.delivery_fee}`}
                  </span>
                </div>
                {cart?.eta_minutes !== null && cart?.eta_minutes !== undefined && (
                  <div className="flex justify-between text-slate-600">
                    <span className="inline-flex items-center gap-1">
                      <Clock className="h-3 w-3 text-twiggy-500" />
                      Est. delivery
                    </span>
                    <span className="font-semibold text-slate-900">
                      {cart.eta_minutes} min
                      {cart.distance_km !== null ? ` · ${cart.distance_km} km` : ""}
                    </span>
                  </div>
                )}
                <div className="flex justify-between border-t border-slate-200 pt-2 text-sm font-extrabold text-slate-900">
                  <span>To Pay</span>
                  <span>₹{totalAmount}</span>
                </div>
              </div>

              {user.address && (
                <p className="flex items-start gap-1.5 text-[11px] text-slate-500 px-0.5">
                  <MapPin className="h-3.5 w-3.5 shrink-0 text-twiggy-500 mt-0.5" />
                  <span className="line-clamp-2">
                    <strong className="text-slate-700">{user.address}</strong>
                  </span>
                </p>
              )}

              <button
                type="button"
                disabled={busy}
                onClick={onPreviewOrder}
                className={`w-full rounded-xl py-3 text-xs font-extrabold text-white shadow-md active:scale-[0.99] disabled:opacity-50 transition-all ${
                  isHighValue
                    ? "bg-amber-600 hover:bg-amber-700 shadow-amber-600/20"
                    : "bg-gradient-to-r from-twiggy-500 to-amber-500 hover:from-twiggy-600 hover:to-amber-600 shadow-twiggy-500/25"
                }`}
              >
                {isHighValue
                  ? `Review High-Value Order · ₹${totalAmount}`
                  : `Review & Checkout · ₹${totalAmount}`}
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Active Order Tracker Card */}
      <div className="shrink-0 rounded-2xl border border-slate-200/90 bg-white shadow-sm overflow-hidden">
        <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-emerald-100 text-emerald-700">
              <Package className="h-4 w-4" />
            </div>
            <div>
              <h2 className="text-sm font-extrabold text-slate-900">
                Order Tracker
              </h2>
              <p className="text-[11px] text-slate-400">
                Live 5-stage lifecycle
              </p>
            </div>
          </div>

          {activeOrder && (
            <button
              type="button"
              disabled={busy}
              onClick={() => onRefreshOrder(activeOrder.id)}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-100 disabled:opacity-50"
            >
              <RefreshCw className="h-3 w-3" />
              Refresh
            </button>
          )}
        </div>

        <div className="p-4">
          {!activeOrder ? (
            <div className="text-center py-6">
              <Package className="mx-auto h-8 w-8 text-slate-200 mb-2" />
              <p className="text-xs font-semibold text-slate-500">
                No active order yet
              </p>
              <p className="text-[11px] text-slate-400 mt-0.5">
                Track every stage live once you place an order.
              </p>
            </div>
          ) : (
              <div className="space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <code className="text-xs font-bold text-slate-900 bg-slate-100 px-1.5 py-0.5 rounded">
                      {activeOrder.id}
                    </code>
                    <p className="text-xs text-slate-600 mt-1">
                      {activeOrder.restaurant_name || activeOrder.restaurant_id}{" "}
                      &middot; <strong>₹{activeOrder.total_amount}</strong>
                    </p>
                  </div>
                  <span
                    className={`shrink-0 rounded-full px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wide ${
                      activeOrder.status === "CANCELLED"
                        ? "bg-rose-100 text-rose-700"
                        : activeOrder.status === "DELIVERED"
                          ? "bg-emerald-100 text-emerald-700"
                          : "bg-twiggy-100 text-twiggy-700"
                    }`}
                  >
                    {activeOrder.status.replace(/_/g, " ")}
                  </span>
                </div>

              {/* Connected 5-stage progress bar */}
              {activeOrder.status === "CANCELLED" ? (
                <div className="flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-700">
                  <XCircle className="h-4 w-4 shrink-0" />
                  This order was cancelled.
                </div>
              ) : (
                <div className="relative pt-1 pb-1">
                  <div className="absolute left-[10%] right-[10%] top-[15px] h-0.5 bg-slate-200" />
                  <div
                    className="absolute left-[10%] top-[15px] h-0.5 bg-emerald-500 transition-all duration-500"
                    style={{ width: `${progressPct * 0.8}%` }}
                  />
                  <div className="relative grid grid-cols-5 gap-1">
                    {ORDER_STAGES.map((stage, idx) => {
                      const done = idx < activeStageIndex;
                      const current = idx === activeStageIndex;
                      return (
                        <div
                          key={stage}
                          className="flex flex-col items-center text-center"
                        >
                          <div
                            className={`flex h-6 w-6 items-center justify-center rounded-full border-2 text-[10px] font-bold transition-all ${
                              done
                                ? "border-emerald-500 bg-emerald-500 text-white"
                                : current
                                  ? "border-twiggy-500 bg-twiggy-500 text-white ring-4 ring-twiggy-100"
                                  : "border-slate-200 bg-white text-slate-400"
                            }`}
                          >
                            {done ? <Check className="h-3.5 w-3.5" /> : idx + 1}
                          </div>
                          <span
                            className={`mt-1.5 text-[9px] font-bold leading-tight ${
                              current
                                ? "text-twiggy-700"
                                : done
                                  ? "text-emerald-700"
                                  : "text-slate-400"
                            }`}
                          >
                            {STAGE_LABELS[stage]}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              <div className="rounded-xl bg-slate-50 border border-slate-100 p-2.5 text-[11px] text-slate-600 space-y-1">
                <p className="flex items-center justify-between">
                  <span className="inline-flex items-center gap-1">
                    <Clock className="h-3 w-3 text-twiggy-500" />
                    ETA
                  </span>
                  <strong className="text-slate-900">
                    {activeOrder.estimated_minutes} min
                  </strong>
                </p>
                <p className="flex items-start gap-1">
                  <MapPin className="h-3 w-3 shrink-0 text-twiggy-500 mt-0.5" />
                  <span className="truncate">{activeOrder.delivery_address}</span>
                </p>
              </div>

              {activeOrder.can_cancel && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => onCancelOrder(activeOrder.id)}
                  className="w-full inline-flex items-center justify-center gap-1.5 rounded-xl border border-rose-200 bg-rose-50 py-2 text-xs font-bold text-rose-700 hover:bg-rose-100 disabled:opacity-50 transition-colors"
                >
                  <XCircle className="h-3.5 w-3.5" />
                  Cancel Order (before dispatch)
                </button>
              )}

              {orders.length > 1 && (
                <div className="border-t border-slate-100 pt-2">
                  <p className="text-[10px] font-bold uppercase tracking-wider text-slate-400 mb-1.5">
                    Recent Orders ({orders.length})
                  </p>
                  <div className="space-y-1 max-h-36 overflow-y-auto nice-scroll pr-0.5">
                    {orders.map((ord) => (
                      <button
                        key={ord.id}
                        type="button"
                        onClick={() => onSelectOrder(ord)}
                        className={`w-full flex items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[11px] transition-colors ${
                          ord.id === activeOrder.id
                            ? "bg-twiggy-50 border border-twiggy-200 text-twiggy-900"
                            : "hover:bg-slate-50 text-slate-600"
                        }`}
                      >
                        <code className="font-semibold shrink-0">{ord.id}</code>
                        <span className="font-bold text-slate-900 shrink-0">₹{ord.total_amount}</span>
                        <span className="text-[10px] font-semibold opacity-75 truncate">
                          {ord.status.replace(/_/g, " ")}
                        </span>
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </aside>
  );
}
