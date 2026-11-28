import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { RecItem, RecResponse, Session } from "../types";

interface Props {
  session: Session;
  placement: "home" | "cart";
  cart: Record<number, number>;
  onOpen: (productId: number, requestId: string) => void;
  onAdd: (item: RecItem, requestId: string) => void;
  forceError?: boolean;
  fetcher?: typeof api.recommendations;
}

type State =
  | { kind: "loading" }
  | { kind: "hidden" }
  | { kind: "error" }
  | { kind: "ready"; data: RecResponse };

/**
 * Smart Recommendations list (PRD sections 9 and 12).
 * - loading: placeholder cards of the same size, so the page does not jump
 * - empty or control: the section is not rendered at all
 * - error / timeout: one line with a Retry link; the rest of the page keeps working
 */
export function RecommendationRail({ session, placement, cart, onOpen, onAdd, forceError = false, fetcher = api.recommendations }: Props) {
  const [state, setState] = useState<State>({ kind: "loading" });
  const logged = useRef<Set<string>>(new Set());
  const cartKey = Object.entries(cart).sort().map(([k, v]) => `${k}:${v}`).join(",");

  const load = useCallback(() => {
    setState({ kind: "loading" });
    fetcher(session, placement, cart, forceError)
      .then((data) => {
        if (!data.enabled || data.status === "empty" || !data.items?.length) setState({ kind: "hidden" });
        else setState({ kind: "ready", data });
      })
      .catch(() => setState({ kind: "error" }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session.session_id, placement, cartKey, forceError]);

  useEffect(load, [load]);

  useEffect(() => {
    if (state.kind === "ready" && state.data.request_id && !logged.current.has(state.data.request_id)) {
      logged.current.add(state.data.request_id);
      api.event(session, "recommendation_module_viewed", {
        request_id: state.data.request_id, placement,
        item_count: state.data.items?.length ?? 0,
        product_ids: state.data.items?.map((i) => i.product_id),
      });
    }
  }, [state, session, placement]);

  if (state.kind === "hidden") return null;

  const title = placement === "home" ? "Picked for you" : "Complete your basket";

  if (state.kind === "loading")
    return (
      <section className="rail" aria-busy="true" aria-label={title}>
        <h2>{title}</h2>
        <div className="rail-row">
          {Array.from({ length: placement === "home" ? 4 : 3 }).map((_, i) => (
            <div key={i} className="card skeleton" data-testid="rec-skeleton" />
          ))}
        </div>
      </section>
    );

  if (state.kind === "error")
    return (
      <section className="rail" aria-label={title}>
        <h2>{title}</h2>
        <p className="muted" role="status">
          Suggestions are unavailable right now.{" "}
          <button className="link" onClick={load}>Retry</button>
        </p>
      </section>
    );

  const { data } = state;
  return (
    <section className="rail" aria-label={title}>
      <h2>{data.title}</h2>
      <div className="rail-row">
        {data.items!.map((item) => (
          <article key={item.product_id} className="card rec-card" data-testid="rec-card">
            <button className="card-body" onClick={() => onOpen(item.product_id, data.request_id!)}>
              <div className="thumb">{item.category.slice(0, 1)}</div>
              <div className="name">{item.name}</div>
              <div className="price">₹{item.price.toFixed(0)}</div>
              <div className="reason">{item.reason}</div>
            </button>
            <button className="add" onClick={() => onAdd(item, data.request_id!)}>Add</button>
          </article>
        ))}
      </div>
    </section>
  );
}
