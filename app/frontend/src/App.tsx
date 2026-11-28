import { useEffect, useMemo, useState } from "react";
import { api, bill, MINIMUM_ORDER } from "./api";
import { CartProgress } from "./components/CartProgress";
import { ProductGrid } from "./components/ProductGrid";
import { RecommendationRail } from "./components/RecommendationRail";
import type { CartLine, Product, RecItem, Session, Source } from "./types";

type Screen =
  | { name: "login" }
  | { name: "home" }
  | { name: "list"; title: string; products: Product[]; source: Source }
  | { name: "product"; product: Product; source: Source; requestId?: string }
  | { name: "cart" }
  | { name: "done"; orderId: number; total: number; eta: number }
  | { name: "admin" };

// Add ?fail=1 to the URL to see the recommendation error state (server must allow faults).
const FORCE_ERROR = new URLSearchParams(window.location.search).get("fail") === "1";

export default function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [screen, setScreen] = useState<Screen>(window.location.pathname === "/admin" ? { name: "admin" } : { name: "login" });
  const [cart, setCart] = useState<Record<number, CartLine>>({});
  const [toast, setToast] = useState<string | null>(null);

  const cartQty = useMemo(() => Object.fromEntries(Object.values(cart).map((l) => [l.product.product_id, l.quantity])), [cart]);
  const subtotal = Object.values(cart).reduce((s, l) => s + l.product.price * l.quantity, 0);
  const itemCount = Object.values(cart).reduce((s, l) => s + l.quantity, 0);

  const flash = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(null), 1800);
  };

  const add = (product: Product, source: Source, requestId?: string) => {
    if (!session) return;
    setCart((c) => ({ ...c, [product.product_id]: { product, quantity: (c[product.product_id]?.quantity ?? 0) + 1 } }));
    api.addToCart(session, product, source, requestId).catch(() => undefined);
    flash(`Added ${product.name}`);
  };

  const changeQty = (id: number, delta: number) =>
    setCart((c) => {
      const line = c[id];
      if (!line) return c;
      const quantity = line.quantity + delta;
      const next = { ...c };
      if (quantity <= 0) delete next[id];
      else next[id] = { ...line, quantity };
      return next;
    });

  const openProduct = async (id: number, source: Source, requestId?: string) => {
    if (!session) return;
    const product = await api.product(session, id, source, requestId);
    setScreen({ name: "product", product, source, requestId });
  };

  const openRec = (placement: "home" | "cart") => (productId: number, requestId: string) => {
    if (!session) return;
    api.event(session, "recommendation_clicked", { request_id: requestId, placement, product_id: productId }, productId);
    openProduct(productId, placement === "home" ? "home_rec" : "cart_rec", requestId);
  };

  const addRec = (placement: "home" | "cart") => (item: RecItem, requestId: string) =>
    add({ product_id: item.product_id, name: item.name, category: item.category, price: item.price },
      placement === "home" ? "home_rec" : "cart_rec", requestId);

  if (screen.name === "admin") return <Admin onBack={() => { window.history.pushState({}, "", "/"); setScreen({ name: "login" }); }} />;
  if (!session || screen.name === "login")
    return <Login onStart={async (uid) => { setCart({}); setSession(await api.startSession(uid)); setScreen({ name: "home" }); }} />;

  return (
    <div className="app">
      <header className="top">
        <button className="brand" onClick={() => setScreen({ name: "home" })}>SwiftBasket</button>
        <span className="muted small">{session.city}{session.store ? ` · ${session.store.replace("SwiftBasket ", "")}` : ""}</span>
        <button className="cart-btn" onClick={() => setScreen({ name: "cart" })} aria-label="Open cart">
          Cart{itemCount ? ` (${itemCount}) · ₹${subtotal.toFixed(0)}` : ""}
        </button>
      </header>
      <div className="debug small">
        User {session.user_id} · group: <b>{session.variant ?? "not in experiment"}</b> · seeing: <b>{session.experience}</b>
        {" · "}<button className="link" onClick={() => setScreen({ name: "login" })}>switch user</button>
      </div>

      <main>
        {screen.name === "home" && (
          <Home session={session} cartQty={cartQty} onRecOpen={openRec("home")} onRecAdd={addRec("home")}
            onList={(title, products, source) => setScreen({ name: "list", title, products, source })} />
        )}
        {screen.name === "list" && (
          <>
            <button className="link" onClick={() => setScreen({ name: "home" })}>← Back</button>
            <h1>{screen.title}</h1>
            <ProductGrid products={screen.products} onOpen={(p) => openProduct(p.product_id, screen.source)}
              onAdd={(p) => add(p, screen.source)} />
          </>
        )}
        {screen.name === "product" && (
          <section className="product">
            <button className="link" onClick={() => setScreen({ name: "home" })}>← Back</button>
            <div className="thumb big">{screen.product.category.slice(0, 1)}</div>
            <h1>{screen.product.name}</h1>
            <p className="muted">{screen.product.category} · {screen.product.brand}</p>
            <p className="price big">₹{screen.product.price.toFixed(0)}
              {screen.product.mrp && screen.product.mrp > screen.product.price ? <s className="muted"> ₹{screen.product.mrp.toFixed(0)}</s> : null}
            </p>
            <button className="primary" onClick={() => add(screen.product, screen.source, screen.requestId)}>Add to cart</button>
          </section>
        )}
        {screen.name === "cart" && (
          <Cart session={session} cart={cart} cartQty={cartQty} subtotal={subtotal} changeQty={changeQty}
            onRecOpen={openRec("cart")} onRecAdd={addRec("cart")}
            onPlaced={(orderId, total, eta) => { setCart({}); setScreen({ name: "done", orderId, total, eta }); }}
            onShop={() => setScreen({ name: "home" })} />
        )}
        {screen.name === "done" && (
          <section className="done">
            <h1>Order placed</h1>
            <p>Order #{screen.orderId} · ₹{screen.total.toFixed(2)}</p>
            <p className="muted">Arriving in about {screen.eta} minutes.</p>
            <button className="primary" onClick={() => setScreen({ name: "home" })}>Back to home</button>
          </section>
        )}
      </main>
      {toast && <div className="toast" role="status">{toast}</div>}
    </div>
  );
}

function Login({ onStart }: { onStart: (userId: number) => void }) {
  const [users, setUsers] = useState<Awaited<ReturnType<typeof api.demoUsers>>>([]);
  const [custom, setCustom] = useState("");
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api.demoUsers().then(setUsers).catch((e) => setError(e.message)); }, []);
  return (
    <div className="app login">
      <h1>SwiftBasket</h1>
      <p className="muted">Demo login. Pick a user. Each user is placed in the control or treatment group the first time they open the app.</p>
      {error && <p className="error">Could not reach the API: {error}</p>}
      <ul className="users">
        {users.map((u) => (
          <li key={u.user_id}>
            <button onClick={() => onStart(u.user_id)}>
              <b>User {u.user_id}</b> · {u.city} · {u.past_orders === 0 ? "new user" : `${u.past_orders} past orders`}
              {u.is_internal ? " · internal" : ""}
            </button>
          </li>
        ))}
      </ul>
      <form onSubmit={(e) => { e.preventDefault(); if (custom) onStart(Number(custom)); }}>
        <input value={custom} onChange={(e) => setCustom(e.target.value.replace(/\D/g, ""))} placeholder="Or enter any user ID" />
        <button className="primary" type="submit">Start</button>
      </form>
      <p className="small"><a href="/admin">Admin: feature flag</a></p>
    </div>
  );
}

function Home({ session, cartQty, onRecOpen, onRecAdd, onList }: {
  session: Session; cartQty: Record<number, number>;
  onRecOpen: (id: number, req: string) => void; onRecAdd: (i: RecItem, req: string) => void;
  onList: (title: string, products: Product[], source: Source) => void;
}) {
  const [cats, setCats] = useState<{ category: string; products: number }[]>([]);
  const [q, setQ] = useState("");
  useEffect(() => {
    api.categories(session.user_id).then(setCats);
    api.event(session, "home_view");
    // Control users: call the API anyway so the exposure event is logged for both groups.
    if (session.experience !== "treatment") api.recommendations(session, "home", {}).catch(() => undefined);
  }, [session]);
  return (
    <>
      <form className="search" onSubmit={async (e) => { e.preventDefault(); if (q.trim()) onList(`Results for “${q}”`, await api.products(session, { q }), "search"); }}>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search products" aria-label="Search products" />
      </form>
      {session.experience === "treatment" && (
        <RecommendationRail session={session} placement="home" cart={cartQty} onOpen={onRecOpen} onAdd={onRecAdd} forceError={FORCE_ERROR} />
      )}
      <h2>Shop by category</h2>
      <div className="cats">
        {cats.map((c) => (
          <button key={c.category} onClick={async () => onList(c.category, await api.products(session, { category: c.category }), "category")}>
            {c.category}
          </button>
        ))}
      </div>
    </>
  );
}

function Cart({ session, cart, cartQty, subtotal, changeQty, onRecOpen, onRecAdd, onPlaced, onShop }: {
  session: Session; cart: Record<number, CartLine>; cartQty: Record<number, number>; subtotal: number;
  changeQty: (id: number, d: number) => void; onRecOpen: (id: number, req: string) => void;
  onRecAdd: (i: RecItem, req: string) => void; onPlaced: (id: number, total: number, eta: number) => void; onShop: () => void;
}) {
  const [placing, setPlacing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const lines = Object.values(cart);
  const b = bill(subtotal);
  useEffect(() => {
    api.event(session, "cart_viewed", {
      subtotal: Math.round(subtotal * 100) / 100, item_count: lines.reduce((s, l) => s + l.quantity, 0),
      gap_to_minimum: Math.max(0, 99 - subtotal), gap_to_free_handling: Math.max(0, 399 - subtotal),
    });
    if (session.experience !== "treatment") api.recommendations(session, "cart", cartQty).catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const place = async () => {
    setPlacing(true); setError(null);
    try {
      const o = await api.checkout(session, lines.map((l) => ({ product_id: l.product.product_id, quantity: l.quantity })));
      onPlaced(o.order_id, o.total, o.eta_minutes);
    } catch (e) { setError((e as Error).message); } finally { setPlacing(false); }
  };
  return (
    <section className="cart">
      <h1>Your cart</h1>
      {!lines.length && <p className="muted">Your cart is empty. <button className="link" onClick={onShop}>Start shopping</button></p>}
      {lines.map((l) => (
        <div key={l.product.product_id} className="line">
          <span>{l.product.name}</span>
          <span className="qty">
            <button onClick={() => changeQty(l.product.product_id, -1)} aria-label="Remove one">−</button>
            {l.quantity}
            <button onClick={() => changeQty(l.product.product_id, 1)} aria-label="Add one">+</button>
          </span>
          <span>₹{(l.product.price * l.quantity).toFixed(0)}</span>
        </div>
      ))}
      <CartProgress subtotal={subtotal} />
      {session.experience === "treatment" && lines.length > 0 && (
        <RecommendationRail session={session} placement="cart" cart={cartQty} onOpen={onRecOpen} onAdd={onRecAdd} forceError={FORCE_ERROR} />
      )}
      <div className="bill">
        <div><span>Subtotal</span><span>₹{subtotal.toFixed(2)}</span></div>
        <div><span>Delivery fee</span><span>₹{b.delivery.toFixed(2)}</span></div>
        <div><span>Handling fee</span><span>₹{b.handling.toFixed(2)}</span></div>
        <div className="total"><span>Total</span><span>₹{b.total.toFixed(2)}</span></div>
      </div>
      {error && <p className="error">{error}</p>}
      <button className="primary wide" disabled={subtotal < MINIMUM_ORDER || placing} onClick={place}>
        {subtotal < MINIMUM_ORDER ? `Minimum order ₹${MINIMUM_ORDER}` : placing ? "Placing order…" : "Place order"}
      </button>
    </section>
  );
}

function Admin({ onBack }: { onBack: () => void }) {
  const [token, setToken] = useState("local-admin");
  const [flag, setFlag] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = () => api.readFlag(token).then(setFlag).catch((e) => setError(e.message));
  useEffect(() => { load(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, []);
  const save = (changes: Record<string, unknown>) =>
    api.writeFlag(token, { ...changes, updated_by: "admin-ui" }).then(setFlag).catch((e) => setError(e.message));
  return (
    <div className="app">
      <button className="link" onClick={onBack}>← Back</button>
      <h1>Feature flag: smart_recommendations</h1>
      <label>Admin token <input value={token} onChange={(e) => setToken(e.target.value)} /></label>
      <button onClick={load}>Load</button>
      {error && <p className="error">{error}</p>}
      {flag && (
        <div className="admin">
          <p>Status: <b>{flag.is_enabled ? "ON" : "OFF (kill switch active)"}</b></p>
          <button className="primary" onClick={() => save({ is_enabled: !flag.is_enabled })}>
            {flag.is_enabled ? "Turn off (roll back)" : "Turn on"}
          </button>
          <p>Audience:{" "}
            <select value={String(flag.audience)} onChange={(e) => save({ audience: e.target.value })}>
              <option value="internal">internal</option><option value="all">all</option>
            </select>
          </p>
          <p>Enrollment %:{" "}
            <select value={String(flag.enrollment_percent)} onChange={(e) => save({ enrollment_percent: Number(e.target.value) })}>
              {[0, 5, 25, 50, 100].map((v) => <option key={v} value={v}>{v}</option>)}
            </select>
          </p>
          <p>Treatment %:{" "}
            <select value={String(flag.treatment_percent)} onChange={(e) => save({ treatment_percent: Number(e.target.value) })}>
              {[0, 50, 75, 100].map((v) => <option key={v} value={v}>{v}</option>)}
            </select>
          </p>
          <p className="muted small">Last changed by {String(flag.updated_by)} at {String(flag.updated_at)}. Existing users keep their group when the split changes.</p>
        </div>
      )}
    </div>
  );
}
