import { render, screen, waitFor, fireEvent, cleanup } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RecommendationRail } from "../components/RecommendationRail";
import { CartProgress } from "../components/CartProgress";
import { api } from "../api";
import type { RecResponse, Session } from "../types";

const session: Session = {
  session_id: 1, user_id: 7, city: "Pune", store: "SwiftBasket Pune 01", serviceable: true,
  experiment_id: "smart_recs_v1", variant: "treatment", experience: "treatment", assignment_reason: "new_assignment",
};
const ok: RecResponse = {
  enabled: true, request_id: "req-1", placement: "home", status: "ok", title: "Picked for you",
  items: [{ product_id: 5, name: "Toned Milk 1 L", category: "Dairy and breakfast", price: 56, rank: 1, reason: "Because you like Dairy and breakfast", score: 0.9 }],
};

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("RecommendationRail", () => {
  it("shows placeholders while loading, then items with reasons", async () => {
    vi.spyOn(api, "event").mockResolvedValue(undefined);
    let resolve!: (v: RecResponse) => void;
    const fetcher = vi.fn(() => new Promise<RecResponse>((r) => { resolve = r; }));
    render(<RecommendationRail session={session} placement="home" cart={{}} onOpen={vi.fn()} onAdd={vi.fn()} fetcher={fetcher} />);
    expect(screen.getAllByTestId("rec-skeleton").length).toBeGreaterThan(0);
    resolve(ok);
    expect(await screen.findByText("Toned Milk 1 L")).toBeTruthy();
    expect(screen.getByText("Because you like Dairy and breakfast")).toBeTruthy();
    await waitFor(() => expect(api.event).toHaveBeenCalledWith(session, "recommendation_module_viewed", expect.objectContaining({ request_id: "req-1" })));
  });

  it("renders nothing when empty or for control", async () => {
    const fetcher = vi.fn().mockResolvedValue({ enabled: false, placement: "home" });
    const { container } = render(<RecommendationRail session={session} placement="home" cart={{}} onOpen={vi.fn()} onAdd={vi.fn()} fetcher={fetcher} />);
    await waitFor(() => expect(container.innerHTML).toBe(""));
  });

  it("shows an error line with retry when the API fails", async () => {
    vi.spyOn(api, "event").mockResolvedValue(undefined);
    const fetcher = vi.fn().mockRejectedValueOnce(new Error("503")).mockResolvedValueOnce(ok);
    render(<RecommendationRail session={session} placement="home" cart={{}} onOpen={vi.fn()} onAdd={vi.fn()} fetcher={fetcher} />);
    expect(await screen.findByText(/Suggestions are unavailable right now/)).toBeTruthy();
    fireEvent.click(screen.getByText("Retry"));
    expect(await screen.findByText("Toned Milk 1 L")).toBeTruthy();
  });

  it("passes the request id on add", async () => {
    vi.spyOn(api, "event").mockResolvedValue(undefined);
    const onAdd = vi.fn();
    render(<RecommendationRail session={session} placement="home" cart={{}} onOpen={vi.fn()} onAdd={onAdd} fetcher={vi.fn().mockResolvedValue(ok)} />);
    fireEvent.click(await screen.findByText("Add"));
    expect(onAdd).toHaveBeenCalledWith(ok.items![0], "req-1");
  });
});

describe("CartProgress", () => {
  it("shows the gap to the minimum order", () => {
    render(<CartProgress subtotal={52} />);
    expect(screen.getByText("Add ₹47 more to place your order")).toBeTruthy();
  });
  it("shows the gap to free handling", () => {
    render(<CartProgress subtotal={250} />);
    expect(screen.getByText("Add ₹149 more to remove the handling fee")).toBeTruthy();
  });
  it("confirms no handling fee above the threshold", () => {
    render(<CartProgress subtotal={420} />);
    expect(screen.getByText("No handling fee on this order")).toBeTruthy();
  });
});
