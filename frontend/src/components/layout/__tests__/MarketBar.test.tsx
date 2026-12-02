import { act, fireEvent, render as rtlRender, screen, waitFor, type RenderOptions } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement, ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../../../services/optionsService", () => ({
  postPolygonFetch: vi.fn(),
  getMeta: vi.fn(),
  errorMessage: (e: unknown) => (e as Error).message,
}));

import MarketBar from "../MarketBar";
import { useOptionsStore } from "../../../stores/optionsStore";
import { greeksFixture, metaFixture, metaPolygonFixture, polygonFetchFixture } from "../../../test/fixtures";
import { getMeta, postPolygonFetch } from "../../../services/optionsService";

const VXN_WARNING = "VXN is the Nasdaq-100 implied vol, not AAPL's. Use realized or EWMA for this ticker.";
// The ticker search box inside the bar uses react-query.
const client = new QueryClient();
const Providers = ({ children }: { children: ReactNode }) => (
  <QueryClientProvider client={client}>{children}</QueryClientProvider>
);
const render = (ui: ReactElement, options?: RenderOptions) => rtlRender(ui, { wrapper: Providers, ...options });
const tickerInput = () => document.querySelector('[data-testid="market-bar"] [data-setting="market.ticker"] input') as HTMLInputElement;

beforeEach(() => {
  vi.clearAllMocks();
  useOptionsStore.getState().initFromMeta(metaFixture);
  useOptionsStore.getState().setTickerLoading(false);
});

describe("MarketBar", () => {
  it("ticker box with Refresh and no Load", () => {
    render(<MarketBar greeks={greeksFixture} />);
    expect(tickerInput()).not.toBeNull();
    expect(screen.queryByRole("button", { name: /^load$/i })).toBeNull();
    expect(screen.getByRole("button", { name: /refresh/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /market inputs/i })).toBeInTheDocument();
  });

  it("Refresh of a polygon ticker fetches polygon again", async () => {
    vi.mocked(postPolygonFetch).mockResolvedValue(polygonFetchFixture);
    vi.mocked(getMeta).mockImplementation((source: string) =>
      Promise.resolve(source === "class" ? metaFixture : metaPolygonFixture),
    );
    act(() => {
      useOptionsStore.getState().setSettings("market.source", "polygon");
      useOptionsStore.getState().setSettings("market.ticker", "QQQ");
    });
    render(<MarketBar greeks={greeksFixture} />);
    fireEvent.click(screen.getByRole("button", { name: /refresh/i }));
    await waitFor(() => expect(postPolygonFetch).toHaveBeenCalledWith({ ticker: "QQQ", refresh: true }));
    expect(getMeta).toHaveBeenCalledWith("polygon", "QQQ");
    await waitFor(() => expect(screen.getByTestId("polygon-status").textContent?.trim()).toBe(""));
    expect(useOptionsStore.getState().settings!.market.source).toBe("polygon");
  });

  it("Refresh of USATECH reloads the class meta without a polygon fetch", async () => {
    vi.mocked(getMeta).mockResolvedValue(metaFixture);
    render(<MarketBar greeks={greeksFixture} />);
    fireEvent.click(screen.getByRole("button", { name: /refresh/i }));
    await waitFor(() => expect(getMeta).toHaveBeenCalledWith("class", "USATECH"));
    expect(postPolygonFetch).not.toHaveBeenCalled();
    expect(useOptionsStore.getState().settings!.market.source).toBe("class");
  });

  it("ticker load error shows the message in the status line", async () => {
    vi.mocked(postPolygonFetch).mockRejectedValue(new Error("Your Polygon plan does not cover ZZZ (403)"));
    act(() => {
      useOptionsStore.getState().setSettings("market.source", "polygon");
      useOptionsStore.getState().setSettings("market.ticker", "ZZZ");
    });
    render(<MarketBar greeks={greeksFixture} />);
    fireEvent.click(screen.getByRole("button", { name: /refresh/i }));
    await waitFor(() =>
      expect(screen.getByTestId("polygon-status").textContent).toContain("Your Polygon plan does not cover ZZZ (403)"),
    );
  });

  it("VXN warning only when the ticker's meta says VXN does not apply", () => {
    act(() => {
      useOptionsStore.getState().initFromMeta({ ...metaFixture, vxn_applies: false });
      useOptionsStore.getState().setSettings("market.ticker", "AAPL");
    });
    const { unmount } = render(<MarketBar greeks={greeksFixture} />);
    expect(screen.getByText(VXN_WARNING)).toBeInTheDocument();
    unmount();
    act(() => useOptionsStore.getState().initFromMeta(metaPolygonFixture));
    render(<MarketBar greeks={greeksFixture} />);
    expect(screen.queryByText(VXN_WARNING)).toBeNull();
  });

  it("data-stale follows tickerLoading and dims the readouts", () => {
    render(<MarketBar greeks={greeksFixture} />);
    const bar = screen.getByTestId("market-bar");
    expect(bar).toHaveAttribute("data-stale", "false");
    for (const id of ["spot", "vol", "rate", "q"]) expect(screen.getByTestId(`readout-${id}`)).toHaveStyle({ opacity: "1" });

    act(() => useOptionsStore.getState().setTickerLoading(true));
    expect(bar).toHaveAttribute("data-stale", "true");
    for (const id of ["spot", "vol", "rate", "q"]) expect(screen.getByTestId(`readout-${id}`)).toHaveStyle({ opacity: "0.4" });

    act(() => useOptionsStore.getState().setTickerLoading(false));
    expect(bar).toHaveAttribute("data-stale", "false");
    expect(screen.getByTestId("readout-spot")).toHaveStyle({ opacity: "1" });
  });

  it("no date input in the bar", () => {
    render(<MarketBar greeks={greeksFixture} />);
    expect(document.querySelector('[data-testid="market-bar"] input[type="date"]')).toBeNull();
    expect(screen.queryByLabelText("as of")).toBeNull();
  });

  it("as-of tag shows only for a past date and clears it", () => {
    render(<MarketBar greeks={greeksFixture} />);
    expect(screen.queryByTestId("asof-tag")).toBeNull();
    act(() => useOptionsStore.getState().setAsOf("2024-03-15"));
    expect(screen.getByTestId("asof-tag")).toHaveTextContent("As of 2024-03-15");
    fireEvent.click(screen.getByRole("button", { name: "Back to latest" }));
    expect(useOptionsStore.getState().book.as_of).toBeNull();
    expect(screen.queryByTestId("asof-tag")).toBeNull();
  });

  it("readouts show spot, vol with source, rate, dividend", () => {
    const { rerender } = render(<MarketBar greeks={greeksFixture} />);
    expect(screen.getByTestId("readout-spot")).toHaveTextContent(/^Spot [\d,]+\.\d{2}$/);
    expect(screen.getByTestId("readout-vol")).toHaveTextContent("Vol 19.6% (VXN)");
    expect(screen.getByTestId("readout-rate")).toHaveTextContent("Rate 4.41%");
    expect(screen.getByTestId("readout-q")).toHaveTextContent("Dividend 0.70%");

    act(() => useOptionsStore.getState().setSettings("vol.source", "ewma"));
    expect(screen.getByTestId("readout-vol")).toHaveTextContent("Vol 19.6% (EWMA)");
    act(() => useOptionsStore.getState().setSettings("vol.source", "realized"));
    expect(screen.getByTestId("readout-vol")).toHaveTextContent("(Realized)");
    act(() => useOptionsStore.getState().setSettings("vol.source", "manual"));
    expect(screen.getByTestId("readout-vol")).toHaveTextContent("(Manual)");

    rerender(<MarketBar />);
    for (const id of ["spot", "vol", "rate", "q"]) {
      expect(screen.getByTestId(`readout-${id}`).textContent).toContain("—");
    }
  });

  it("market bar labels the implied source", () => {
    render(<MarketBar greeks={greeksFixture} />);
    expect(screen.getByTestId("readout-vol")).toHaveTextContent("(VXN)");
    act(() => useOptionsStore.getState().setSettings("vol.source", "implied"));
    expect(screen.getByTestId("readout-vol").textContent).toContain("(Implied)");
  });

  it("renders nothing before meta loads", () => {
    useOptionsStore.setState({ meta: null, settings: null });
    render(<MarketBar />);
    expect(screen.queryByTestId("market-bar")).not.toBeInTheDocument();
  });
});
