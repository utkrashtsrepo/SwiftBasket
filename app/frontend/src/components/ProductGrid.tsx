import type { Product } from "../types";

interface Props {
  products: Product[];
  onOpen: (p: Product) => void;
  onAdd: (p: Product) => void;
}

export function ProductGrid({ products, onOpen, onAdd }: Props) {
  if (!products.length) return <p className="muted">No products found.</p>;
  return (
    <div className="grid">
      {products.map((p) => (
        <article key={p.product_id} className="card">
          <button className="card-body" onClick={() => onOpen(p)}>
            <div className="thumb">{p.category.slice(0, 1)}</div>
            <div className="name">{p.name}</div>
            <div className="price">₹{p.price.toFixed(0)}</div>
          </button>
          <button className="add" onClick={() => onAdd(p)}>Add</button>
        </article>
      ))}
    </div>
  );
}
