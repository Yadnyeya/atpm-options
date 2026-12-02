import axios from "axios";
import api from "./api";
import type {
  ChainRequest,
  ChainResult,
  GreeksRequest,
  GreeksResult,
  MetaResult,
  PolygonFetchRequest,
  PolygonFetchResult,
  ReplayResult,
  RunRequest,
  TickerSearchResult,
  VarResult,
} from "../types/options";

const BASE = "/options";

export async function getHealth(): Promise<{ status: string }> {
  const { data } = await api.get<{ status: string }>(`${BASE}/health`);
  return data;
}

export async function getMeta(source: string, ticker: string): Promise<MetaResult> {
  const { data } = await api.get<MetaResult>(`${BASE}/meta`, {
    params: { source, ticker },
  });
  return data;
}

export async function getTickers(q: string, limit = 20): Promise<TickerSearchResult> {
  const { data } = await api.get<TickerSearchResult>(`${BASE}/tickers`, {
    params: { q, limit },
  });
  return data;
}

export async function postGreeks(req: GreeksRequest): Promise<GreeksResult> {
  const { data } = await api.post<GreeksResult>(`${BASE}/greeks`, req);
  return data;
}

export async function postReplay(req: RunRequest): Promise<ReplayResult> {
  const { data } = await api.post<ReplayResult>(`${BASE}/replay`, req);
  return data;
}

export async function postVar(req: RunRequest): Promise<VarResult> {
  const { data } = await api.post<VarResult>(`${BASE}/var`, req);
  return data;
}

export async function postPolygonFetch(
  req: PolygonFetchRequest,
): Promise<PolygonFetchResult> {
  const { data } = await api.post<PolygonFetchResult>(`${BASE}/polygon/fetch`, req);
  return data;
}

export async function postChain(req: ChainRequest): Promise<ChainResult> {
  const { data } = await api.post<ChainResult>(`${BASE}/chain`, req);
  return data;
}

/**
 * Turn an axios error into one display line. A 4xx response with a string
 * `detail` returns it as-is; a 422 with a pydantic `detail` array returns
 * "Invalid input: <loc joined by '.'> <msg>" for the first item; anything
 * else falls back to `err.message` or "Request failed".
 */
export function errorMessage(err: unknown): string {
  if (axios.isAxiosError(err) && err.response) {
    const detail = err.response.data?.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail) && detail.length > 0) {
      const first = detail[0] as { loc?: unknown; msg?: string };
      const loc = Array.isArray(first.loc)
        ? first.loc.join(".")
        : String(first.loc ?? "");
      const msg = typeof first.msg === "string" ? first.msg : "";
      const combined = `${loc}${msg ? ` ${msg}` : ""}`.trim();
      return combined ? `Invalid input: ${combined}` : "Invalid input";
    }
  }
  if (err instanceof Error) return err.message;
  return "Request failed";
}
