/** App frame and route tree (02-pages §1). The frame loads `/meta` once, runs the
 * page-level `/greeks` query and hands its result to the pages that show it
 * through the outlet context. */
import { useEffect, useRef, type ComponentType } from "react";
import { Alert, Box, Typography } from "@mui/material";
import { useQuery } from "@tanstack/react-query";
import { Navigate, Outlet, useOutletContext, type RouteObject } from "react-router-dom";
import { useOptionsStore } from "../../stores/optionsStore";
import { getMeta, errorMessage } from "../../services/optionsService";
import { useGreeks } from "../../hooks/useOptionsQuery";
import { color, FONT_MONO } from "../../theme/tokens";
import type { GreeksResult, MetaResult } from "../../types/options";
import MarketPage from "../../pages/options/MarketPage";
import StrategyPage from "../../pages/options/StrategyPage";
import RiskPage from "../../pages/options/RiskPage";
import StepNav from "./StepNav";
import MarketBar from "./MarketBar";

interface PageGreeks { data?: GreeksResult; isLoading: boolean; error: unknown }

export default function AppShell() {
  const meta = useQuery({
    queryKey: ["meta", "class", "USATECH"],
    queryFn: () => getMeta("class", "USATECH"),
  });
  const stored = useOptionsStore((s) => s.meta);
  const loaded = useOptionsStore((s) => s.settings !== null);
  const initFromMeta = useOptionsStore((s) => s.initFromMeta);

  useEffect(() => {
    if (meta.data && stored === null) initFromMeta(meta.data);
  }, [meta.data, stored, initFromMeta]);

  return (
    <Box component="main" sx={{ bgcolor: color.bg.base, fontFamily: FONT_MONO, minHeight: "100vh", p: 0 }}>
      <StepNav />
      {meta.isError ? (
        <Box sx={{ p: 2 }}>
          <Alert severity="error">Could not load market data: {errorMessage(meta.error)}</Alert>
        </Box>
      ) : loaded ? (
        <LoadedFrame />
      ) : (
        <Typography sx={{ color: color.text.secondary, p: 2 }}>Loading market data…</Typography>
      )}
    </Box>
  );
}

/** Market bar, page-level `/greeks` query and the page. Mounted only once the settings
 * exist, so the query's debounce starts from real settings and the first request is not
 * delayed. */
function LoadedFrame() {
  const greeks = useGreeks();
  const tickerLoading = useOptionsStore((s) => s.tickerLoading);
  const setTickerLoading = useOptionsStore((s) => s.setTickerLoading);
  const meta = useOptionsStore((s) => s.meta);
  // A ticker load ends when /greeks answers (data or error) after the load's new meta arrived: an answer
  // from before that belongs to the old ticker. `seen` holds the meta and answer time at the load's start.
  const answeredAt = Math.max(greeks.dataUpdatedAt, greeks.errorUpdatedAt);
  const seen = useRef<{ meta: MetaResult | null; at: number; arrived: boolean } | null>(null);
  useEffect(() => {
    if (!tickerLoading) {
      seen.current = null;
      return;
    }
    const s = (seen.current ??= { meta, at: answeredAt, arrived: false });
    if (!s.arrived) {
      if (meta !== s.meta) Object.assign(s, { arrived: true, at: answeredAt });
    } else if (answeredAt > s.at) setTickerLoading(false);
  }, [tickerLoading, meta, answeredAt, setTickerLoading]);
  // /greeks keeps the previous answer while a new book is debounced and in flight. Pages index it by leg, so an answer
  // for another leg count is not handed on (a bought leg would show an empty Strike $ and no chip until it lands).
  const legCount = useOptionsStore((s) => s.book.legs.length);
  const current = greeks.data?.legs.length === legCount ? greeks.data : undefined;
  const context: PageGreeks = {
    data: current,
    isLoading: greeks.isLoading || (!!greeks.data && !current),
    error: greeks.error,
  };
  return (
    <>
      <MarketBar greeks={greeks.data} />
      <Box sx={{ p: 2, minWidth: 0 }}>
        <Outlet context={context} />
      </Box>
    </>
  );
}

/** Renders a page that takes the page-level greeks result as props. */
function WithGreeks({ page: Page }: { page: ComponentType<PageGreeks> }) {
  return <Page {...useOutletContext<PageGreeks>()} />;
}

export const appRoutes: RouteObject[] = [
  {
    element: <AppShell />,
    children: [
      { index: true, element: <Navigate to="/market" replace /> },
      { path: "market", element: <MarketPage /> },
      { path: "strategy", element: <WithGreeks page={StrategyPage} /> },
      { path: "risk", element: <WithGreeks page={RiskPage} /> },
      { path: "risk/*", element: <Navigate to="/risk" replace /> },
      { path: "*", element: <Navigate to="/market" replace /> },
    ],
  },
];
