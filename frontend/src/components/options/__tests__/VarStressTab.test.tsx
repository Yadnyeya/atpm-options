import { render, screen, fireEvent, within } from "@testing-library/react";
import { vi } from "vitest";
import { metaFixture, varFixture } from "../../../test/fixtures";

const { state } = vi.hoisted(() => ({
  state: {
    warnings: [] as string[],
    loading: false,
    /** Set one shown row negative. */
    negVar: null as null | { method: string; book: "unhedged" | "hedged" },
    /** Extra rows of methods the app does not show. */
    extra: false,
    /** Leave one row out of the result. */
    dropRow: null as null | { method: string; level: number; book: "unhedged" | "hedged" },
    /** Replace the unhedged delta-normal mean P&L. */
    mu: null as null | number,
  },
}));

vi.mock("../Plot", () => ({
  default: (p: any) => (
    <div
      data-testid="plot"
      data-names={p.data.map((t: any) => t.name).join("|")}
      data-shapes={JSON.stringify(p.layout?.shapes ?? [])}
      data-annotations={JSON.stringify(p.layout?.annotations ?? [])}
      data-xtitle={p.layout?.xaxis?.title?.text ?? ""}
    />
  ),
}));

vi.mock("../../../hooks/useOptionsQuery", () => ({
  useVar: () => ({
    data: state.loading
      ? undefined
      : {
          ...varFixture,
          rows: [
            ...(state.negVar
              ? varFixture.rows.map((r) =>
                  r.method === state.negVar!.method && r.book === state.negVar!.book
                    ? { ...r, var_usd: -2443 }
                    : r,
                )
              : varFixture.rows).filter(
              (r) =>
                !state.dropRow ||
                r.method !== state.dropRow.method || r.level !== state.dropRow.level || r.book !== state.dropRow.book,
            ),
            ...(state.extra
              ? (["delta_gamma", "monte_carlo"] as const).map((method) => ({
                  method, level: 0.95, book: "unhedged" as const, var_usd: -1,
                }))
              : []),
          ],
          explain: state.mu == null ? varFixture.explain : {
            ...varFixture.explain!, books: { ...varFixture.explain!.books, unhedged: { ...varFixture.explain!.books.unhedged, mu_pnl: state.mu } },
          },
          warnings: state.warnings,
        },
    isLoading: state.loading,
    error: null,
    isError: false,
  }),
}));

import VarStressTab from "../VarStressTab";
import { useOptionsStore } from "../../../stores/optionsStore";

describe("VarStressTab", () => {
  beforeEach(() => {
    useOptionsStore.getState().initFromMeta(metaFixture);
    state.warnings = [];
    state.loading = false;
    state.negVar = null;
    state.extra = false;
    state.dropRow = null;
    state.mu = null;
  });

  it("var table has two methods two levels unhedged and hedged", () => {
    render(<VarStressTab />);
    const head = within(screen.getByTestId("var-table")).getAllByRole("columnheader");
    expect(head.map((h) => h.textContent)).toEqual(["", "Unhedged", "Hedged", "VaR", "ES", "VaR", "ES"]);
    const rows = screen.getAllByTestId("var-row");
    const text = (r: HTMLElement) => within(r).getAllByRole("cell").map((c) => c.textContent);
    // varFixture: delta_normal is 1.05x historical, hedged is 0.6x unhedged
    expect(rows.map(text)).toEqual([
      ["Historical 95%", "$12,000 (1.20%)", "$18,000 (1.80%)", "$7,200 (0.72%)", "$10,800 (1.08%)"],
      ["Historical 99%", "$19,000 (1.90%)", "$28,500 (2.85%)", "$11,400 (1.14%)", "$17,100 (1.71%)"],
      ["Delta-normal 95%", "$12,600 (1.26%)", "$18,900 (1.89%)", "$7,560 (0.76%)", "$11,340 (1.13%)"],
      ["Delta-normal 99%", "$19,950 (2.00%)", "$29,925 (2.99%)", "$11,970 (1.20%)", "$17,955 (1.80%)"],
    ]);
  });

  it("var table shows VaR with % of capital and ES", () => {
    render(<VarStressTab />);
    const table = screen.getByTestId("var-table");
    const spans = within(table).getAllByRole("columnheader").filter((h) => h.getAttribute("colspan") === "2").map((h) => h.textContent);
    expect(spans).toEqual(["Unhedged", "Hedged"]);
    const first = within(screen.getAllByTestId("var-row")[0]).getAllByRole("cell").map((c) => c.textContent);
    expect(first.slice(1)).toEqual(["$12,000 (1.20%)", "$18,000 (1.80%)", "$7,200 (0.72%)", "$10,800 (1.08%)"]);
  });

  it("var inputs line shows window and hedge", () => {
    render(<VarStressTab />);
    expect(screen.getByTestId("var-inputs")).toHaveTextContent(
      "As of Jun 30, 2025 · spot 22,669.67 · σ 19.6% · horizon 1 day · window 500 days (Jun 28, 2023 → Jun 30, 2025) · net Δ 15.03 units · vega $12/vol pt · hedge -15.03 units · capital $1,000,000",
    );
  });

  it("var explain shows three cards", () => {
    render(<VarStressTab />);
    const box = screen.getByTestId("var-explain");
    expect(within(box).getByRole("heading", { level: 3, name: "How it's calculated" })).toBeInTheDocument();
    expect(box).toHaveTextContent(
      "Δ = net delta (units of the underlying) · vega = $ per 1 vol point, Δσ in vol points · σ_P = std dev of daily P&L · μ_P = expected daily P&L · z = normal quantile (1.645 at 95%, 2.326 at 99%) · φ(z) = normal density at z",
    );
    const cards = ["var-card-historical", "var-card-delta-normal", "var-card-es"].map((id) => within(box).getByTestId(id));
    expect(cards.map((c) => within(c).getByRole("heading", { level: 4 }).textContent)).toEqual(["Historical", "Delta-normal", "Expected shortfall"]);
    cards.forEach((c) => {
      expect(within(c).getByTestId("var-formula")).toBeInTheDocument();
      expect(within(c).getByRole("table")).toBeInTheDocument();
    });
    expect(cards[0].querySelectorAll("sub").length).toBeGreaterThan(0);
    expect(cards[0].querySelector("sup")).not.toBeNull();
    expect(cards[0]).toHaveTextContent("Replays each of the last 500 days' market moves on today's position and ranks the losses.");
    expect(cards[0]).toHaveTextContent("lossi = −[V(S·eri, σ + Δσi) − V(S, σ)]");
    const cells = (c: HTMLElement) => within(c).getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("cell").map((x) => x.textContent));
    expect(cells(cards[0])).toEqual([["Unhedged", "$12,000", "$19,000"], ["Hedged", "$7,200", "$11,400"]]);
    expect(cells(cards[1])).toEqual([
      ["Unhedged", "15.03", "$20,640", "-$17", "$12,600", "$19,950"],
      ["Hedged", "0.00", "$4,101", "-$3", "$7,560", "$11,970"],
    ]);
  });

  it("delta-normal card shows delta-only formula", () => {
    render(<VarStressTab />);
    const card = screen.getByTestId("var-card-delta-normal");
    expect(card).toHaveTextContent("Approximates P&L as a straight line in the price move only (delta), assumed normally distributed. Vol moves are not counted here; the historical method includes them.");
    const formula = within(card).getByTestId("var-formula");
    expect(formula).toHaveTextContent("P&L ≈ θ·t + Δ·ΔS");
    expect(formula).toHaveTextContent("σP = |Δ|·√Var(ΔS)");
    expect(formula).toHaveTextContent("μP = θ·t + Δ·mean(ΔS)");
    expect(formula).toHaveTextContent("VaR = z·σP − μP");
    expect(formula.textContent).not.toMatch(/vega|Cov|Δσ/);
  });

  it("es card explains es with numbers", () => {
    render(<VarStressTab />);
    const card = screen.getByTestId("var-card-es");
    expect(card).toHaveTextContent("VaR is where the worst days start; ES is the average loss on those days, so it shows how deep the tail goes.");
    expect(card).toHaveTextContent("Historical: ES = average of the losses ≥ VaR");
    expect(card).toHaveTextContent("Delta-normal: ES = σP·φ(z) / (1 − level) − μP");
    const rows = within(card).getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("cell").map((x) => x.textContent));
    expect(within(card).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Book", "Hist ES95", "Hist ES99", "DN ES95", "DN ES99"]);
    expect(rows[0]).toEqual(["Unhedged", "$18,000", "$28,500", "$18,900", "$29,925"]);
    expect(card).toHaveTextContent("Unhedged historical ES95 $18,000 = average of the 25 worst of 500 days");
    expect(card).toHaveTextContent("Unhedged delta-normal ES95 = $20,640 × 0.103 / 0.05 + $17 = $18,900");
  });

  it("delta-normal example shows clean signs", () => {
    state.mu = -956;
    const { unmount } = render(<VarStressTab />);
    expect(screen.getByTestId("var-card-delta-normal")).toHaveTextContent("Unhedged VaR95 = 1.645 × $20,640 + $956 = $12,600");
    expect(screen.getByTestId("var-explain").textContent).not.toContain("(-$");
    unmount();
    state.mu = 956;
    render(<VarStressTab />);
    expect(screen.getByTestId("var-card-delta-normal")).toHaveTextContent("Unhedged VaR95 = 1.645 × $20,640 − $956 = $12,600");
  });

  it("historical example names tail days", () => {
    render(<VarStressTab />);
    expect(screen.getByTestId("var-card-historical")).toHaveTextContent("Unhedged VaR95 $12,000: only 25 of 500 days lost more.");
  });

  it("loss chart labels the VaR lines", () => {
    const { container } = render(<VarStressTab />);
    const plot = container.querySelector('[data-testid="plot"]') as HTMLElement;
    expect(plot.getAttribute("data-xtitle")).toBe("Loss $ (right = losing money, left = gaining)");
    const notes: { x: number; text: string }[] = JSON.parse(plot.getAttribute("data-annotations")!);
    expect(notes.map((a) => [a.x, a.text])).toEqual([[12000, "VaR95 $12,000"], [19000, "VaR99 $19,000"]]);
    expect(screen.getByText("Each bar counts days whose re-priced loss fell in that range.")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("histogram book"), { target: { value: "hedged" } });
    const hedged: { text: string }[] = JSON.parse((container.querySelector('[data-testid="plot"]') as HTMLElement).getAttribute("data-annotations")!);
    expect(hedged.map((a) => a.text)).toEqual(["VaR95 $7,200", "VaR99 $11,400"]);
  });

  it("var table ignores methods the app does not show", () => {
    state.extra = true;
    render(<VarStressTab />);
    expect(screen.getAllByTestId("var-row")).toHaveLength(4);
    expect(screen.queryByTestId("var-negative-note")).not.toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/Monte Carlo|Delta-gamma/);
  });

  it("shows warnings from result", () => {
    state.warnings = ["VaR window has 180 days, fewer than the 500 asked for"];
    render(<VarStressTab />);
    expect(
      screen.getByText("VaR window has 180 days, fewer than the 500 asked for"),
    ).toBeInTheDocument();
  });

  it("loss distribution is historical with an unhedged and hedged switch", () => {
    const container = render(<VarStressTab />).container;
    const plot = () => container.querySelector('[data-testid="plot"]')!;
    expect(plot().getAttribute("data-names")).toBe("Historical Unhedged");
    expect(screen.queryByLabelText("histogram source")).toBeNull();

    fireEvent.change(screen.getByLabelText("histogram book"), { target: { value: "hedged" } });
    expect(plot().getAttribute("data-names")).toBe("Historical Hedged");
  });

  it("renders loading then data without hook errors", () => {
    state.loading = true;
    const { rerender } = render(<VarStressTab />);
    expect(screen.getByText("Running VaR…")).toBeInTheDocument();

    state.loading = false;
    rerender(<VarStressTab />);
    expect(screen.getAllByTestId("var-row")).toHaveLength(4);
  });

  it("histogram marks the 95% and 99% historical VaR with vertical lines", () => {
    const { container } = render(<VarStressTab />);
    const shapes: { x0: number; x1: number; yref?: string }[] = JSON.parse(
      (container.querySelector('[data-testid="plot"]' as any) as HTMLElement).getAttribute("data-shapes")!,
    );
    expect(shapes.map((s) => s.x0)).toEqual([12000, 19000]);
    for (const s of shapes) {
      expect(s.x0).toBe(s.x1);
      expect(s.yref).toBe("paper");
    }
  });

  it("negative var note has no delta gamma", () => {
    state.negVar = { method: "delta_normal", book: "hedged" };
    render(<VarStressTab />);
    const note = screen.getByTestId("var-negative-note");
    expect(note.textContent).toBe(
      "Negative VaR means no loss is expected at that level: the position gains, for example from time decay. Delta-normal sees only delta, so a delta-hedged position shows little or no risk there.",
    );
    expect(note.textContent).not.toMatch(/delta-gamma/i);
  });

  it("missing var value shows a dash", () => {
    state.dropRow = { method: "delta_normal", level: 0.99, book: "hedged" };
    render(<VarStressTab />);
    const rows = screen.getAllByTestId("var-row");
    const text = (r: HTMLElement) => within(r).getAllByRole("cell").map((c) => c.textContent);
    expect(text(rows[3])).toEqual(["Delta-normal 99%", "$19,950 (2.00%)", "$29,925 (2.99%)", "\u2014", "\u2014"]);
    expect(document.body.textContent).not.toContain("$0");
  });

  it("no note when every var is positive", () => {
    render(<VarStressTab />);
    expect(screen.queryByTestId("var-negative-note")).not.toBeInTheDocument();
  });
});
