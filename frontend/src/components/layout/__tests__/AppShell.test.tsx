import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useOutletContext } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../../../components/options/Plot", () => ({ default: () => <div data-testid="plot" /> }));
vi.mock("../../../services/optionsService", () => ({
  getMeta: vi.fn(),
  getTickers: vi.fn(),
  postPolygonFetch: vi.fn(),
  postGreeks: vi.fn(),
  errorMessage: (e: unknown) => String((e as { message?: string })?.message ?? e),
}));

import AppShell from "../AppShell";
import { useOptionsStore } from "../../../stores/optionsStore";
import { greeksFixture, metaStraddleFixture, metaPolygonFixture, polygonFetchFixture, tickerHits } from "../../../test/fixtures";
import * as service from "../../../services/optionsService";

const getMeta = vi.mocked(service.getMeta);
const postGreeks = vi.mocked(service.postGreeks);

/** Stands for a page: shows how many legs the page-level /greeks result it was handed has. */
function LegProbe() {
  const { data } = useOutletContext<{ data?: typeof greeksFixture }>();
  return <div data-testid="probe">{data ? `${data.legs.length} legs` : "no result"}</div>;
}

function renderShell(path = "/x") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route element={<AppShell />}>
            <Route path="x" element={<div>Panel</div>} />
            <Route path="probe" element={<LegProbe />} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  useOptionsStore.setState({ meta: null, settings: null, book: { legs: [], as_of: null }, tickerLoading: false });
  getMeta.mockReset();
  postGreeks.mockReset();
  getMeta.mockResolvedValue(metaStraddleFixture);
  postGreeks.mockResolvedValue(greeksFixture);
  vi.mocked(service.postPolygonFetch).mockResolvedValue(polygonFetchFixture);
});

describe("AppShell", () => {
  it("loads meta once, fills the store and renders the page in the outlet", async () => {
    renderShell();
    expect(await screen.findByText("Panel")).toBeInTheDocument();
    await waitFor(() => expect(useOptionsStore.getState().meta).toEqual(metaStraddleFixture));
    expect(useOptionsStore.getState().book.legs).toHaveLength(2);
    expect(getMeta).toHaveBeenCalledTimes(1);
    expect(getMeta).toHaveBeenCalledWith("class", "USATECH");
    expect(screen.getByTestId("step-market")).toBeInTheDocument();
    expect(screen.getByTestId("market-bar")).toBeInTheDocument();
  });

  it("runs the page-level greeks query and shows its result in the bar", async () => {
    renderShell();
    await waitFor(() => expect(postGreeks).toHaveBeenCalled());
    expect(await screen.findByTestId("readout-spot")).toHaveTextContent("Spot");
    await waitFor(() => expect(screen.getByTestId("readout-vol")).toHaveTextContent("19.6%"));
  });

  it("asks for the page-level greeks as soon as settings load, without the debounce wait", async () => {
    renderShell();
    await screen.findByText("Panel");
    // The debounce is 300 ms; the first request must not wait for it.
    await waitFor(() => expect(postGreeks).toHaveBeenCalled(), { timeout: 150 });
  });

  it("tickerLoading clears when the new greeks arrive", async () => {
    renderShell();
    await waitFor(() => expect(screen.getByTestId("readout-vol")).toHaveTextContent("19.6%"));
    const store = useOptionsStore.getState();
    // A load starts: the greeks on screen are still the old ticker's.
    act(() => store.setTickerLoading(true));
    expect(screen.getByTestId("market-bar")).toHaveAttribute("data-stale", "true");
    // The new meta arrives; the answer for it is held back.
    let answer: (g: typeof greeksFixture) => void = () => {};
    postGreeks.mockImplementationOnce(() => new Promise((resolve) => (answer = resolve)));
    const calls = postGreeks.mock.calls.length;
    act(() => store.initFromMeta(metaPolygonFixture));
    await waitFor(() => expect(postGreeks.mock.calls.length).toBe(calls + 1));
    expect(useOptionsStore.getState().tickerLoading).toBe(true);
    expect(screen.getByTestId("market-bar")).toHaveAttribute("data-stale", "true");
    // The answer for the new ticker clears it.
    await act(async () => answer(greeksFixture));
    await waitFor(() => expect(useOptionsStore.getState().tickerLoading).toBe(false));
    expect(screen.getByTestId("market-bar")).toHaveAttribute("data-stale", "false");
  });

  it("loading the same ticker again ends the stale cue", async () => {
    vi.mocked(service.getTickers).mockResolvedValue({ status: "ready", hits: tickerHits, note: null });
    renderShell();
    await waitFor(() => expect(screen.getByTestId("readout-vol")).toHaveTextContent("19.6%"));
    const calls = postGreeks.mock.calls.length;
    // The server answers the reload with the same content in a new object: settings and book come out
    // identical, so the page-level /greeks query key does not change.
    getMeta.mockResolvedValue(structuredClone(metaStraddleFixture));
    const user = userEvent.setup();
    await user.click(screen.getByLabelText("Ticker"));
    await user.click(await screen.findByTestId("ticker-option-USATECH"));
    await waitFor(() => expect(getMeta).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(screen.getByTestId("market-bar")).toHaveAttribute("data-stale", "false"), { timeout: 3000 });
    expect(postGreeks.mock.calls.length).toBeGreaterThan(calls);
  });

  it("the stale cue also ends when the new ticker's greeks fail", async () => {
    renderShell();
    await waitFor(() => expect(screen.getByTestId("readout-vol")).toHaveTextContent("19.6%"));
    act(() => useOptionsStore.getState().setTickerLoading(true));
    postGreeks.mockRejectedValueOnce(new Error("Polygon chain failed"));
    act(() => useOptionsStore.getState().initFromMeta(metaPolygonFixture));
    await waitFor(() => expect(screen.getByTestId("market-bar")).toHaveAttribute("data-stale", "false"), { timeout: 3000 });
  });

  it("a second load while the first is still running ends the cue and the first is dropped", async () => {
    vi.mocked(service.getTickers).mockResolvedValue({ status: "ready", hits: tickerHits, note: null });
    renderShell();
    await waitFor(() => expect(screen.getByTestId("readout-vol")).toHaveTextContent("19.6%"));
    let late: (m: typeof metaStraddleFixture) => void = () => {};
    getMeta.mockImplementationOnce(() => new Promise((resolve) => (late = resolve)));
    const user = userEvent.setup();
    await user.click(screen.getByLabelText("Ticker"));
    await user.click(await screen.findByTestId("ticker-option-USATECH"));
    await waitFor(() => expect(getMeta).toHaveBeenCalledTimes(2));
    expect(screen.getByTestId("market-bar")).toHaveAttribute("data-stale", "true");

    getMeta.mockResolvedValue(structuredClone(metaPolygonFixture));
    await user.click(screen.getByLabelText("Ticker"));
    await user.click(await screen.findByTestId("ticker-option-AAPL"));
    await waitFor(() => expect(screen.getByTestId("market-bar")).toHaveAttribute("data-stale", "false"), { timeout: 3000 });
    // The first load answers last and changes nothing.
    await act(async () => late(structuredClone(metaStraddleFixture)));
    expect(useOptionsStore.getState().settings!.market.ticker).toBe("QQQ");
  });

  it("meta failure shows the error alert", async () => {
    getMeta.mockRejectedValue(new Error("boom"));
    renderShell();
    expect(await screen.findByText("Could not load market data: boom")).toBeInTheDocument();
    expect(screen.queryByText("Panel")).not.toBeInTheDocument();
  });

  it("hands pages no /greeks result for a different leg count while the new book is calculated", async () => {
    renderShell("/probe");
    expect(await screen.findByText("2 legs")).toBeInTheDocument();
    // Buying a contract adds a leg; the previous 2-leg answer is still cached until the new one lands.
    let answer: (g: typeof greeksFixture) => void = () => {};
    postGreeks.mockImplementationOnce(() => new Promise((resolve) => (answer = resolve)));
    const [first] = useOptionsStore.getState().book.legs;
    act(() => useOptionsStore.getState().addContract({ ...first, qty: 1, strike: 101 }));
    expect(useOptionsStore.getState().book.legs).toHaveLength(3);
    expect(screen.getByTestId("probe")).toHaveTextContent("no result");
    await waitFor(() => expect(postGreeks).toHaveBeenCalledTimes(2));
    const three = { ...greeksFixture, legs: [...greeksFixture.legs, { ...greeksFixture.legs[0], index: 2 }] };
    await act(async () => answer(three));
    await waitFor(() => expect(screen.getByTestId("probe")).toHaveTextContent("3 legs"));
  });
});
