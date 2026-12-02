import { describe, it, expect, beforeEach, vi } from "vitest";
import { render as rtlRender, screen, fireEvent, act, waitFor, type RenderOptions } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement, ReactNode } from "react";
import SettingsRail, { MultiplierControl, TickerControl, type SectionId } from "../SettingsRail";
import { useOptionsStore } from "../../../stores/optionsStore";
import { metaFixture, metaImpliedFixture, metaPolygonFixture, polygonFetchFixture } from "../../../test/fixtures";
import { getMeta, getTickers, postPolygonFetch } from "../../../services/optionsService";
import type { Leg } from "../../../types/options";

vi.mock("../../../services/optionsService", () => ({
  postPolygonFetch: vi.fn(),
  getMeta: vi.fn(),
  getTickers: vi.fn(),
  errorMessage: (e: unknown) => (e as Error).message,
}));

// TickerControl holds the ticker search box, which uses react-query.
const client = new QueryClient();
const Providers = ({ children }: { children: ReactNode }) => (
  <QueryClientProvider client={client}>{children}</QueryClientProvider>
);
const render = (ui: ReactElement, options?: RenderOptions) => rtlRender(ui, { wrapper: Providers, ...options });

const STATIC_PATHS = [
  "market.rate_mode",
  "market.q",
  "bar_size",
  "pricing.tree_steps",
  "vol.source",
  "vol.shift_pts",
  "costs.hedge_bp",
  "costs.option_pct",
  "hedge.mode",
  "hedge.target",
  "rebalance.trigger",
  "rebalance.every_n",
  "rebalance.unit",
  "rebalance.band_units",
  "replay.at_expiry",
  "replay.after_exercise",
  "var.horizon_days",
  "var.window",
];

beforeEach(() => {
  vi.clearAllMocks();
  useOptionsStore.getState().initFromMeta(metaFixture);
});

describe("SettingsRail", () => {
  it("clicking a group header expands it", () => {
    render(<SettingsRail />);
    const volHeader = screen.getByRole("button", { name: "Vol" });
    expect(volHeader.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(volHeader);
    expect(volHeader.getAttribute("aria-expanded")).toBe("true");
    expect(
      document.querySelector(`[data-setting="vol.shift_pts"] input`),
    ).not.toBeNull();
  });

  it("every core setting has a control", () => {
    render(
      <>
        <MultiplierControl />
        <SettingsRail />
      </>,
    );
    expect(document.querySelector(`[data-setting="market.multiplier"]`)).not.toBeNull();
    for (const p of STATIC_PATHS) {
      expect(document.querySelector(`[data-setting="${p}"]`), p).not.toBeNull();
    }
    // Vol-dependent controls surface only for their source.
    act(() => useOptionsStore.getState().setSettings("vol.source", "vxn"));
    expect(document.querySelector(`[data-setting="vol.ewma_lambda"]`)).toBeNull();
    act(() => useOptionsStore.getState().setSettings("vol.source", "ewma"));
    expect(document.querySelector(`[data-setting="vol.ewma_lambda"]`)).not.toBeNull();
    expect(document.querySelector(`[data-setting="vol.realized_window"]`)).not.toBeNull();
    act(() => useOptionsStore.getState().setSettings("vol.source", "manual"));
    expect(document.querySelector(`[data-setting="vol.manual"]`)).not.toBeNull();
  });

  it("after-exercise select: wait default, disabled in stop mode", () => {
    render(<SettingsRail />);
    const box = document.querySelector(`[data-setting="replay.after_exercise"]`) as HTMLElement;
    expect(box.textContent).toContain("Wait for expiry");
    expect(box.querySelector('[aria-disabled="true"]')).toBeNull();
    act(() => useOptionsStore.getState().setSettings("replay.at_expiry", "stop"));
    const box2 = document.querySelector(`[data-setting="replay.after_exercise"]`) as HTMLElement;
    expect(box2.querySelector('[aria-disabled="true"]')).not.toBeNull();
  });

  it("valid number written to store", () => {
    render(<SettingsRail />);
    const input = document.querySelector(`[data-setting="rebalance.every_n"] input`) as HTMLInputElement;
    fireEvent.change(input, { target: { value: "5" } });
    expect(useOptionsStore.getState().settings!.rebalance.every_n).toBe(5);
  });

  it("rail offers option rolls unit", () => {
    render(<SettingsRail />);
    const cb = document.querySelector('[data-setting="rebalance.unit"] [role="combobox"]') as HTMLElement;
    expect(cb.textContent).toContain("option rolls"); // the fixture default is rolls
    act(() => {
      fireEvent.mouseDown(cb, { button: 0 });
    });
    const labels = Array.from(document.querySelectorAll('[role="option"]')).map((e) => e.textContent);
    expect(labels).toEqual(["option rolls", "days", "weeks", "months", "years"]);
  });

  it("invalid number not written to store", () => {
    render(<SettingsRail />);
    const input = document.querySelector(`[data-setting="pricing.tree_steps"] input`) as HTMLInputElement;
    fireEvent.change(input, { target: { value: "10" } });
    fireEvent.change(input, { target: { value: "" } });
    expect(useOptionsStore.getState().settings!.pricing.tree_steps).toBe(200);
    expect(input.getAttribute("aria-invalid")).toBe("true");
  });

  it("vol fields follow source", () => {
    render(<SettingsRail />);
    act(() => useOptionsStore.getState().setSettings("vol.source", "vxn"));
    expect(document.querySelector(`[data-setting="vol.ewma_lambda"]`)).toBeNull();
    act(() => useOptionsStore.getState().setSettings("vol.source", "ewma"));
    expect(document.querySelector(`[data-setting="vol.ewma_lambda"]`)).not.toBeNull();
  });

  it("vol source lists implied only when meta has implied_vol", () => {
    // MUI Select renders a combobox div (no button); open it via mouseDown,
    // then read the option rows by role="option".
    const openSource = () => {
      const cb = document.querySelector('[data-setting="vol.source"] [role="combobox"]') as HTMLElement;
      act(() => {
        fireEvent.mouseDown(cb, { button: 0 });
      });
      // Wait for the menu to open before reading options.
      expect(cb.getAttribute("aria-expanded")).toBe("true");
    };
    const hasImplied = () =>
      Array.from(document.querySelectorAll('[role="option"]')).some((e) => e.textContent?.includes("Implied"));

    const { unmount: u1 } = render(<SettingsRail sections={["vol"]} />);
    openSource();
    expect(hasImplied()).toBe(false);
    u1();

    act(() => useOptionsStore.getState().initFromMeta(metaImpliedFixture));
    const { unmount: u2 } = render(<SettingsRail sections={["vol"]} />);
    openSource();
    expect(hasImplied()).toBe(true);
    u2();

    // Listed while current source is implied even if meta later loses implied_vol.
    act(() => {
      useOptionsStore.getState().initFromMeta(metaFixture);
      useOptionsStore.getState().setSettings("vol.source", "implied");
    });
    const { unmount: u3 } = render(<SettingsRail sections={["vol"]} />);
    openSource();
    expect(hasImplied()).toBe(true);
    u3();
  });

  it("implied source shows the read-only value with hover text", () => {
    act(() => useOptionsStore.getState().initFromMeta(metaImpliedFixture));
    act(() => useOptionsStore.getState().setSettings("vol.source", "implied"));
    render(<SettingsRail sections={["vol"]} />);

    const row = screen.getByTestId("vol-implied") as HTMLElement;
    expect(row.textContent).toBe("28.3%");
    expect(row).toHaveAttribute(
      "title",
      "At-the-money implied vol of the listed expiry nearest 30 days out, from the latest session.",
    );

    act(() => useOptionsStore.getState().setSettings("vol.source", "vxn"));
    render(<SettingsRail sections={["vol"]} />);
    expect(screen.queryByTestId("vol-implied")).toBeNull();
  });

  it("reset restores defaults", () => {
    render(<SettingsRail />);
    useOptionsStore.getState().setSettings("vol.shift_pts", 5);
    expect(useOptionsStore.getState().settings!.vol.shift_pts).toBe(5);
    fireEvent.click(screen.getByRole("button", { name: /reset to defaults/i }));
    expect(useOptionsStore.getState().settings!.vol.shift_pts).toBe(0);
  });

  it("ticker box replaces source select", () => {
    render(<TickerControl />);
    expect(screen.queryByText("Polygon ticker")).toBeNull();
    expect(screen.queryByText("Class file")).toBeNull();
    expect(document.querySelector('[data-setting="market.ticker"] input')).not.toBeNull();
    expect(screen.getByRole("button", { name: /refresh/i })).toBeInTheDocument();
  });

  it("no Load button; Refresh reloads the current ticker with refresh true", async () => {
    vi.mocked(postPolygonFetch).mockResolvedValue(polygonFetchFixture);
    vi.mocked(getMeta).mockResolvedValue(metaPolygonFixture);
    act(() => {
      useOptionsStore.getState().setSettings("market.source", "polygon");
      useOptionsStore.getState().setSettings("market.ticker", "QQQ");
    });
    render(<TickerControl />);
    expect(screen.queryByRole("button", { name: /^load$/i })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: /refresh/i }));
    await waitFor(() => expect(getMeta).toHaveBeenCalledWith("polygon", "QQQ"));
    expect(postPolygonFetch).toHaveBeenCalledWith({ ticker: "QQQ", refresh: true });
    expect(screen.getByTestId("polygon-status").textContent?.trim()).toBe("");
  });

  it("Refresh of USATECH reloads class meta", async () => {
    vi.mocked(getMeta).mockResolvedValue(metaFixture);
    render(<TickerControl />);

    fireEvent.click(screen.getByRole("button", { name: /refresh/i }));
    await waitFor(() => expect(getMeta).toHaveBeenCalledWith("class", "USATECH"));
    expect(postPolygonFetch).not.toHaveBeenCalled();
    expect(useOptionsStore.getState().settings!.market.source).toBe("class");
  });

  it("Refresh error shows message", async () => {
    vi.mocked(postPolygonFetch).mockRejectedValue(
      new Error("Your Polygon plan does not cover ZZZ (403)"),
    );
    act(() => {
      useOptionsStore.getState().setSettings("market.source", "polygon");
      useOptionsStore.getState().setSettings("market.ticker", "ZZZ");
    });
    render(<TickerControl />);

    fireEvent.click(screen.getByRole("button", { name: /refresh/i }));
    await waitFor(() =>
      expect(screen.getByTestId("polygon-status").textContent).toContain(
        "Your Polygon plan does not cover ZZZ (403)",
      ),
    );
  });

  it("refresh keeps the book", async () => {
    vi.mocked(getMeta).mockResolvedValue(metaPolygonFixture);
    vi.mocked(postPolygonFetch).mockResolvedValue(polygonFetchFixture);
    const legs = [{ kind: "put" as const, qty: 3, strike_mode: "abs" as const, strike: 90, tenor_days: 45, style: "auto" as const }];
    act(() => {
      useOptionsStore.getState().setSettings("market.source", "polygon");
      useOptionsStore.getState().setSettings("market.ticker", "QQQ");
      useOptionsStore.getState().setLegs(legs);
    });
    render(<TickerControl />);

    fireEvent.click(screen.getByRole("button", { name: /refresh/i }));
    await waitFor(() => expect(getMeta).toHaveBeenCalled());
    await waitFor(() => expect(screen.getByRole("button", { name: /refresh/i })).toBeEnabled());
    // The new meta's default preset has two legs; the book keeps the one the user built.
    expect(useOptionsStore.getState().book.legs).toEqual(legs);
  });

  // A second ticker whose preset strikes are all different, with a different default preset.
  const shift = (l: Leg): Leg => ({ ...l, strike: l.strike + 5000 });
  const metaNew = {
    ...metaPolygonFixture,
    presets: Object.fromEntries(Object.entries(metaPolygonFixture.presets).map(([k, v]) => [k, v.map(shift)])),
    default_preset: "long_call",
  };

  async function switchToQQQ() {
    vi.mocked(getTickers).mockResolvedValue({ status: "ready", hits: [], note: null });
    vi.mocked(getMeta).mockResolvedValue(metaNew);
    vi.mocked(postPolygonFetch).mockResolvedValue(polygonFetchFixture);
    const user = userEvent.setup();
    render(<TickerControl />);
    await user.click(screen.getByLabelText("Ticker"));
    await user.keyboard("qqq{Enter}");
    await waitFor(() => expect(getMeta).toHaveBeenCalledWith("polygon", "QQQ"));
    await waitFor(() => expect(screen.getByRole("button", { name: /refresh/i })).toBeEnabled());
  }

  it("ticker switch keeps the preset at the new prices", async () => {
    act(() => useOptionsStore.getState().applyPreset("collar"));
    await switchToQQQ();
    expect(useOptionsStore.getState().book.legs).toEqual(metaNew.presets.collar);
  });

  it("ticker switch with a custom book loads the default preset", async () => {
    const custom = [{ kind: "put" as const, qty: 3, strike_mode: "abs" as const, strike: 90, tenor_days: 45, style: "auto" as const }];
    act(() => useOptionsStore.getState().setLegs(custom));
    await switchToQQQ();
    expect(useOptionsStore.getState().book.legs).toEqual(metaNew.presets.long_call);
  });

  it("VXN warning only when vxn_applies is false and the source is vxn", () => {
    const WARNING = "VXN is the Nasdaq-100 implied vol, not AAPL's. Use realized or EWMA for this ticker.";
    act(() => {
      useOptionsStore.getState().initFromMeta({ ...metaFixture, vxn_applies: false });
      useOptionsStore.getState().setSettings("market.ticker", "AAPL");
      useOptionsStore.getState().setSettings("vol.source", "vxn");
    });
    const { unmount } = render(<TickerControl />);
    expect(screen.getByText(WARNING)).toBeInTheDocument();
    unmount();

    act(() => useOptionsStore.getState().setSettings("vol.source", "realized"));
    const second = render(<TickerControl />);
    expect(screen.queryByText(WARNING)).toBeNull();
    second.unmount();

    act(() => {
      useOptionsStore.getState().initFromMeta({ ...metaFixture, vxn_applies: true });
      useOptionsStore.getState().setSettings("market.ticker", "AAPL");
      useOptionsStore.getState().setSettings("vol.source", "vxn");
    });
    render(<TickerControl />);
    expect(screen.queryByText(WARNING)).toBeNull();
  });

  it("renders then updates without hook errors", async () => {
    vi.mocked(getMeta).mockResolvedValue(metaPolygonFixture);
    render(
      <>
        <TickerControl />
        <SettingsRail />
      </>,
    );
    expect(
      document.querySelector(`[data-setting="rebalance.every_n"]`),
    ).not.toBeNull();

    act(() => useOptionsStore.getState().setSettings("market.source", "polygon"));
    await waitFor(() =>
      expect(
        document.querySelector(`[data-setting="market.ticker"]`),
      ).not.toBeNull(),
    );
    expect(
      document.querySelector(`[data-setting="vol.source"]`),
    ).not.toBeNull();
  });
});

const SECTION_ORDER: SectionId[] = ["vol", "rates", "pricing", "hedge", "rebalance", "costs", "replay", "var"];
const headers = () =>
  Array.from(document.querySelectorAll(".MuiAccordionSummary-root")).map((e) => e.textContent);
const settingsIn = () =>
  Array.from(document.querySelectorAll("[data-setting]")).map((e) => e.getAttribute("data-setting")!);

describe("SettingsRail rates (T69)", () => {
  const field = (path: string) => document.querySelector(`[data-setting="${path}"]`) as HTMLElement | null;
  const inputOf = (path: string) => field(path)!.querySelector("input") as HTMLInputElement;

  it("dividend shows as percent", () => {
    act(() => useOptionsStore.getState().setSettings("market.q", 0.00304678));
    render(<SettingsRail sections={["rates"]} />);
    expect(inputOf("market.q").value).toBe("0.30");
    expect(field("market.q")!.textContent).toContain("%");
  });

  it("typing a percent stores a decimal", () => {
    render(<SettingsRail sections={["rates"]} />);
    fireEvent.change(inputOf("market.q"), { target: { value: "0.5" } });
    expect(useOptionsStore.getState().settings!.market.q).toBe(0.005);
  });

  it("manual rate hidden in data mode", () => {
    render(<SettingsRail sections={["rates"]} />);
    expect(useOptionsStore.getState().settings!.market.rate_mode).toBe("data");
    expect(field("market.rate_manual")).toBeNull();
  });

  it("manual rate shown as percent in manual mode", () => {
    act(() => useOptionsStore.getState().setSettings("market.rate_mode", "manual"));
    render(<SettingsRail sections={["rates"]} />);
    expect(inputOf("market.rate_manual").value).toBe("4.00");
  });

  it("a store change from outside shows in the field", () => {
    render(<SettingsRail sections={["rates"]} />);
    act(() => useOptionsStore.getState().setSettings("market.q", 0.0123));
    expect(inputOf("market.q").value).toBe("1.23");
  });
});

describe("SettingsRail sections (T40)", () => {
  it("sections prop renders only those sections in order", () => {
    render(<SettingsRail sections={["var", "rates", "vol"]} />);
    expect(headers()).toEqual(["VaR", "Rates", "Vol"]);
    expect(document.querySelector('[data-setting="pricing.tree_steps"]')).toBeNull();
  });

  it("default renders all eight sections", () => {
    render(<SettingsRail />);
    expect(headers()).toEqual(["Vol", "Rates", "Pricing", "Hedge", "Rebalance", "Costs", "Replay", "VaR"]);
  });

  it("var section holds the horizon and the window only", () => {
    render(<SettingsRail sections={["var"]} />);
    expect(settingsIn()).toEqual(["var.horizon_days", "var.window"]);
  });

  it("rates section holds rate mode, dividend yield, bar size (manual rate only in manual mode)", () => {
    render(<SettingsRail sections={["rates"]} />);
    expect(settingsIn()).toEqual(["market.rate_mode", "market.q", "bar_size"]);
  });

  it("replay rail box has no date fields", () => {
    render(<SettingsRail sections={["replay"]} />);
    expect(settingsIn()).toEqual(["replay.at_expiry", "replay.after_exercise"]);
  });

  it("TickerControl and MultiplierControl carry their data-setting", () => {
    render(
      <>
        <TickerControl />
        <MultiplierControl />
      </>,
    );
    expect(settingsIn()).toEqual(["market.ticker", "market.multiplier"]);
  });

  it("all sections plus the two controls render every path of 02-pages §3 that is not chain.*, each once (bar_size may appear twice)", () => {
    const expected = [
      "market.ticker", "market.multiplier",
      "vol.source", "vol.realized_window", "vol.ewma_lambda", "vol.manual", "vol.shift_pts",
      "market.rate_mode", "market.rate_manual", "market.q", "pricing.tree_steps", "bar_size",
      "hedge.mode", "hedge.target",
      "rebalance.trigger", "rebalance.every_n", "rebalance.unit", "rebalance.band_units",
      "costs.hedge_bp", "costs.option_pct",
      "replay.at_expiry", "replay.after_exercise",
      "var.horizon_days", "var.window",
    ];
    const seen = new Map<string, number>();
    act(() => useOptionsStore.getState().setSettings("market.rate_mode", "manual"));
    // vol.realized_window, vol.ewma_lambda and vol.manual show for one source each.
    for (const source of ["realized", "ewma", "manual"] as const) {
      act(() => useOptionsStore.getState().setSettings("vol.source", source));
      const { unmount } = render(
        <>
          <TickerControl />
          <MultiplierControl />
          <SettingsRail sections={SECTION_ORDER} />
        </>,
      );
      const counts = new Map<string, number>();
      for (const p of settingsIn()) counts.set(p, (counts.get(p) ?? 0) + 1);
      for (const [p, n] of counts) {
        if (p.startsWith("vol.") && p !== "vol.source" && p !== "vol.shift_pts") seen.set(p, n);
        else if (!seen.has(p)) seen.set(p, n);
      }
      unmount();
    }
    expect([...seen.keys()].sort()).toEqual([...expected].sort());
    for (const [p, n] of seen) expect(n, p).toBe(p === "bar_size" ? 2 : 1);
  });
});
