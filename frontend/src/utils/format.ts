// Display-only number formatting. Never computes prices, Greeks, P&L or VaR.
// All "—" here is the U+2014 EM DASH.

/** USD: "$1,234" / "-$1,234". null / NaN → "—". */
export function fmtUsd(v: number | null | undefined, digits = 0): string {
  if (v == null || Number.isNaN(v)) return "—";
  const formatted = new Intl.NumberFormat("en-US", {
    minimumIntegerDigits: 1,
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(Math.abs(v));
  // A value that rounds to zero (including -0) shows no sign.
  return v < 0 && Number(formatted.replace(/,/g, "")) !== 0 ? `-${"$"}${formatted}` : `${"$"}${formatted}`;
}

/** Plain number: "1,234.57". null / NaN → "—". */
export function fmtNum(v: number | null | undefined, digits = 2): string {
  if (v == null || Number.isNaN(v)) return "—";
  return new Intl.NumberFormat("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(v);
}

/** Strike level: whole numbers without decimals ("20,000"), others with two ("652.50"). */
export function fmtStrike(v: number | null | undefined): string {
  return fmtNum(v, Number.isInteger(v) ? 0 : 2);
}

/** Input already in percent: 2.5 → "2.50%". null → "—". */
export function fmtPct(v: number | null | undefined, digits = 2): string {
  if (v == null || Number.isNaN(v)) return "—";
  return `${new Intl.NumberFormat("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(v)}%`;
}

/** Decimal input: 0.2 → "20.0%". null → "—". */
export function fmtDecPct(v: number | null | undefined, digits = 1): string {
  if (v == null || Number.isNaN(v)) return "—";
  return `${new Intl.NumberFormat("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(v * 100)}%`;
}

/** Signed number: 9.69 → "+9.69", -1.2 → "-1.20", 0 → "0.00". null / NaN → "—". */
export function fmtSigned(v: number | null | undefined, digits = 2): string {
  if (v == null || Number.isNaN(v)) return "—";
  return `${v > 0 ? "+" : ""}${fmtNum(v, digits)}`;
}

/** Clock time in the viewer's zone: "2:32:05 PM". null → "—". */
export function fmtTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", second: "2-digit" });
}

/** Market time in New York: "Nov 27, 4:00 PM". null → "—". */
export function fmtMarketTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("en-US", {
    month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZone: "America/New_York",
  });
}

/** Calendar date "2026-12-24" → "Dec 24, 2026" (or "Dec 24" without the year). */
export function fmtDate(iso: string, year = true): string {
  return new Date(`${iso}T00:00:00`).toLocaleDateString("en-US", {
    month: "short", day: "numeric", ...(year ? { year: "numeric" } : {}),
  });
}
