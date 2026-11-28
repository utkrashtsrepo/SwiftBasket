import { FREE_HANDLING, progress } from "../api";

/** Cart progress bar, shown to ALL users in both experiment groups (PRD FR-12). */
export function CartProgress({ subtotal }: { subtotal: number }) {
  const p = progress(subtotal);
  const pct = Math.min(100, (subtotal / (p.gap === 0 ? FREE_HANDLING : p.target)) * 100);
  return (
    <div className="progress" data-testid="cart-progress">
      <div className="bar" role="progressbar" aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100}>
        <span style={{ width: `${pct}%` }} />
      </div>
      <p>{p.text}</p>
    </div>
  );
}
