import { useCallback, useEffect, useRef, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useOptionsStore } from "../stores/optionsStore";
import * as service from "../services/optionsService";
import type {
  Book,
  ChainRequest,
  GreeksRequest,
  RunRequest,
} from "../types/options";

/** Debounce a value: the returned value only changes after `ms` of quiet. Callers build a
 * fresh object every render, so "quiet" means the content did not change (compared by its
 * JSON), not that the reference is the same. */
export function useDebounced<T>(value: T, ms = 300): T {
  const [debounced, setDebounced] = useState(value);
  const key = JSON.stringify(value);
  useEffect(() => {
    const handle = setTimeout(() => setDebounced(value), ms);
    return () => clearTimeout(handle);
    // `key` stands for `value`: a new object with the same content must not restart the timer.
  }, [key, ms]);
  return debounced;
}

const DEFAULT_MS = 300;

/** Greeks curve query. Runs once `settings` load and stays fresh as they change.
 * `book` defaults to the store book (the Pricing page passes a one-leg book, so it
 * always asks for leg 0, never a leg index picked on another page). */
export function useGreeks(book?: Book) {
  const settings = useOptionsStore((s) => s.settings);
  const storeBook = useOptionsStore((s) => s.book);
  const greeksView = useOptionsStore((s) => s.greeksView);
  const metaLoads = useOptionsStore((s) => s.metaLoads);
  // `metaLoads` rides in the key (debounced with the settings it belongs to) so every ticker load asks again.
  const debounced = useDebounced(
    { settings, book: book ?? storeBook, ...greeksView, leg_index: book ? 0 : greeksView.leg_index, metaLoads },
    DEFAULT_MS,
  );
  return useQuery({
    queryKey: ["greeks", debounced],
    queryFn: () => {
      const { metaLoads: _, ...req } = debounced;
      return service.postGreeks(req as GreeksRequest);
    },
    enabled: debounced.settings !== null,
    placeholderData: keepPreviousData,
  });
}

/** Delta-hedge replay. Only runs while `enabled`, after `settings` load and once the user picks a start date (D100). */
export function useReplay(enabled: boolean) {
  const settings = useOptionsStore((s) => s.settings);
  const book = useOptionsStore((s) => s.book);
  const debounced = useDebounced({ settings, book }, DEFAULT_MS);
  return useQuery({
    queryKey: ["replay", debounced],
    queryFn: () =>
      service.postReplay({
        settings: debounced.settings,
        book: debounced.book,
      } as RunRequest),
    enabled: enabled && debounced.settings?.replay.start != null,
    placeholderData: keepPreviousData,
  });
}

/** VaR: the historical and delta-normal methods (the backend names the second "parametric") at 95% and 99%;
 * every other VaR setting keeps its backend default. Only runs while `enabled` and after `settings` load. */
export function useVar(enabled: boolean) {
  const settings = useOptionsStore((s) => s.settings);
  const book = useOptionsStore((s) => s.book);
  const debounced = useDebounced({ settings, book }, DEFAULT_MS);
  return useQuery({
    queryKey: ["var", debounced],
    queryFn: () =>
      service.postVar({
        settings: debounced.settings && {
          ...debounced.settings,
          var: { ...debounced.settings.var, methods: ["historical", "parametric"], levels: [0.95, 0.99] },
        },
        book: debounced.book,
      } as RunRequest),
    enabled: enabled && debounced.settings !== null,
    placeholderData: keepPreviousData,
  });
}

/** Option chain for the picked expiry and the chain controls (02-pages §10.3). Runs after `settings` load.
 * Asks again every `refresh_seconds` while the browser tab is visible; `refresh()` asks once with
 * `refresh: true` (the flag is not part of the query key). */
export function useChain() {
  const settings = useOptionsStore((s) => s.settings);
  const asOf = useOptionsStore((s) => s.book.as_of);
  const { expiry, tenors, width_usd } = useOptionsStore((s) => s.chainView);
  const debounced = useDebounced(
    { settings, asOf, expiry, tenors, width_usd: width_usd ?? undefined },
    DEFAULT_MS,
  );
  const force = useRef(false);
  const query = useQuery({
    queryKey: ["chain", debounced],
    queryFn: () => {
      const { settings: st, asOf: as_of, ...rest } = debounced;
      const refresh = force.current;
      force.current = false;
      return service.postChain({ settings: st, as_of, ...rest, ...(refresh ? { refresh } : {}) } as ChainRequest);
    },
    enabled: debounced.settings !== null,
    placeholderData: keepPreviousData,
    refetchInterval: (q) => (q.state.data?.refresh_seconds ?? 0) * 1000 || false,
    refetchIntervalInBackground: false,
  });
  const { refetch } = query;
  const refresh = useCallback(() => {
    force.current = true;
    return refetch();
  }, [refetch]);
  return { ...query, refresh };
}

/** Ticker search (02-pages §9.4): the server's hits for `text`, asked 150 ms after the last keystroke
 * and only while `enabled` (the dropdown is open). `answered` is true only when `data` answers the
 * current text, not an earlier one kept on screen while the new answer is out. */
export function useTickerSearch(text: string, enabled = true) {
  const q = useDebounced(text, 150);
  const res = useQuery({
    queryKey: ["tickers", q],
    queryFn: () => service.getTickers(q, 20),
    enabled,
    placeholderData: keepPreviousData,
  });
  return { ...res, answered: q === text && res.data !== undefined && !res.isPlaceholderData };
}
