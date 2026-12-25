import type {
  AuthResponse,
  CartView,
  ChatMeta,
  EvalTokenPayload,
  Order,
  OrderPreview,
  SignupPayload,
  SuggestedDish,
  UserProfile,
} from "./types";

export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000"
).replace(/\/+$/, "");

async function requestJson<T>(
  path: string,
  options: RequestInit = {},
  token?: string | null
): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...((options.headers as Record<string, string>) || {}),
  };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }
  const resp = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
  });
  const text = await resp.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = { message: text };
    }
  }
  if (!resp.ok) {
    const errObj = (data as { detail?: string; message?: string; code?: string }) || {};
    throw new Error(
      errObj.message || errObj.detail || `Request failed (${resp.status})`
    );
  }
  return data as T;
}

export async function checkHealth(): Promise<boolean> {
  try {
    const data = await requestJson<{ status: string }>("/health");
    return data.status === "ok";
  } catch {
    return false;
  }
}

export function signupUser(payload: SignupPayload): Promise<AuthResponse> {
  return requestJson<AuthResponse>("/api/auth/signup", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function loginUser(email: string, password: string): Promise<AuthResponse> {
  return requestJson<AuthResponse>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export function fetchMe(token: string): Promise<UserProfile> {
  return requestJson<UserProfile>("/api/auth/me", { method: "GET" }, token);
}

export function createEvalToken(
  payload: EvalTokenPayload
): Promise<{ token: string }> {
  return requestJson<{ token: string }>("/api/eval/token", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchCart(token: string): Promise<CartView> {
  return requestJson<CartView>("/api/cart", { method: "GET" }, token);
}

export function addCartItemApi(
  token: string,
  dishId: string,
  quantity = 1
): Promise<CartView> {
  return requestJson<CartView>(
    "/api/cart/items",
    {
      method: "POST",
      body: JSON.stringify({ dish_id: dishId, quantity }),
    },
    token
  );
}

export function updateCartItemQty(
  token: string,
  dishId: string,
  quantity: number
): Promise<CartView> {
  return requestJson<CartView>(
    `/api/cart/items/${encodeURIComponent(dishId)}`,
    {
      method: "PATCH",
      body: JSON.stringify({ quantity }),
    },
    token
  );
}

export function clearCartApi(token: string): Promise<CartView> {
  return requestJson<CartView>("/api/cart", { method: "DELETE" }, token);
}

export function previewOrderApi(token: string): Promise<OrderPreview> {
  return requestJson<OrderPreview>(
    "/api/orders/preview",
    { method: "POST" },
    token
  );
}

export function placeOrderApi(
  token: string,
  confirmationId: string,
  confirmedHighValue: boolean
): Promise<Order> {
  return requestJson<Order>(
    "/api/orders",
    {
      method: "POST",
      body: JSON.stringify({
        confirmation_id: confirmationId,
        confirmed_high_value: confirmedHighValue,
      }),
    },
    token
  );
}

export function fetchOrders(
  token: string
): Promise<{ orders: Order[]; count: number }> {
  return requestJson<{ orders: Order[]; count: number }>(
    "/api/orders",
    { method: "GET" },
    token
  );
}

export function trackOrderApi(token: string, orderId: string): Promise<Order> {
  return requestJson<Order>(
    `/api/orders/${encodeURIComponent(orderId)}`,
    { method: "GET" },
    token
  );
}

export function cancelOrderApi(token: string, orderId: string): Promise<Order> {
  return requestJson<Order>(
    `/api/orders/${encodeURIComponent(orderId)}/cancel`,
    { method: "POST" },
    token
  );
}

export interface ChatStreamHandlers {
  onToolCall: (data: { name: string; args: Record<string, unknown> }) => void;
  onToolResult: (data: { name: string; ok: boolean; summary: string }) => void;
  onMessage: (data: { content: string }, isChunk: boolean) => void;
  onCartUpdate: (cart: CartView) => void;
  onDishSuggestions: (dishes: SuggestedDish[]) => void;
  onDone: (meta: ChatMeta) => void;
}

export async function streamChatSSE(
  token: string,
  message: string,
  sessionId: string | null,
  handlers: ChatStreamHandlers,
  signal?: AbortSignal
): Promise<void> {
  const resp = await fetch(`${API_BASE_URL}/api/chat`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify({ message, session_id: sessionId }),
    signal,
  });

  if (!resp.ok) {
    const errText = await resp.text();
    let msg = `Chat request failed (${resp.status})`;
    try {
      const parsed = JSON.parse(errText);
      msg = parsed.detail || parsed.message || msg;
    } catch {
      if (errText) msg = errText;
    }
    throw new Error(msg);
  }

  if (!resp.body) {
    throw new Error("Streaming response body unavailable.");
  }

  const reader = resp.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  const processBlock = (block: string) => {
    const trimmed = block.trim();
    if (!trimmed) return;
    let eventName = "message";
    const dataLines: string[] = [];
    for (const line of trimmed.split(/\r?\n/)) {
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    }
    if (dataLines.length === 0) return;
    const raw = dataLines.join("\n");
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(raw) as Record<string, unknown>;
    } catch {
      return;
    }

    if (eventName === "tool_call") {
      handlers.onToolCall({
        name: String(parsed.name || ""),
        args: (parsed.args as Record<string, unknown>) || {},
      });
    } else if (eventName === "tool_result") {
      handlers.onToolResult({
        name: String(parsed.name || ""),
        ok: Boolean(parsed.ok),
        summary: String(parsed.summary || ""),
      });
    } else if (eventName === "token") {
      handlers.onMessage({ content: String(parsed.content || "") }, true);
    } else if (eventName === "message") {
      handlers.onMessage({ content: String(parsed.content || "") }, false);
    } else if (eventName === "cart_update") {
      handlers.onCartUpdate(parsed as unknown as CartView);
    } else if (eventName === "dish_suggestions") {
      handlers.onDishSuggestions(
        ((parsed.dishes as SuggestedDish[]) || [])
      );
    } else if (eventName === "done") {
      handlers.onDone(parsed as unknown as ChatMeta);
    }
  };

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split(/\r?\n\r?\n/);
    buffer = parts.pop() || "";
    for (const part of parts) {
      processBlock(part);
    }
  }
  if (buffer.trim()) {
    processBlock(buffer);
  }
}
