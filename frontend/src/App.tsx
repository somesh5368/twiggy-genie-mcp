import { useCallback, useEffect, useState } from "react";
import {
  cancelOrderApi,
  checkHealth,
  clearCartApi,
  createEvalToken,
  fetchCart,
  fetchMe,
  fetchOrders,
  loginUser,
  signupUser,
  streamChatSSE,
  trackOrderApi,
  updateCartItemQty,
} from "./api";
import { AuthModal } from "./components/AuthModal";
import { CartOrderPanel } from "./components/CartOrderPanel";
import { ChatPanel } from "./components/ChatPanel";
import { Header } from "./components/Header";
import type {
  CartView,
  ChatMessage,
  EvalTokenPayload,
  Order,
  SignupPayload,
  ToolTrace,
  UserProfile,
} from "./types";

const TOKEN_STORAGE_KEY = "twiggy_genie_token";

function makeId(prefix: string): string {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

const DEFAULT_DEMO_PRESET: EvalTokenPayload = {
  diet: "veg",
  allergens: ["peanut"],
  city: "Bengaluru",
  budget: 500,
};

export default function App() {
  const [token, setToken] = useState<string | null>(() =>
    localStorage.getItem(TOKEN_STORAGE_KEY)
  );
  const [user, setUser] = useState<UserProfile | null>(null);
  const [connected, setConnected] = useState<boolean | null>(null);
  const [authModalOpen, setAuthModalOpen] = useState(false);
  const [demoLoading, setDemoLoading] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [sending, setSending] = useState(false);
  const [awaitingConfirm, setAwaitingConfirm] = useState(false);
  const [highValueWarning, setHighValueWarning] = useState(false);

  const [cart, setCart] = useState<CartView | null>(null);
  const [orders, setOrders] = useState<Order[]>([]);
  const [activeOrder, setActiveOrder] = useState<Order | null>(null);
  const [panelBusy, setPanelBusy] = useState(false);

  const showError = useCallback((msg: string) => {
    setToast(msg);
    setTimeout(() => {
      setToast((curr) => (curr === msg ? null : curr));
    }, 4500);
  }, []);

  // Poll backend /health
  useEffect(() => {
    let active = true;
    const probe = async () => {
      const ok = await checkHealth();
      if (active) setConnected(ok);
    };
    probe();
    const timer = window.setInterval(probe, 20000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);

  const syncCartAndOrders = useCallback(async (activeToken: string) => {
    const [cartRes, ordersRes] = await Promise.all([
      fetchCart(activeToken),
      fetchOrders(activeToken),
    ]);
    setCart(cartRes);
    setOrders(ordersRes.orders);
    setActiveOrder((prev) => {
      if (ordersRes.orders.length === 0) return null;
      if (!prev) return ordersRes.orders[0];
      return (
        ordersRes.orders.find((o) => o.id === prev.id) || ordersRes.orders[0]
      );
    });
  }, []);

  // Restore session from localStorage token
  useEffect(() => {
    if (!token) {
      setUser(null);
      setCart(null);
      setOrders([]);
      setActiveOrder(null);
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        const profile = await fetchMe(token);
        if (cancelled) return;
        setUser(profile);
        await syncCartAndOrders(token);
      } catch {
        if (!cancelled) {
          localStorage.removeItem(TOKEN_STORAGE_KEY);
          setToken(null);
          setUser(null);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [token, syncCartAndOrders]);

  const applyAuth = useCallback((newToken: string, profile: UserProfile) => {
    localStorage.setItem(TOKEN_STORAGE_KEY, newToken);
    setToken(newToken);
    setUser(profile);
    setMessages([]);
    setSessionId(null);
    setAwaitingConfirm(false);
    setHighValueWarning(false);
  }, []);

  const handleLogin = async (email: string, password: string) => {
    const res = await loginUser(email, password);
    applyAuth(res.token, res.user);
  };

  const handleSignup = async (payload: SignupPayload) => {
    const res = await signupUser(payload);
    applyAuth(res.token, res.user);
  };

  const handleQuickDemo = async (preset: EvalTokenPayload = DEFAULT_DEMO_PRESET) => {
    setDemoLoading(true);
    try {
      const { token: evalTok } = await createEvalToken(preset);
      const profile = await fetchMe(evalTok);
      applyAuth(evalTok, profile);
    } catch (err) {
      showError(err instanceof Error ? err.message : "Could not create demo profile.");
    } finally {
      setDemoLoading(false);
    }
  };

  const handleLogout = () => {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    setToken(null);
    setUser(null);
    setCart(null);
    setOrders([]);
    setActiveOrder(null);
    setMessages([]);
    setSessionId(null);
    setAwaitingConfirm(false);
    setHighValueWarning(false);
  };

  const handleSend = async (text: string) => {
    if (!token || !user || sending) return;

    const userMsg: ChatMessage = {
      id: makeId("u"),
      role: "user",
      content: text,
      timestamp: new Date().toISOString(),
    };
    const assistantId = makeId("a");
    const placeholder: ChatMessage = {
      id: assistantId,
      role: "assistant",
      content: "",
      toolTraces: [],
      isStreaming: true,
      timestamp: new Date().toISOString(),
    };

    setMessages((prev) => [...prev, userMsg, placeholder]);
    setSending(true);

    let sawPreviewThisTurn = false;
    let sawHighValueThisTurn = false;
    let sawPlaceSuccess = false;
    let sawOrderTool = false;

    const patchAssistant = (updater: (m: ChatMessage) => ChatMessage) => {
      setMessages((prev) =>
        prev.map((m) => (m.id === assistantId ? updater(m) : m))
      );
    };

    try {
      await streamChatSSE(token, text, sessionId, {
        onToolCall: ({ name, args }) => {
          const trace: ToolTrace = { id: makeId("tc"), name, args };
          patchAssistant((m) => ({
            ...m,
            toolTraces: [...(m.toolTraces || []), trace],
          }));
        },
        onToolResult: ({ name, ok, summary }) => {
          if (name === "preview_order" && ok) {
            sawPreviewThisTurn = true;
            if (summary.includes("HIGH-VALUE")) {
              sawHighValueThisTurn = true;
            }
          }
          if (name === "place_order" && ok) {
            sawPlaceSuccess = true;
            sawOrderTool = true;
          }
          if (name === "place_order" && !ok && summary.includes("HIGH_VALUE")) {
            sawHighValueThisTurn = true;
            sawPreviewThisTurn = true;
          }
          if ((name === "track_order" || name === "cancel_order") && ok) {
            sawOrderTool = true;
          }

          patchAssistant((m) => {
            const traces = [...(m.toolTraces || [])];
            const idx = traces.findIndex(
              (t) => t.name === name && t.ok === undefined
            );
            if (idx >= 0) {
              traces[idx] = { ...traces[idx], ok, summary };
            } else {
              traces.push({ id: makeId("tr"), name, args: {}, ok, summary });
            }
            return { ...m, toolTraces: traces };
          });
        },
        onMessage: ({ content }, isChunk) => {
          patchAssistant((m) => ({
            ...m,
            content: isChunk ? m.content + content : content,
          }));
        },
        onCartUpdate: (updatedCart) => {
          setCart(updatedCart);
        },
        onDone: (meta) => {
          setSessionId(meta.session_id);
          patchAssistant((m) => ({
            ...m,
            isStreaming: false,
            meta,
          }));
        },
      });

      if (sawPlaceSuccess) {
        setAwaitingConfirm(false);
        setHighValueWarning(false);
      } else if (sawPreviewThisTurn) {
        setAwaitingConfirm(true);
        setHighValueWarning(sawHighValueThisTurn);
      } else if (/cancel|do not place/i.test(text)) {
        setAwaitingConfirm(false);
        setHighValueWarning(false);
      }

      if (sawOrderTool) {
        await syncCartAndOrders(token);
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Streaming chat error.";
      patchAssistant((m) => ({
        ...m,
        isStreaming: false,
        content: m.content || `Sorry, I couldn't complete that request: ${msg}`,
      }));
      showError(msg);
    } finally {
      setSending(false);
    }
  };

  const handleUpdateQty = async (dishId: string, quantity: number) => {
    if (!token) return;
    setPanelBusy(true);
    try {
      const updated = await updateCartItemQty(token, dishId, quantity);
      setCart(updated);
      setAwaitingConfirm(false);
      setHighValueWarning(false);
    } catch (err) {
      showError(err instanceof Error ? err.message : "Failed to update cart.");
    } finally {
      setPanelBusy(false);
    }
  };

  const handleClearCart = async () => {
    if (!token) return;
    setPanelBusy(true);
    try {
      const updated = await clearCartApi(token);
      setCart(updated);
      setAwaitingConfirm(false);
      setHighValueWarning(false);
    } catch (err) {
      showError(err instanceof Error ? err.message : "Failed to clear cart.");
    } finally {
      setPanelBusy(false);
    }
  };

  const handleRefreshOrder = async (orderId: string) => {
    if (!token) return;
    setPanelBusy(true);
    try {
      const ord = await trackOrderApi(token, orderId);
      setActiveOrder(ord);
      setOrders((prev) => prev.map((o) => (o.id === ord.id ? ord : o)));
    } catch (err) {
      showError(err instanceof Error ? err.message : "Failed to refresh order.");
    } finally {
      setPanelBusy(false);
    }
  };

  const handleCancelOrder = async (orderId: string) => {
    if (!token) return;
    setPanelBusy(true);
    try {
      const ord = await cancelOrderApi(token, orderId);
      setActiveOrder(ord);
      setOrders((prev) => prev.map((o) => (o.id === ord.id ? ord : o)));
    } catch (err) {
      showError(err instanceof Error ? err.message : "Could not cancel order.");
    } finally {
      setPanelBusy(false);
    }
  };

  const cartTotal = cart?.total_amount || 0;
  const showConfirmBanner =
    awaitingConfirm && (cart?.items.length || 0) > 0;
  const isHighValueConfirm = highValueWarning || cartTotal > 2000;

  return (
    <div className="min-h-screen flex flex-col bg-[#f6f5f2]">
      <Header
        user={user}
        connected={connected}
        demoLoading={demoLoading}
        onQuickDemo={() => handleQuickDemo()}
        onOpenAuth={() => setAuthModalOpen(true)}
        onLogout={handleLogout}
      />

      {toast && (
        <div className="fixed bottom-4 right-4 z-50 max-w-sm rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs font-semibold text-rose-800 shadow-lg">
          {toast}
        </div>
      )}

      <main className="mx-auto w-full max-w-[1440px] flex-1 p-4 sm:p-5">
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_390px]">
          <ChatPanel
            user={user}
            messages={messages}
            sending={sending}
            showConfirmBanner={showConfirmBanner}
            isHighValueConfirm={isHighValueConfirm}
            cartTotal={cartTotal}
            onSend={handleSend}
            onClearChat={() => {
              setMessages([]);
              setSessionId(null);
              setAwaitingConfirm(false);
              setHighValueWarning(false);
            }}
            onQuickDemo={() => handleQuickDemo()}
            onOpenAuth={() => setAuthModalOpen(true)}
          />

          <CartOrderPanel
            user={user}
            cart={cart}
            activeOrder={activeOrder}
            orders={orders}
            busy={panelBusy || sending}
            onUpdateQty={handleUpdateQty}
            onClearCart={handleClearCart}
            onConfirmFromCart={() =>
              handleSend("Please preview my order and show the summary before placing it.")
            }
            onRefreshOrder={handleRefreshOrder}
            onCancelOrder={handleCancelOrder}
            onSelectOrder={setActiveOrder}
          />
        </div>
      </main>

      <AuthModal
        open={authModalOpen}
        onClose={() => setAuthModalOpen(false)}
        onLogin={handleLogin}
        onSignup={handleSignup}
        onQuickDemo={handleQuickDemo}
      />
    </div>
  );
}
