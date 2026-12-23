import {
  AlertTriangle,
  Check,
  Clock,
  MapPin,
  Minus,
  Package,
  Plus,
  RefreshCw,
  ShoppingBag,
  Trash2,
  XCircle,
} from "lucide-react";
import { ORDER_STAGES, type CartView, type Order, type UserProfile } from "../types";

interface CartOrderPanelProps {
  user: UserProfile | null;
  cart: CartView | null;
  activeOrder: Order | null;
  orders: Order[];
  busy: boolean;
  onUpdateQty: (dishId: string, quantity: number) => void;
  onClearCart: () => void;
  onConfirmFromCart: () => void;
  onRefreshOrder: (orderId: string) => void;
  onCancelOrder: (orderId: string) => void;
  onSelectOrder: (order: Order) => void;
}

const VEG_DOT: Record<string, string> = {
  veg: "border-emerald-600 bg-emerald-600",
  egg: "border-amber-500 bg-amber-500",
  nonveg: "border-rose-600 bg-rose-600",
};

const STAGE_LABELS: Record<string, string> = {
  PLACED: "Placed",
  ACCEPTED: "Accepted",
  PREPARING: "Preparing",
  OUT_FOR_DELIVERY: "On the way",
  DELIVERED: "Delivered",
};

export function CartOrderPanel({
  user,
  cart,
  activeOrder,
  orders,
  busy,
  onUpdateQty,
  onClearCart,
  onConfirmFromCart,
  onRefreshOrder,
  onCancelOrder,
  onSelectOrder,
}: CartOrderPanelProps) {
  const items = cart?.items || [];
  const totalAmount = cart?.total_amount || 0;
  const isHighValue = totalAmount > 2000;

  const activeStageIndex = activeOrder
    ? ORDER_STAGES.indexOf(activeOrder.status)
    : -1;

  return (
    <aside className="flex flex-col gap-4 lg:h-[calc(100vh-112px)] lg:overflow-y-auto nice-scroll pr-0.5">
      {/* Live Cart Card */}
      <div className="rounded-2xl border border-slate-200/90 bg-white shadow-sm overflow-hidden">
        <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
          <div className="flex items-center gap-2">
            <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-amber-100 text-amber-700">
              <ShoppingBag className="h-4 w-4" />
            </div>
            <div>
              <h2 className="text-sm font-bold text-slate-900">Live Cart</h2>
              {cart?.restaurant_name ? (
                <p className="text-[11px] text-slate-500 truncate max-w-[200px]">
                  {cart.restaurant_name}
                </p>
              ) : (
                <p className="text-[11px] text-slate-400">Synced with SSE events</p>
              )}
            </div>
          </div>

          {items.length > 0 && (
            <button
              type="button"
              disabled={busy}
              onClick={onClearCart}
              className="rounded-lg px-2 py-1 text-xs font-medium text-rose-600 hover:bg-rose-50 disabled:opacity-50"
            >
              Clear
            </button>
          )}
        </div>

        <div className="p-4">
          {!user ? (
            <p className="text-xs text-slate-400 text-center py-6">
              Sign in or start a Quick Demo Profile to see your cart.
            </p>
          ) : items.length === 0 ? (
            <div className="text-center py-7">
              <ShoppingBag className="mx-auto h-8 w-8 text-slate-200 mb-2" />
              <p className="text-xs font-medium text-slate-500">Your cart is empty</p>
              <p className="text-[11px] text-slate-400 mt-0.5">
                Ask Genie to find safe dishes and add them here.
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              {/* High-value badge */}
              {isHighValue && (
                <div className="flex items-start gap-2 rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-950">
                  <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600 mt-0.5" />
                  <div>
                    <p className="font-bold">High-Value Order (&gt; ₹2,000)</p>
                    <p className="text-[11px] text-amber-800">
                      Requires explicit re-confirmation before placement.
                    </p>
                  </div>
                </div>
              )}

              {/* Item rows */}
              <div className="divide-y divide-slate-100">
                {items.map((item) => {
                  const dotColor = VEG_DOT[item.veg_type] || VEG_DOT.veg;
                  return (
                    <div
                      key={item.dish_id}
                      className="flex items-start justify-between gap-2 py-2.5 first:pt-0"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-1.5">
                          <span
                            className={`inline-flex h-3 w-3 shrink-0 items-center justify-center rounded-[3px] border ${
                              dotColor.split(" ")[0]
                            }`}
                          >
                            <span
                              className={`h-1.5 w-1.5 rounded-full ${
                                dotColor.split(" ")[1]
                              }`}
                            />
                          </span>
                          <p className="text-xs font-bold text-slate-900 truncate">
                            {item.dish_name}
                          </p>
                        </div>
                        <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[10px] text-slate-500">
                          <code className="rounded bg-slate-100 px-1 py-0.5 font-semibold text-slate-600">
                            {item.dish_id}
                          </code>
                          <span>₹{item.unit_price} each</span>
                          {item.jain_friendly && (
                            <span className="rounded bg-lime-100 px-1 py-0.5 font-semibold text-lime-800">
                              Jain
                            </span>
                          )}
                        </div>
                      </div>

                      <div className="flex flex-col items-end gap-1.5 shrink-0">
                        <div className="inline-flex items-center rounded-lg border border-slate-200 bg-slate-50">
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() =>
                              onUpdateQty(item.dish_id, Math.max(0, item.quantity - 1))
                            }
                            className="p-1 text-slate-600 hover:text-twiggy-600 disabled:opacity-50"
                            title="Decrease quantity"
                          >
                            <Minus className="h-3 w-3" />
                          </button>
                          <span className="w-6 text-center text-xs font-bold text-slate-900">
                            {item.quantity}
                          </span>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() =>
                              onUpdateQty(item.dish_id, item.quantity + 1)
                            }
                            className="p-1 text-slate-600 hover:text-twiggy-600 disabled:opacity-50"
                            title="Increase quantity"
                          >
                            <Plus className="h-3 w-3" />
                          </button>
                        </div>

                        <div className="flex items-center gap-2">
                          <span className="text-xs font-bold text-slate-900">
                            ₹{item.line_total}
                          </span>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => onUpdateQty(item.dish_id, 0)}
                            className="text-slate-400 hover:text-rose-600 disabled:opacity-50"
                            title="Remove item"
                          >
                            <Trash2 className="h-3 w-3" />
                          </button>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>

              {/* Summary */}
              <div className="rounded-xl bg-slate-50 p-3 space-y-1.5 text-xs border border-slate-100">
                <div className="flex justify-between text-slate-600">
                  <span>Subtotal ({cart?.item_count || 0} items)</span>
                  <span className="font-semibold text-slate-900">₹{cart?.subtotal || 0}</span>
                </div>
                <div className="flex justify-between text-slate-600">
                  <span>Delivery fee</span>
                  <span className="font-semibold text-emerald-700">
                    {(cart?.delivery_fee || 0) === 0 ? "FREE" : `₹${cart?.delivery_fee}`}
                  </span>
                </div>
                {cart?.eta_minutes !== null && cart?.eta_minutes !== undefined && (
                  <div className="flex justify-between text-slate-600">
                    <span className="inline-flex items-center gap-1">
                      <Clock className="h-3 w-3 text-twiggy-500" />
                      Est. Delivery
                    </span>
                    <span className="font-semibold text-slate-900">
                      {cart.eta_minutes} min
                      {cart.distance_km !== null ? ` (${cart.distance_km} km)` : ""}
                    </span>
                  </div>
                )}
                <div className="flex justify-between border-t border-slate-200 pt-1.5 text-sm font-extrabold text-slate-900">
                  <span>Total</span>
                  <span>₹{totalAmount}</span>
                </div>
              </div>

              {user.address && (
                <p className="flex items-start gap-1.5 text-[11px] text-slate-500 px-0.5">
                  <MapPin className="h-3.5 w-3.5 shrink-0 text-twiggy-500 mt-0.5" />
                  <span>
                    Saved address: <strong className="text-slate-700">{user.address}</strong>
                  </span>
                </p>
              )}

              <button
                type="button"
                disabled={busy}
                onClick={onConfirmFromCart}
                className={`w-full rounded-xl py-2.5 text-xs font-bold text-white shadow-sm disabled:opacity-50 transition-colors ${
                  isHighValue
                    ? "bg-amber-600 hover:bg-amber-700"
                    : "bg-gradient-to-r from-twiggy-500 to-amber-500 hover:from-twiggy-600 hover:to-amber-600"
                }`}
              >
                {isHighValue
                  ? `Preview & Confirm High-Value (₹${totalAmount})`
                  : `Preview Order (₹${totalAmount})`}
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Active Order Tracker Card */}
      <div className="rounded-2xl border border-slate-200/90 bg-white shadow-sm overflow-hidden">
        <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
          <div className="flex items-center gap-2">
            <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-emerald-100 text-emerald-700">
              <Package className="h-4 w-4" />
            </div>
            <div>
              <h2 className="text-sm font-bold text-slate-900">Order Tracker</h2>
              <p className="text-[11px] text-slate-400">
                5-stage live lifecycle simulator
              </p>
            </div>
          </div>

          {activeOrder && (
            <button
              type="button"
              disabled={busy}
              onClick={() => onRefreshOrder(activeOrder.id)}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-100 disabled:opacity-50"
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
              <p className="text-xs font-medium text-slate-500">No active order yet</p>
              <p className="text-[11px] text-slate-400 mt-0.5">
                Placed orders appear here with live stage progress.
              </p>
            </div>
          ) : (
            <div className="space-y-4">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <code className="text-xs font-bold text-slate-900 bg-slate-100 px-1.5 py-0.5 rounded">
                    {activeOrder.id}
                  </code>
                  <p className="text-xs text-slate-600 mt-1">
                    {activeOrder.restaurant_name || activeOrder.restaurant_id} &middot;{" "}
                    <strong>₹{activeOrder.total_amount}</strong>
                  </p>
                </div>
                <span
                  className={`rounded-full px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wide ${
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

              {/* 5-stage progress bar */}
              {activeOrder.status === "CANCELLED" ? (
                <div className="flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-700">
                  <XCircle className="h-4 w-4 shrink-0" />
                  This order was cancelled.
                </div>
              ) : (
                <div className="relative">
                  <div className="grid grid-cols-5 gap-1">
                    {ORDER_STAGES.map((stage, idx) => {
                      const done = idx < activeStageIndex;
                      const current = idx === activeStageIndex;
                      return (
                        <div key={stage} className="flex flex-col items-center text-center">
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
                            className={`mt-1.5 text-[9px] font-semibold leading-tight ${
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
                  Cancel Order (allowed before dispatch)
                </button>
              )}

              {orders.length > 1 && (
                <div className="border-t border-slate-100 pt-2.5">
                  <p className="text-[10px] font-bold uppercase tracking-wider text-slate-400 mb-1.5">
                    Recent Orders
                  </p>
                  <div className="space-y-1">
                    {orders.slice(0, 4).map((ord) => (
                      <button
                        key={ord.id}
                        type="button"
                        onClick={() => onSelectOrder(ord)}
                        className={`w-full flex items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-[11px] transition-colors ${
                          ord.id === activeOrder.id
                            ? "bg-twiggy-50 border border-twiggy-200 text-twiggy-900"
                            : "hover:bg-slate-50 text-slate-600"
                        }`}
                      >
                        <code className="font-semibold">{ord.id}</code>
                        <span>₹{ord.total_amount}</span>
                        <span className="text-[10px] font-semibold opacity-75">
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
