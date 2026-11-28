import type { Product, RecResponse, Session, Source } from "./types";

const BASE = "/api";

async function request<T>(path: string, init: RequestInit = {}, userId?: number, timeoutMs = 8000): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    if (userId) headers["X-User-Id"] = String(userId);
    const res = await fetch(BASE + path, { ...init, headers: { ...headers, ...(init.headers || {}) }, signal: controller.signal });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
      const error = new Error(body?.detail || body?.error || `Request failed (${res.status})`) as Error & { body?: unknown };
      error.body = body;
      throw error;
    }
    return body as T;
  } finally {
    clearTimeout(timer);
  }
}

const qs = (params: Record<string, string | number | boolean | undefined | null>) =>
  new URLSearchParams(
    Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== "").map(([k, v]) => [k, String(v)]),
  ).toString();

export const api = {
  demoUsers: () =>
    request<{ user_id: number; city: string; acquisition_channel: string; past_orders: number; is_internal: boolean }[]>(
      "/users/demo",
    ),
  startSession: (userId: number) =>
    request<Session>("/sessions", { method: "POST", body: JSON.stringify({ user_id: userId }) }, userId),
  categories: (userId: number) => request<{ category: string; products: number }[]>("/categories", {}, userId),
  products: (s: Session, opts: { category?: string; q?: string }) =>
    request<Product[]>(`/products?${qs({ user_id: s.user_id, session_id: s.session_id, ...opts })}`, {}, s.user_id),
  product: (s: Session, id: number, source: Source, requestId?: string) =>
    request<Product>(
      `/products/${id}?${qs({ user_id: s.user_id, session_id: s.session_id, source, request_id: requestId })}`,
      {},
      s.user_id,
    ),
  addToCart: (s: Session, product: Product, source: Source, requestId?: string) =>
    request("/cart/add", {
      method: "POST",
      body: JSON.stringify({
        user_id: s.user_id, session_id: s.session_id, product_id: product.product_id,
        quantity: 1, source, request_id: requestId,
      }),
    }, s.user_id),
  event: (s: Session, eventName: string, properties: Record<string, unknown> = {}, productId?: number) =>
    request("/events", {
      method: "POST",
      body: JSON.stringify({ user_id: s.user_id, session_id: s.session_id, event_name: eventName, product_id: productId, properties }),
    }, s.user_id).catch(() => undefined), // tracking must never break the UI
  recommendations: (s: Session, placement: "home" | "cart", cart: Record<number, number>, fail = false) =>
    request<RecResponse>(
      `/recommendations?${qs({
        user_id: s.user_id, session_id: s.session_id, placement,
        cart: Object.entries(cart).map(([id, q]) => `${id}:${q}`).join(","),
        debug_fail: fail || undefined,
      })}`,
      {},
      s.user_id,
      1500, // PRD NFR-2: 1.5 s client timeout
    ),
  checkout: (s: Session, items: { product_id: number; quantity: number }[]) =>
    request<{ order_id: number; subtotal: number; delivery_fee: number; handling_fee: number; total: number; eta_minutes: number }>(
      "/checkout",
      { method: "POST", body: JSON.stringify({ user_id: s.user_id, session_id: s.session_id, items }) },
      s.user_id,
    ),
  readFlag: (token: string) => request<Record<string, unknown>>("/admin/flags/smart_recommendations", { headers: { "X-Admin-Token": token } }),
  writeFlag: (token: string, changes: Record<string, unknown>) =>
    request<Record<string, unknown>>("/admin/flags/smart_recommendations", {
      method: "PUT", headers: { "X-Admin-Token": token }, body: JSON.stringify(changes),
    }),
};

export const MINIMUM_ORDER = 99;
export const FREE_HANDLING = 399;

export function bill(subtotal: number) {
  const delivery = subtotal < 199 ? 25 : 0;
  const handling = subtotal < FREE_HANDLING ? 19 : 0;
  return { delivery, handling, total: subtotal + delivery + handling };
}

export function progress(subtotal: number) {
  if (subtotal < MINIMUM_ORDER)
    return { target: MINIMUM_ORDER, gap: MINIMUM_ORDER - subtotal, text: `Add ₹${Math.ceil(MINIMUM_ORDER - subtotal)} more to place your order` };
  if (subtotal < FREE_HANDLING)
    return { target: FREE_HANDLING, gap: FREE_HANDLING - subtotal, text: `Add ₹${Math.ceil(FREE_HANDLING - subtotal)} more to remove the handling fee` };
  return { target: FREE_HANDLING, gap: 0, text: "No handling fee on this order" };
}
