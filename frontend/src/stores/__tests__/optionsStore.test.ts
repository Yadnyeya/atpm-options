import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useOptionsStore, type ChainView } from "../optionsStore";
import { chainFixture } from "../../test/fixtures";
import type {
  Book,
  Leg,
  MetaResult,
  Settings,
} from "../../types/options";

function makeSettings(overrides: Partial<Settings> = {}): Settings {
  return {
    market: {
      source: "class",
      ticker: "USATECH",
      multiplier: 100,
      capital: 1_000_000,
      rate_mode: "data",
      rate_manual: 0.04,
      q: 0.007,
    },
    pricing: { tree_steps: 200 },
    vol: {
      source: "vxn",
      realized_window: 20,
      ewma_lambda: 0.94,
      manual: 0.2,
      implied: null,
      shift_pts: 0,
    },
    costs: { hedge_bp: 1, option_pct: 2 },
    hedge: { mode: "delta", target: "zero" },
    rebalance: { trigger: "schedule", every_n: 1, unit: "days", band_units: 10 },
    replay: {
      start: "2020-07-01",
      end: "2025-06-30",
      at_expiry: "roll",
      is_start: "2020-07-01",
      is_end: "2023-12-31",
      oos_start: "2024-01-01",
      oos_end: "2025-06-30",
    },
    var: {
      methods: ["historical"],
      levels: [0.95],
      horizon_days: 1,
      window: 500,
      mc_draws: 10_000,
      seed: 42,
      vol_shocks: true,
      limit_pct: 2,
      limit_level: 0.99,
    },
    stress: { scenarios: null },
    ...overrides,
  };
}

const shortStraddle: Leg[] = [
  {
    kind: "call",
    qty: 1,
    strike_mode: "abs",
    strike: 100,
    tenor_days: 30,
    style: "european",
  },
  {
    kind: "put",
    qty: -1,
    strike_mode: "abs",
    strike: 100,
    tenor_days: 30,
    style: "european",
  },
];

const ironCondor: Leg[] = [
  {
    kind: "call",
    qty: 1,
    strike_mode: "abs",
    strike: 105,
    tenor_days: 30,
    style: "european",
  },
  {
    kind: "call",
    qty: -1,
    strike_mode: "abs",
    strike: 110,
    tenor_days: 30,
    style: "european",
  },
  {
    kind: "put",
    qty: -1,
    strike_mode: "abs",
    strike: 95,
    tenor_days: 30,
    style: "european",
  },
  {
    kind: "put",
    qty: 1,
    strike_mode: "abs",
    strike: 90,
    tenor_days: 30,
    style: "european",
  },
];

function makeMeta(overrides: Partial<MetaResult> = {}): MetaResult {
  return {
    source: "class",
    ticker: "USATECH",
    first_date: "2010-01-01",
    last_date: "2025-06-30",
    underlying_kind: "stock",
    defaults: makeSettings(),
    presets: { short_straddle: shortStraddle, iron_condor: ironCondor },
    default_preset: "short_straddle",
    ...overrides,
  };
}

const emptyBook: Book = { legs: [], as_of: null };

const CHAIN_VIEW: ChainView = {
  tenors: [7, 30, 60, 90], width_usd: null, expiry: null,
  columns: ["last", "chg_pct", "volume", "open_int", "iv", "model", "delta"],
};
const chainLeg = (over: Partial<Leg> = {}): Leg => ({
  kind: "call", qty: 1, strike_mode: "abs", strike: 99.85, tenor_days: 21, style: "auto", exercise_on: null, ...over,
});

beforeEach(() => {
  useOptionsStore.setState({
    meta: null,
    settings: null,
    book: emptyBook,
    greeksView: { greek: "delta", spot_range_pct: 20, later_days: 0, leg_index: 0, scenario_vol_pts: 0 },
    chainView: CHAIN_VIEW,
  });
});

afterEach(() => {
  useOptionsStore.getState().resetToDefaults();
});

describe("optionsStore", () => {
  it("initFromMeta loads default preset legs", () => {
    useOptionsStore.getState().initFromMeta(makeMeta());
    const { book, settings } = useOptionsStore.getState();
    expect(book.legs).toHaveLength(2);
    expect(book.legs).toEqual(shortStraddle);
    expect(book.as_of).toBeNull();
    expect(settings).toEqual(makeSettings());
  });

  it("setSettings updates nested path, keeps untouched groups", () => {
    const meta = makeMeta();
    useOptionsStore.getState().initFromMeta(meta);
    const before = useOptionsStore.getState();

    useOptionsStore.getState().setSettings("rebalance.every_n", 5);

    const after = useOptionsStore.getState();
    expect(after.settings!.rebalance.every_n).toBe(5);
    expect(before.settings!.rebalance.every_n).toBe(1);
    // settings object itself is replaced...
    expect(after.settings).not.toBe(before.settings);
    // ...but untouched top-level groups keep their identity.
    expect(after.settings!.market).toBe(before.settings!.market);
    expect(after.settings!.pricing).toBe(before.settings!.pricing);
    expect(after.settings!.var).toBe(before.settings!.var);
  });

  it("setSettings unknown path throws", () => {
    useOptionsStore.getState().initFromMeta(makeMeta());
    expect(() =>
      useOptionsStore.getState().setSettings("nope.deep", 1),
    ).toThrow("Unknown setting: nope.deep");
  });

  it("applyPreset replaces legs with the named preset", () => {
    useOptionsStore.getState().initFromMeta(makeMeta());
    useOptionsStore.getState().applyPreset("iron_condor");
    const { book } = useOptionsStore.getState();
    expect(book.legs).toHaveLength(4);
    expect(book.legs).toEqual(ironCondor);
  });

  it("applyPreset unknown preset throws", () => {
    useOptionsStore.getState().initFromMeta(makeMeta());
    expect(() => useOptionsStore.getState().applyPreset("nope")).toThrow(
      "Unknown preset: nope",
    );
  });

  it("resetToDefaults restores meta defaults", () => {
    useOptionsStore.getState().initFromMeta(makeMeta());
    useOptionsStore.getState().setSettings("vol.shift_pts", 0.35);
    expect(useOptionsStore.getState().settings!.vol.shift_pts).toBe(0.35);
    useOptionsStore.getState().resetToDefaults();
    expect(useOptionsStore.getState().settings!.vol.shift_pts).toBe(0);
  });

  it("addContract appends a new leg", () => {
    useOptionsStore.getState().addContract(chainLeg());
    expect(useOptionsStore.getState().book.legs).toEqual([chainLeg()]);
  });

  it("addContract adds qty to the same contract", () => {
    useOptionsStore.getState().addContract(chainLeg());
    useOptionsStore.getState().addContract(chainLeg({ qty: 2 }));
    expect(useOptionsStore.getState().book.legs).toEqual([chainLeg({ qty: 3 })]);
  });

  it("addContract does not merge pct and abs legs", () => {
    useOptionsStore.getState().addContract(chainLeg({ strike: 100 }));
    useOptionsStore.getState().addContract(chainLeg({ strike: 100, strike_mode: "pct" }));
    expect(useOptionsStore.getState().book.legs).toEqual([chainLeg({ strike: 100 }), chainLeg({ strike: 100, strike_mode: "pct" })]);
  });

  it("addContract removes the leg at qty 0", () => {
    useOptionsStore.getState().addContract(chainLeg());
    useOptionsStore.getState().addContract(chainLeg({ qty: 3 }));
    useOptionsStore.getState().addContract(chainLeg({ qty: -4 }));
    expect(useOptionsStore.getState().book.legs).toEqual([]);
  });

  it("addContract treats a different style or tenor as a new leg", () => {
    useOptionsStore.getState().addContract(chainLeg());
    useOptionsStore.getState().addContract(chainLeg({ style: "european" }));
    useOptionsStore.getState().addContract(chainLeg({ tenor_days: 63 }));
    expect(useOptionsStore.getState().book.legs).toHaveLength(3);
  });

  it("chainView defaults and setter", () => {
    const st = useOptionsStore.getState();
    expect(st.chainView).toEqual(CHAIN_VIEW);
    st.setChainView({ width_usd: 8, expiry: "2026-12-18" });
    expect(useOptionsStore.getState().chainView).toEqual({ ...CHAIN_VIEW, width_usd: 8, expiry: "2026-12-18" });
  });

  it("a fresh load starts from the chainView defaults, then from what is stored", async () => {
    localStorage.clear();
    vi.resetModules();
    expect((await import("../optionsStore")).useOptionsStore.getState().chainView).toEqual(CHAIN_VIEW);
    localStorage.setItem("options_chain_columns", JSON.stringify(["model", "bogus", "bid"]));
    vi.resetModules();
    const { chainView } = (await import("../optionsStore")).useOptionsStore.getState();
    expect(chainView.columns).toEqual(["model"]); // unknown ids dropped (Bid and Ask are never stored), table order
    localStorage.clear();
  });

  it("greeksView.scenario_vol_pts defaults to 0", () => {
    expect(useOptionsStore.getState().greeksView.scenario_vol_pts).toBe(0);
    useOptionsStore.getState().setGreeksView({ scenario_vol_pts: 5 });
    expect(useOptionsStore.getState().greeksView.scenario_vol_pts).toBe(5);
  });

  it("initFromMeta keeps chain controls and resets chainView.expiry", () => {
    const st = useOptionsStore.getState();
    st.setChainView({ tenors: [14], width_usd: 5, expiry: "2026-12-18" });
    st.initFromMeta(makeMeta());
    const after = useOptionsStore.getState();
    expect(after.chainView).toEqual({ ...CHAIN_VIEW, tenors: [14], width_usd: 5, expiry: null });
  });

  it("store has no activeTab", () => {
    const st = useOptionsStore.getState() as unknown as Record<string, unknown>;
    expect("activeTab" in st).toBe(false);
    expect("setActiveTab" in st).toBe(false);
  });

  describe("pick a contract into a preset (D89)", () => {
    const row = (strike: number) => chainFixture.rows.find((r) => r.strike === strike)!;

    beforeEach(() => {
      useOptionsStore.getState().initFromMeta(makeMeta());
      useOptionsStore.getState().applyPreset("iron_condor");
    });

    it("preset name stays after a pick", () => {
      const st = useOptionsStore.getState();
      expect(st.book.preset).toBe("iron_condor");
      st.setPickTarget(1);
      useOptionsStore.getState().pickContract(row(650), 21);
      const after = useOptionsStore.getState();
      expect(after.book.preset).toBe("iron_condor");
      expect(after.pickTarget).toBeNull();
      useOptionsStore.getState().setLegs(after.book.legs);
      expect(useOptionsStore.getState().book.preset).toBeNull();
    });

    it("pick uses ask for a buy leg and bid for a sell leg", () => {
      const st = useOptionsStore.getState();
      st.setPickTarget(0); // call +1: buy at the ask
      useOptionsStore.getState().pickContract(row(650), 21);
      useOptionsStore.getState().setPickTarget(1); // call -1: sell at the bid
      useOptionsStore.getState().pickContract(row(660), 21);
      const legs = useOptionsStore.getState().book.legs;
      expect(legs[0]).toMatchObject({ kind: "call", qty: 1, strike: 650, tenor_days: 21, entry_price: 20.4, entry_source: "ask" });
      expect(legs[1]).toMatchObject({ kind: "call", qty: -1, strike: 660, tenor_days: 21, entry_price: 14.9, entry_source: "bid" });
      expect(legs[2]).toEqual(ironCondor[2]); // the other legs are untouched
    });

    it("the pick target clears when its leg turns into the underlying", () => {
      useOptionsStore.getState().setPickTarget(1);
      const legs = useOptionsStore.getState().book.legs;
      useOptionsStore.getState().setLegs(legs.map((l, i) => (i === 0 ? { ...l, kind: "underlying" as const } : l)));
      expect(useOptionsStore.getState().pickTarget).toBe(1); // another leg changed: the target stays
      useOptionsStore.getState().setLegs(legs.map((l, i) => (i === 1 ? { ...l, kind: "underlying" as const } : l)));
      expect(useOptionsStore.getState().pickTarget).toBeNull();
    });

    it("the pick target clears when the leg count changes", () => {
      useOptionsStore.getState().setPickTarget(3);
      useOptionsStore.getState().setLegs(ironCondor.slice(0, 3));
      expect(useOptionsStore.getState().pickTarget).toBeNull();
    });
  });
});
