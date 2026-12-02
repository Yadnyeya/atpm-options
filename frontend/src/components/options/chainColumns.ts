/** Chain columns (02-pages §10.3): label, hover text, the response field behind it and its format. */
import type { ChainCol } from "../../stores/optionsStore";
import { fmtDecPct, fmtNum, fmtSigned } from "../../utils/format";
import type { ChainQuote, ChainRow } from "../../types/options";

export interface ColDef {
  label: string;
  hint: string;
  value: (q: ChainQuote) => number | null;
  fmt: (v: number | null) => string;
  /** Drawn in the profit / loss colour. */
  signed?: boolean;
}

const n2 = (v: number | null) => fmtNum(v, 2);
const CHANGE = "Change from the previous close.";

/** A column the grid can draw: the picker's columns plus Bid and Ask, which are always drawn. */
export type DrawnCol = ChainCol | "bid" | "ask";

export const COLS: Record<DrawnCol, ColDef> = {
  last: { label: "Last", hint: "Price of the most recent trade.", value: (q) => q.market, fmt: n2 },
  chg: { label: "Chg", hint: CHANGE, value: (q) => q.change, fmt: (v) => fmtSigned(v, 2), signed: true },
  chg_pct: {
    label: "Chg %", hint: CHANGE, value: (q) => q.change_pct, signed: true,
    fmt: (v) => (v == null ? "—" : `${fmtSigned(v, 2)}%`),
  },
  bid: {
    label: "Bid", hint: "Highest price a buyer is offering now. You sell at the bid.", value: (q) => q.bid, fmt: n2,
  },
  ask: {
    label: "Ask", hint: "Lowest price a seller is asking now. You buy at the ask.", value: (q) => q.ask, fmt: n2,
  },
  volume: { label: "Volume", hint: "Contracts traded today.", value: (q) => q.volume, fmt: (v) => fmtNum(v, 0) },
  open_int: {
    label: "Open int", hint: "Contracts still open (not closed or exercised).", value: (q) => q.open_interest,
    fmt: (v) => fmtNum(v, 0),
  },
  iv: {
    label: "IV", value: (q) => q.iv, fmt: (v) => fmtDecPct(v),
    hint: "Implied volatility: the yearly volatility that makes the pricing model match this option's market price. High IV means the market expects big moves and the option is expensive.",
  },
  model: {
    label: "Model", value: (q) => q.model, fmt: n2,
    hint: "The lab's own fair value from the pricing model, using the vol in the top bar. Above the ask, the option looks cheap under your vol; below the bid, expensive.",
  },
  delta: { label: "Delta", hint: "Change in the option price for a $1 move in the stock.", value: (q) => q.delta, fmt: n2 },
  gamma: { label: "Gamma", hint: "Change in delta for a $1 move in the stock.", value: (q) => q.gamma, fmt: (v) => fmtNum(v, 4) },
  theta: { label: "Theta", hint: "Value lost per calendar day.", value: (q) => q.theta, fmt: n2 },
  vega: { label: "Vega", hint: "Change in price for a 1-point move in volatility.", value: (q) => q.vega, fmt: n2 },
};

/** True when some row has a value for the column on either side (a column with none is not drawn). */
export const hasData = (rows: ChainRow[], id: ChainCol): boolean =>
  rows.some((r) => COLS[id].value(r.call) != null || COLS[id].value(r.put) != null);
