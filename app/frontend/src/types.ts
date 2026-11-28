export interface Product {
  product_id: number;
  name: string;
  category: string;
  price: number;
  mrp?: number;
  brand?: string;
  subcategory?: string;
}

export interface Session {
  session_id: number;
  user_id: number;
  city: string;
  store: string | null;
  serviceable: boolean;
  experiment_id: string;
  variant: "control" | "treatment" | null;
  experience: "control" | "treatment";
  assignment_reason: string;
}

export interface RecItem {
  product_id: number;
  name: string;
  category: string;
  price: number;
  rank: number;
  reason: string;
  score: number;
}

export interface RecResponse {
  enabled: boolean;
  request_id?: string;
  variant?: string | null;
  placement: "home" | "cart";
  status?: "ok" | "empty" | "error";
  title?: string;
  message?: string | null;
  items?: RecItem[];
  error?: string;
}

export interface CartLine {
  product: Product;
  quantity: number;
}

export type Source = "home_rec" | "cart_rec" | "search" | "category" | "product_page";
