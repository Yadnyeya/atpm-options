/** The chain grid (02-pages §10.3): calls | strike | puts, the same columns on both sides, in-the-money edges, sticky header. */
import { useEffect, useRef } from "react";
import { Box, Button, Table, TableBody, TableCell, TableHead, TableRow, Tooltip } from "@mui/material";
import { useOptionsStore } from "../../stores/optionsStore";
import { fmtStrike } from "../../utils/format";
import { alpha, color, pnlColor } from "../../theme/tokens";
import type { ChainResult, ChainRow } from "../../types/options";
import { COLS, type DrawnCol } from "./chainColumns";

export type Side = "C" | "P";

const HEAD_H = 24;
const cell = {
  px: 0.5, py: 0.25, fontSize: 12, whiteSpace: "nowrap", fontVariantNumeric: "tabular-nums", lineHeight: 1.4,
} as const;
const EDGE = 2;

function Head({ id }: { id: DrawnCol }) {
  const { label, hint } = COLS[id];
  return (
    <Tooltip title={hint} describeChild placement="top">
      <TableCell
        component="th"
        data-col={id}
        align="right"
        sx={{ top: HEAD_H, color: color.text.secondary, fontWeight: 600, cursor: "help" }}
      >
        {label}
      </TableCell>
    </Tooltip>
  );
}

interface TableProps {
  data: ChainResult;
  /** Columns drawn left to right on both sides. */
  cols: DrawnCol[];
  /** Given on the Strategy page only: draws the Buy / Sell cell on each side. */
  onAdd?: (row: ChainRow, side: Side, qty: number) => void;
  /** Strategy page, a leg is the pick target (D89): that side shows one Pick button per row, the other side's Buy / Sell are disabled. */
  pick?: { side: Side; onPick: (row: ChainRow) => void } | null;
  /** Full mode: as tall as the window allows. Compact mode: at most 420 px. Rows scroll under the sticky header. */
  scroll: boolean;
  /** False while the rows on screen are the previous answer, kept until the new one arrives. */
  settled?: boolean;
}

export default function ChainTable({ data, cols, onAdd, pick, scroll, settled = true }: TableProps) {
  const box = useRef<HTMLDivElement>(null);
  const centred = useRef<string | null>(null);
  const ticker = useOptionsStore((s) => s.settings?.market.ticker);
  const key = `${ticker}|${data.expiry}`;
  // Scroll the ATM row to the middle of this box (never the window) the first time a ticker / expiry shows rows.
  useEffect(() => {
    const el = box.current;
    const atm = el?.querySelector<HTMLElement>('[data-atm="true"]');
    if (!settled || !el || !atm || centred.current === key) return;
    centred.current = key;
    const b = el.getBoundingClientRect();
    const a = atm.getBoundingClientRect();
    el.scrollTop += a.top - b.top - (el.clientHeight - a.height) / 2;
  }, [key, settled, data.rows]);

  const add = onAdd ? 1 : 0;
  const side = (row: ChainRow, s: Side) => {
    const q = s === "C" ? row.call : row.put;
    const kind = s === "C" ? "call" : "put";
    const bg = q.itm ? alpha(color.brand.teal, 0.08) : undefined;
    const buttons = onAdd && (
      <TableCell
        key="add"
        data-itm={String(q.itm)}
        sx={{ ...cell, bgcolor: bg, boxShadow: q.itm ? `inset ${s === "C" ? "" : "-"}${EDGE}px 0 0 ${color.brand.teal}` : undefined }}
      >
        {pick?.side === s ? (
          <Button
            size="small"
            variant="contained"
            aria-label={`Pick ${row.strike} ${kind}`}
            onClick={() => pick.onPick(row)}
            sx={{ minWidth: 20, px: 0.5, py: 0, fontSize: 11 }}
          >
            Pick
          </Button>
        ) : (
          ([["B", "Buy", 1], ["S", "Sell", -1]] as const).map(([txt, verb, qty]) => (
            <Button
              key={txt}
              size="small"
              variant="outlined"
              disabled={!!pick}
              aria-label={`${verb} ${row.strike} ${kind}`}
              onClick={() => onAdd(row, s, qty)}
              sx={{ minWidth: 20, px: 0.25, py: 0, mr: 0.25, fontSize: 11 }}
            >
              {txt}
            </Button>
          ))
        )}
      </TableCell>
    );
    const values = cols.map((id) => {
      const def = COLS[id];
      const v = def.value(q);
      return (
        <TableCell
          key={id}
          align="right"
          data-col={id}
          data-side={s}
          data-itm={String(q.itm)}
          data-testid={id === cols[0] ? `chain-cell-${s}-${row.strike}` : undefined}
          sx={{ ...cell, bgcolor: bg, color: def.signed && v != null ? pnlColor(v) : undefined }}
        >
          {def.fmt(v)}
        </TableCell>
      );
    });
    return s === "C" ? [buttons, ...values] : [...values, buttons];
  };

  return (
    <Box
      ref={box}
      data-testid="chain-scroll"
      sx={{ overflow: "auto", maxHeight: scroll ? "calc(100vh - 340px)" : 420, minHeight: scroll ? 240 : undefined }}
    >
      <Table size="small" stickyHeader sx={{ "& th": { ...cell, bgcolor: color.bg.surface, whiteSpace: "nowrap" } }}>
        <TableHead>
          <TableRow sx={{ height: HEAD_H }}>
            <TableCell colSpan={cols.length + add} align="center" sx={{ py: 0, top: 0 }}>CALLS</TableCell>
            <TableCell align="center" sx={{ py: 0, top: 0 }}>STRIKE</TableCell>
            <TableCell colSpan={cols.length + add} align="center" sx={{ py: 0, top: 0 }}>PUTS</TableCell>
          </TableRow>
          <TableRow>
            {onAdd && <TableCell aria-label="Add" sx={{ top: HEAD_H }} />}
            {cols.map((id) => <Head key={`c${id}`} id={id} />)}
            <TableCell sx={{ top: HEAD_H }} />
            {cols.map((id) => <Head key={`p${id}`} id={id} />)}
            {onAdd && <TableCell aria-label="Add" sx={{ top: HEAD_H }} />}
          </TableRow>
        </TableHead>
        <TableBody>
          {data.rows.map((row) => (
            <TableRow
              key={row.strike}
              hover
              data-testid={`chain-row-${row.strike}`}
              data-atm={row.atm ? "true" : undefined}
              sx={row.atm ? { outline: `1px solid ${color.border.focus}`, outlineOffset: -1 } : undefined}
            >
              {side(row, "C")}
              <TableCell
                align="center"
                sx={{
                  ...cell, fontWeight: 600, lineHeight: 1.25,
                  borderLeft: `1px solid ${color.border.default}`, borderRight: `1px solid ${color.border.default}`,
                }}
              >
                {fmtStrike(row.strike)}
              </TableCell>
              {side(row, "P")}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </Box>
  );
}
