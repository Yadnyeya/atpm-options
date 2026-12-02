import { create } from "zustand";
import type {
  Book,
  ChainRow,
  GreekName,
  Leg,
  MetaResult,
  Settings,
} from "../types/options";

export interface GreeksView {
  greek: GreekName;
  spot_range_pct: number;
  later_days: number;
  leg_index: number;
  scenario_vol_pts: number;
}

export const CHAIN_COLS = [
  "last", "chg", "chg_pct", "volume", "open_int", "iv", "model", "delta", "gamma", "theta", "vega",
] as const;
export type ChainCol = (typeof CHAIN_COLS)[number];
const DEFAULT_COLS: ChainCol[] = ["last", "chg_pct", "volume", "open_int", "iv", "model", "delta"];

export const COLUMNS_KEY = "options_chain_columns";

/** Browser storage that may be missing or blocked: a failed read gives null, a failed write is dropped. */
function stored(key: string, value?: string): string | null {
  try {
    if (value === undefined) return localStorage.getItem(key);
    localStorage.setItem(key, value);
  } catch {
    /* storage blocked */
  }
  return null;
}

function storedColumns(): ChainCol[] {
  try {
    const v = JSON.parse(stored(COLUMNS_KEY) ?? "null");
    if (Array.isArray(v)) return CHAIN_COLS.filter((c) => v.includes(c));
  } catch {
    /* bad JSON: use the defaults */
  }
  return DEFAULT_COLS;
}

export interface ChainView {
  tenors: number[];
  /** The strike range box in $; null until the user types one (the backend picks the range). */
  width_usd: number | null;
  expiry: string | null;
  columns: ChainCol[];
}

export interface OptionsState {
  meta: MetaResult | null;
  settings: Settings | null;
  book: Book;
  /** Index of the leg the next chain Pick fills (D89); null = none. */
  pickTarget: number | null;
  greeksView: GreeksView;
  chainView: ChainView;
  /** True from the start of a ticker load until the page-level /greeks answer for the new ticker (or the failure). */
  tickerLoading: boolean;
  /** Counts `initFromMeta` calls, so a reload that leaves settings and book identical still changes the /greeks query key. */
  metaLoads: number;

  initFromMeta(m: MetaResult): void;
  setSettings(path: string, value: unknown): void;
  /** A leg edit: the book becomes Custom unless `preset` says which preset the legs still are. */
  setLegs(legs: Leg[], preset?: string | null): void;
  setAsOf(d: string | null): void;
  applyPreset(name: string): void;
  resetToDefaults(): void;
  addContract(leg: Leg): void;
  setPickTarget(i: number | null): void;
  /** Fills the pick-target leg from a chain row: strike, tenor and the buy (qty > 0) or sell price. Keeps the preset. */
  pickContract(row: ChainRow, tenorDays: number): void;
  setGreeksView(v: Partial<GreeksView>): void;
  setChainView(v: Partial<ChainView>): void;
  setTickerLoading(v: boolean): void;
}

/** Deep clone a value for immutable updates. */
function clone<T>(v: T): T {
  return structuredClone(v);
}

/**
 * Immutable update of a dotted path (e.g. "rebalance.every_n") within an
 * object. Shallow-clones each level along the path so untouched groups keep
 * their object identity. Throws if any segment is unknown.
 */
function setDotted<T extends object>(root: T, path: string, value: unknown): T {
  const keys = path.split(".");
  const clone1 = { ...root };
  let node: Record<string, unknown> = clone1 as unknown as Record<string, unknown>;
  for (let i = 0; i < keys.length - 1; i++) {
    const k = keys[i];
    if (!(k in node)) throw new Error(`Unknown setting: ${path}`);
    const child = node[k];
    node[k] =
      child && typeof child === "object"
        ? { ...(child as Record<string, unknown>) }
        : child;
    node = node[k] as Record<string, unknown>;
  }
  const last = keys[keys.length - 1];
  if (!(last in node)) throw new Error(`Unknown setting: ${path}`);
  node[last] = value;
  return clone1 as T;
}

export const useOptionsStore = create<OptionsState>()((set) => ({
  meta: null,
  settings: null,
  book: { legs: [], as_of: null, preset: null },
  pickTarget: null,
  greeksView: {
    greek: "delta",
    spot_range_pct: 20,
    later_days: 0,
    leg_index: 0,
    scenario_vol_pts: 0,
  },
  chainView: {
    tenors: [7, 30, 60, 90],
    width_usd: null,
    expiry: null,
    columns: storedColumns(),
  },
  tickerLoading: false,
  metaLoads: 0,

  initFromMeta: (m) =>
    set((s) => ({
      meta: m,
      metaLoads: s.metaLoads + 1,
      settings: clone(m.defaults),
      book: { legs: clone(m.presets[m.default_preset] ?? []), as_of: null, preset: m.default_preset },
      pickTarget: null,
      chainView: { ...s.chainView, expiry: null },
    })),

  setSettings: (path, value) =>
    set((s) => {
      if (!s.settings) throw new Error(`Unknown setting: ${path}`);
      return { settings: setDotted(s.settings, path, value) };
    }),

  setLegs: (legs, preset = null) =>
    set((s) => ({
      book: { ...s.book, legs: clone(legs), preset },
      pickTarget:
        legs.length === s.book.legs.length && s.pickTarget !== null && legs[s.pickTarget]?.kind !== "underlying"
          ? s.pickTarget
          : null,
    })),

  setAsOf: (d) => set((s) => ({ book: { ...s.book, as_of: d } })),

  applyPreset: (name) =>
    set((s) => {
      if (!s.meta) throw new Error(`Unknown preset: ${name}`);
      const legs = s.meta.presets[name];
      if (!legs) throw new Error(`Unknown preset: ${name}`);
      return { book: { ...s.book, legs: clone(legs), preset: name }, pickTarget: null };
    }),

  resetToDefaults: () =>
    set((s) => {
      if (!s.meta) return {};
      return { settings: clone(s.meta.defaults) };
    }),

  addContract: (leg) =>
    set((s) => {
      const same = (l: Leg) =>
        l.kind === leg.kind &&
        l.strike === leg.strike &&
        l.strike_mode === leg.strike_mode &&
        l.tenor_days === leg.tenor_days &&
        l.style === leg.style &&
        (l.entry_price ?? null) === (leg.entry_price ?? null);
      const legs = s.book.legs;
      const i = legs.findIndex(same);
      const keep = { pickTarget: null };
      if (i < 0) return { book: { ...s.book, legs: [...legs, clone(leg)], preset: null }, ...keep };
      const qty = legs[i].qty + leg.qty;
      const next = qty === 0 ? legs.filter((_, k) => k !== i) : legs.map((l, k) => (k === i ? { ...l, qty } : l));
      return { book: { ...s.book, legs: next, preset: null }, ...keep };
    }),

  setPickTarget: (i) => set({ pickTarget: i }),

  pickContract: (row, tenorDays) =>
    set((s) => {
      const i = s.pickTarget;
      const leg = i === null ? undefined : s.book.legs[i];
      if (i === null || !leg || leg.kind === "underlying") return {};
      const q = leg.kind === "call" ? row.call : row.put;
      const buy = leg.qty > 0;
      const filled: Leg = {
        ...leg,
        strike_mode: "abs",
        strike: row.strike,
        tenor_days: tenorDays,
        entry_price: buy ? q.buy_price : q.sell_price,
        entry_source: buy ? q.buy_source : q.sell_source,
      };
      return { book: { ...s.book, legs: s.book.legs.map((l, k) => (k === i ? filled : l)) }, pickTarget: null };
    }),

  setGreeksView: (v) => set((s) => ({ greeksView: { ...s.greeksView, ...v } })),

  setChainView: (v) => {
    if (v.columns) stored(COLUMNS_KEY, JSON.stringify(v.columns));
    set((s) => ({ chainView: { ...s.chainView, ...v } }));
  },

  setTickerLoading: (v) => set({ tickerLoading: v }),
}));
