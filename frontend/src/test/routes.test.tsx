import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../components/options/Plot", () => ({ default: () => <div data-testid="plot" /> }));
vi.mock("../services/optionsService", () => ({
  getMeta: vi.fn(),
  postGreeks: vi.fn(),
  postChain: vi.fn(),
  postVar: vi.fn(),
  postReplay: vi.fn(),
  postPolygonFetch: vi.fn(),
  errorMessage: (e: unknown) => String((e as { message?: string })?.message ?? e),
}));

import { appRoutes } from "../components/layout/AppShell";
import { useOptionsStore } from "../stores/optionsStore";
import * as service from "../services/optionsService";
import {
  chainFixture, greeksFixture, metaStraddleFixture, replayFixture, varFixture,
} from "./fixtures";

function renderAt(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createMemoryRouter(appRoutes, { initialEntries: [path] });
  render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return router;
}

beforeEach(() => {
  useOptionsStore.setState({ meta: null, settings: null, book: { legs: [], as_of: null } });
  vi.mocked(service.getMeta).mockResolvedValue(metaStraddleFixture);
  vi.mocked(service.postGreeks).mockResolvedValue(greeksFixture);
  vi.mocked(service.postChain).mockResolvedValue(chainFixture);
  vi.mocked(service.postVar).mockResolvedValue(varFixture);
  vi.mocked(service.postReplay).mockResolvedValue(replayFixture);
});

/** /meta leaves the start empty (D100); these routes need a replay, so the user has "picked" one. */
const pickStart = () =>
  vi.mocked(service.getMeta).mockResolvedValue({
    ...metaStraddleFixture,
    defaults: { ...metaStraddleFixture.defaults, replay: { ...metaStraddleFixture.defaults.replay, start: "2020-07-01" } },
  });

const STEP_IDS = ["market", "strategy", "risk"];
const stepLinks = () => STEP_IDS.map((id) => screen.getByTestId(`step-${id}`));

describe("routes", () => {
  it("/ shows Market", async () => {
    const router = renderAt("/");
    expect(await screen.findByTestId("chain-row-650")).toBeInTheDocument();
    expect(screen.queryByTestId("vol-panel")).toBeNull(); // the volatility panel starts closed
    expect(router.state.location.pathname).toBe("/market");
    expect(screen.getByTestId("step-market")).toHaveAttribute("aria-current", "page");
  });

  it("/risk shows hedge and VaR on one page", async () => {
    pickStart();
    const router = renderAt("/risk");
    expect(await screen.findByTestId("stats-grid")).toBeInTheDocument();
    expect(await screen.findByTestId("var-table")).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/risk");
    expect(screen.getByTestId("position-strip")).toBeInTheDocument();
  });

  it("risk has no tabs and no removed sections", async () => {
    renderAt("/risk");
    await screen.findByTestId("var-table");
    expect(screen.queryByRole("tab")).toBeNull();
    expect(document.querySelector('[data-testid^="risk-step-"]')).toBeNull();
    const text = document.body.textContent ?? "";
    for (const gone of ["Exposure", "Scenarios", "Tune hedge", "Limit", "Monte Carlo", "Delta-gamma"]) {
      expect(text, gone).not.toContain(gone);
    }
    for (const id of ["limit-card", "var-badge", "greeks-net-row", "scenario-grid"]) {
      expect(screen.queryByTestId(id), id).toBeNull();
    }
  });

  it("unknown path shows Market", async () => {
    const router = renderAt("/nope/deeper");
    expect(await screen.findByTestId("chain-row-650")).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/market");
  });

  it("old risk step links redirect to risk", async () => {
    pickStart();
    for (const old of ["exposure", "scenarios", "hedge", "tune", "var", "nonsense"]) {
      const router = renderAt(`/risk/${old}`);
      expect(await screen.findByTestId("stats-grid")).toBeInTheDocument();
      expect(router.state.location.pathname).toBe("/risk");
      cleanup();
    }
  });

  it("pricing route falls back to market", async () => {
    const router = renderAt("/pricing");
    expect(await screen.findByTestId("chain-row-650")).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/market");
    expect(screen.getByTestId("step-market")).toHaveAttribute("aria-current", "page");
  });

  it("step nav lists market, strategy, risk", async () => {
    const router = renderAt("/market");
    await screen.findByTestId("chain-row-650");
    const links = stepLinks();
    expect(links.map((l) => l.textContent)).toEqual(["1 Market", "2 Strategy · 2 legs", "3 Risk"]);
    expect(links.map((l) => l.getAttribute("href"))).toEqual(["/market", "/strategy", "/risk"]);
    expect(links.map((l) => l.getAttribute("aria-current"))).toEqual(["page", null, null]);

    fireEvent.click(screen.getByTestId("step-strategy"));
    await screen.findByTestId("strategy-chart");
    expect(router.state.location.pathname).toBe("/strategy");
    expect(stepLinks().map((l) => l.getAttribute("aria-current"))).toEqual([null, "page", null]);

    fireEvent.click(screen.getByTestId("step-risk"));
    await screen.findByTestId("var-table");
    expect(stepLinks().map((l) => l.getAttribute("aria-current"))).toEqual([null, null, "page"]);
  });

  it("no percent of spot anywhere", async () => {
    for (const [path, ready] of [["/market", "chain-row-650"], ["/strategy", "strategy-chart"]]) {
      renderAt(path);
      await screen.findByTestId(ready);
      expect(screen.queryByText(/% of spot/)).toBeNull();
      expect(screen.queryByText("Strike mode")).toBeNull();
      expect(document.querySelector('[data-setting="chain.strike_unit"]')).toBeNull();
      cleanup();
    }
  });

  it("Strategy link shows the leg count", async () => {
    renderAt("/market");
    await screen.findByTestId("chain-row-650");
    expect(screen.getByTestId("step-strategy")).toHaveTextContent("2 Strategy · 2 legs");
    act(() => useOptionsStore.getState().applyPreset("long_call"));
    expect(screen.getByTestId("step-strategy")).toHaveTextContent("2 Strategy · 1 leg");
    act(() => useOptionsStore.getState().setLegs([]));
    expect(screen.getByTestId("step-strategy")).toHaveTextContent("2 Strategy · 0 legs");
  });

  it("the page-level greeks result reaches Strategy and Risk", async () => {
    renderAt("/strategy");
    // the payoff chart and the position strip read the page-level result
    await screen.findByTestId("strategy-chart");
    fireEvent.click(screen.getByTestId("next-risk"));
    expect(await screen.findByTestId("var-table")).toBeInTheDocument();
    await waitFor(() => expect(within(screen.getByTestId("position-strip")).getAllByTestId("risk-leg-row")).toHaveLength(2));
  });
});

// ---- settings coverage (D56): 02-pages §3, written out here as the definition of done ----

const TOP_BAR = ["market.ticker", "vol.source", "vol.shift_pts", "market.rate_mode", "market.q",
  "pricing.tree_steps", "bar_size"];
/** Vol fields that follow the vol source. */
const VOL_BY_SOURCE: Record<string, string[]> = {
  vxn: [],
  realized: ["vol.realized_window"],
  ewma: ["vol.realized_window", "vol.ewma_lambda"],
  manual: ["vol.manual"],
};
const HEDGE = ["hedge.mode", "hedge.target", "rebalance.trigger", "rebalance.every_n", "rebalance.unit",
  "rebalance.band_units", "costs.hedge_bp", "costs.option_pct", "replay.start", "replay.end", "replay.at_expiry",
  "replay.after_exercise"];
const ROUTE_OWN: Record<string, string[]> = {
  "/market": ["chain.expiry", "chain.width"],
  "/strategy": ["market.multiplier"],
  "/risk": [...HEDGE, "var.horizon_days", "var.window"],
};
/** Every path of 02-pages §3. */
const ALL_PATHS = [...new Set(["market.rate_manual", ...TOP_BAR, ...Object.values(VOL_BY_SOURCE).flat(), ...Object.values(ROUTE_OWN).flat()])];

const settingsInDocument = () =>
  [...new Set([...document.querySelectorAll("[data-setting]")].map((e) => e.getAttribute("data-setting") as string))].sort();

describe("settings coverage", () => {
  const seen = new Set<string>();

  it.each(Object.keys(ROUTE_OWN))("%s shows exactly its settings with the inputs panel open", async (route) => {
    renderAt(route);
    await screen.findByTestId("market-bar");
    // each route's own body has loaded before the panel is opened
    await screen.findByTestId(
      { "/market": "chain-row-650", "/strategy": "strategy-chart", "/risk": "var-table" }[route] as string,
    );
    fireEvent.click(screen.getByRole("button", { name: /market inputs/i }));
    expect(screen.getByTestId("market-inputs")).toBeInTheDocument();

    for (const [source, extra] of Object.entries(VOL_BY_SOURCE)) {
      act(() => useOptionsStore.getState().setSettings("vol.source", source));
      const expected = [...new Set([...TOP_BAR, ...extra, ...ROUTE_OWN[route]])].sort();
      const actual = settingsInDocument();
      expect(actual, `${route} with vol source ${source}`).toEqual(expected);
      actual.forEach((p) => seen.add(p));
    }
    // The manual rate shows only in manual rate mode.
    act(() => useOptionsStore.getState().setSettings("market.rate_mode", "manual"));
    expect(settingsInDocument(), `${route} with manual rate`).toContain("market.rate_manual");
    settingsInDocument().forEach((p) => seen.add(p));
    act(() => useOptionsStore.getState().setSettings("market.rate_mode", "data"));
  });

  it("every path of 02-pages §3 appears on some route", () => {
    expect([...seen].sort()).toEqual([...ALL_PATHS].sort());
  });
});
