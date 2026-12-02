/** Ticker search box (02-pages §9.4): type a symbol or a company name, pick a hit, and `onLoad`
 * loads it. The text is local: the loaded ticker comes in as a prop and changes only when a load
 * succeeds. Display only: the hits and their order come from the server. */
import { createContext, useContext, useMemo, useRef, useState } from "react";
import { Autocomplete, Box, Chip, Paper, TextField, Typography, type PaperProps } from "@mui/material";
import { useTickerSearch } from "../../hooks/useOptionsQuery";
import { color } from "../../theme/tokens";
import type { TickerHit } from "../../types/options";

export interface TickerTarget {
  symbol: string;
  source: "class" | "polygon";
}

const RECENT_KEY = "options_recent_tickers";
const RECENT_MAX = 8;
const KIND = { equity: "Stock", etf: "ETF", index: "Index" } as const;

const kindLabel = (h: TickerHit) => (h.source === "class" ? "Class data" : KIND[h.asset_class]);

/** The last loaded hits, newest first. Storage errors and bad content give an empty list. */
function readRecent(): TickerHit[] {
  try {
    const raw = JSON.parse(localStorage.getItem(RECENT_KEY) ?? "[]");
    const ok = (h: TickerHit) => typeof h?.symbol === "string" && (h.source === "class" || h.source === "polygon");
    return Array.isArray(raw) ? raw.filter(ok).slice(0, RECENT_MAX) : [];
  } catch {
    return [];
  }
}

function saveRecent(hit: TickerHit) {
  try {
    const rest = readRecent().filter((h) => h.symbol !== hit.symbol);
    localStorage.setItem(RECENT_KEY, JSON.stringify([hit, ...rest].slice(0, RECENT_MAX)));
  } catch {
    // Recents are a convenience: a blocked or full store is ignored.
  }
}

/** The server's note, shown at the foot of the dropdown. */
const NoteContext = createContext<string | null>(null);

function NotePaper({ children, ...rest }: PaperProps) {
  const note = useContext(NoteContext);
  return (
    <Paper {...rest}>
      {children}
      {note && (
        <Typography
          data-testid="ticker-search-note"
          variant="caption"
          sx={{ display: "block", px: 1.5, py: 1, color: color.text.muted }}
        >
          {note}
        </Typography>
      )}
    </Paper>
  );
}

export default function TickerSearch({
  loaded,
  onLoad,
}: {
  /** `settings.market.ticker`: what the box shows when it is not being typed in. */
  loaded: string;
  /** Resolves true when the load succeeded. */
  onLoad: (target: TickerTarget) => Promise<boolean>;
}) {
  // null: not typed in, the box shows the loaded ticker and asks the server for the empty text.
  const [text, setText] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  // The option the user moved to with the keyboard or the mouse (not the automatic highlight).
  const chosen = useRef<TickerHit | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const typed = (text ?? "").trim();
  const search = useTickerSearch(typed, open);
  const recent = useMemo(() => (open ? readRecent() : []), [open]);
  const hits = search.data?.hits;
  // The options on screen answer the current text: the empty text lists recents at once, any other
  // text waits for its own answer. Only then is an option highlighted or taken by Enter.
  const current = typed === "" || search.answered;

  const options = useMemo(() => {
    if (typed) return hits ?? [];
    const seen = new Set(recent.map((h) => h.symbol));
    return [...recent, ...(search.answered ? (hits ?? []).filter((h) => !seen.has(h.symbol)) : [])];
  }, [typed, hits, recent, search.answered]);
  const recentSymbols = useMemo(() => new Set(recent.map((h) => h.symbol)), [recent]);

  const load = async (target: TickerTarget, hit?: TickerHit) => {
    setText(null);
    chosen.current = null;
    setOpen(false);
    input.current?.blur(); // the next click selects the loaded ticker again
    if ((await onLoad(target)) && hit) saveRecent(hit);
  };

  const onEnter = () => {
    const hit = current ? (chosen.current ?? (typed ? hits?.[0] : undefined)) : undefined;
    if (hit) void load(hit, hit);
    else if (typed) {
      const symbol = typed.toUpperCase();
      void load({ symbol, source: symbol === "USATECH" ? "class" : "polygon" });
    }
  };

  const failed = search.isError && !search.answered;
  return (
    <NoteContext.Provider value={search.data && search.data.status !== "ready" ? search.data.note : null}>
      <Autocomplete<TickerHit>
        data-testid="ticker-search"
        openOnFocus
        forcePopupIcon={false}
        handleHomeEndKeys={false}
        autoHighlight={current && typed !== ""}
        open={open}
        onOpen={() => setOpen(true)}
        onClose={() => setOpen(false)}
        value={null}
        inputValue={text ?? loaded}
        onInputChange={(_e, v, reason) => {
          if (reason !== "input") return;
          setText(v);
          chosen.current = null;
        }}
        onHighlightChange={(_e, option) => {
          chosen.current = option;
        }}
        onChange={(_e, v) => {
          if (v) void load(v, v);
        }}
        options={options}
        filterOptions={(x) => x}
        // A constant groupBy: MUI keeps the last grouped list while the dropdown closes, so switching
        // it on and off would break that list. The empty group has no header.
        groupBy={(h) => (typed ? "" : recentSymbols.has(h.symbol) ? "Recent" : "Most traded")}
        renderGroup={(g) => (
          <li key={g.key}>
            {g.group && (
              <Typography variant="overline" sx={{ display: "block", px: 1.5, color: color.text.muted }}>
                {g.group}
              </Typography>
            )}
            <Box component="ul" sx={{ p: 0 }}>
              {g.children}
            </Box>
          </li>
        )}
        getOptionLabel={(o) => o.display}
        loading={!search.answered && !failed}
        loadingText="Searching…"
        noOptionsText={
          typed
            ? `${failed ? "Search failed" : "No match"}. Press Enter to load ${typed.toUpperCase()}.`
            : "Type a symbol or a company name."
        }
        slots={{ paper: NotePaper }}
        slotProps={{ popper: { placement: "bottom-start", sx: { minWidth: 360 } } }}
        sx={{ width: 240 }}
        renderInput={(params) => (
          <TextField
            {...params}
            inputRef={input}
            hiddenLabel
            size="small"
            variant="filled"
            placeholder="Symbol or name"
            slotProps={{ htmlInput: { ...params.inputProps, "aria-label": "Ticker" } }}
            onBlur={() => {
              setText(null);
              chosen.current = null;
            }}
            onKeyDown={(e) => {
              if (e.key !== "Enter") return;
              // MUI's own Enter would take the typed text or a highlight that may answer an earlier text.
              (e as unknown as { defaultMuiPrevented?: boolean }).defaultMuiPrevented = true;
              onEnter();
            }}
          />
        )}
        renderOption={(props, o) => {
          const { key, ...rest } = props;
          return (
            <Box component="li" key={key} {...rest} data-testid={`ticker-option-${o.symbol}`} sx={{ gap: 1 }}>
              <Typography variant="body2" sx={{ fontWeight: 600, flexShrink: 0 }}>
                {o.display}
              </Typography>
              <Typography variant="caption" noWrap sx={{ flex: "1 1 auto", minWidth: 0, color: color.text.muted }}>
                {o.name}
              </Typography>
              <Chip label={kindLabel(o)} size="small" variant="outlined" sx={{ flexShrink: 0 }} />
            </Box>
          );
        }}
      />
    </NoteContext.Provider>
  );
}
