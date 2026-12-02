/**
 * Options chain (02-pages §10.3). "full" is the Yahoo-style page body (quote header, filter row, grid, selection,
 * notes); "compact" is the add-only grid of the Strategy page. Display only: the backend prices every row.
 */
import { useState, type ReactNode } from "react";
import type { UseQueryResult } from "@tanstack/react-query";
import { Alert, Box, Button, Typography } from "@mui/material";
import { useChain } from "../../hooks/useOptionsQuery";
import { useOptionsStore } from "../../stores/optionsStore";
import { errorMessage } from "../../services/optionsService";
import { fmtNum, fmtStrike } from "../../utils/format";
import { color } from "../../theme/tokens";
import type { ChainResult, ChainRow, Leg } from "../../types/options";
import { ChartEmpty } from "../charts/chartKit";
import { hasData, type DrawnCol } from "./chainColumns";
import ChainHeader from "./ChainHeader";
import ChainTable, { type Side } from "./ChainTable";
import ChainToolbar, { ExpiryPicker } from "./ChainToolbar";

export interface ChainPanelProps { mode?: "full" | "compact" }

/** Compact mode: these columns only, in this order, with Bid and Ask after Last. */
const COMPACT_COLS = ["last", "model"] as const;

/** The one-leg contract a chain row stands for: always the listed $ strike (D85). */
function legOf(row: ChainRow, side: Side, qty: number, tenorDays: number): Leg {
  const q = side === "C" ? row.call : row.put;
  return {
    kind: side === "C" ? "call" : "put",
    qty,
    strike_mode: "abs",
    strike: row.strike,
    tenor_days: tenorDays,
    style: "european",
    exercise_on: null,
    entry_price: qty > 0 ? q.buy_price : q.sell_price,
    entry_source: qty > 0 ? q.buy_source : q.sell_source,
  };
}

/** Error alert, "Calculating…" while nothing has loaded, else the children. */
export function Gate<T>({
  q,
  children,
}: {
  q: Pick<UseQueryResult<T>, "data" | "error" | "isLoading">;
  children: (data: T) => ReactNode;
}) {
  if (q.error) return <Alert severity="error">{errorMessage(q.error)}</Alert>;
  if (!q.data) return <ChartEmpty>Calculating…</ChartEmpty>;
  return <>{children(q.data)}</>;
}

function ChainBody({ data, mode, refresh, settled }: { data: ChainResult; mode: "full" | "compact"; refresh: () => void; settled: boolean }) {
  const ticker = useOptionsStore((s) => s.settings?.market.ticker);
  const { columns } = useOptionsStore((s) => s.chainView);
  const { addContract, pickContract } = useOptionsStore.getState();
  const pickTarget = useOptionsStore((s) => s.pickTarget);
  const targetKind = useOptionsStore((s) => (s.pickTarget === null ? undefined : s.book.legs[s.pickTarget]?.kind));
  const [added, setAdded] = useState("");
  const full = mode === "full";
  const picked = (full ? columns : [...COMPACT_COLS]).filter((id) => hasData(data.rows, id));
  // Bid and Ask are always drawn, right after Last (first when Last is not shown).
  const at = picked[0] === "last" ? 1 : 0;
  const cols: DrawnCol[] = [...picked.slice(0, at), "bid", "ask", ...picked.slice(at)];

  const add = (row: ChainRow, side: Side, qty: number) => {
    addContract(legOf(row, side, qty, data.tenor_days));
    const n = useOptionsStore.getState().book.legs.length;
    const kind = side === "C" ? "call" : "put";
    setAdded(
      `${qty > 0 ? "Bought" : "Sold"} 1 × ${row.strike} ${kind}. Strategy has ${n} ${n === 1 ? "leg" : "legs"}.`,
    );
  };

  // Pick mode is the Strategy chain only (D83, D89).
  const pick =
    !full && pickTarget !== null && (targetKind === "call" || targetKind === "put")
      ? { side: targetKind === "call" ? ("C" as const) : ("P" as const), onPick }
      : null;

  function onPick(row: ChainRow) {
    const i = pickTarget!;
    pickContract(row, data.tenor_days);
    const leg = useOptionsStore.getState().book.legs[i];
    setAdded(
      `Leg ${i + 1} is now ${leg.qty > 0 ? "Buy" : "Sell"} ${Math.abs(leg.qty)} × ${fmtStrike(leg.strike)} ${leg.kind} at ` +
        `${fmtNum(leg.entry_price, 2)} (${leg.entry_source}).`,
    );
  }

  return (
    <Box>
      {full ? (
        <>
          <ChainHeader data={data} ticker={ticker} />
          <ChainToolbar data={data} onRefresh={refresh} />
        </>
      ) : (
        <Box sx={{ mb: 1 }}><ExpiryPicker data={data} /></Box>
      )}

      <Box
        id="chain-compact"
        sx={{
          // 5-digit USATECH strikes (near 27,500) + thousands premiums overflow the grid.
          // ChainTable owns the cell styles (frozen), so tighten th/td from here: a scoped id
          // selector (specificity 1,0,1,0) beats MUI's injected cell classes (0,2,0,0) that a
          // plain `& th` descendant rule ties and loses on document order.
        }}
      >
        <style data-chain-compact>{`
          #chain-compact th,
          #chain-compact td {
            font-size: 11px;
            padding: 2px 4px;
          }
        `}</style>
        <ChainTable data={data} cols={cols} onAdd={full ? undefined : add} pick={pick} scroll={full} settled={settled} />
      </Box>

      {!full && (
        <Typography variant="caption" aria-live="polite" data-testid="chain-added" sx={{ display: "block", mt: 1, minHeight: 18 }}>
          {added}
        </Typography>
      )}

      {(data.note || data.provider_note || data.warnings.length > 0) && (
        <Box data-testid="chain-note" sx={{ mt: 1 }}>
          {[data.note, data.provider_note].map(
            (t) => t && <Typography key={t} variant="caption" sx={{ display: "block", color: color.text.muted }}>{t}</Typography>,
          )}
          {data.warnings.map((w, i) => (
            <Alert key={i} severity="warning">{w}</Alert>
          ))}
        </Box>
      )}
    </Box>
  );
}

export default function ChainPanel({ mode = "full" }: ChainPanelProps) {
  const chain = useChain();
  return <Gate q={chain}>{(data) => <ChainBody data={data} mode={mode} refresh={chain.refresh} settled={!chain.isPlaceholderData} />}</Gate>;
}
