import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../../../services/optionsService", () => ({
  getTickers: vi.fn(),
  getMeta: vi.fn(),
  postPolygonFetch: vi.fn(),
  errorMessage: (e: unknown) => (e as Error).message,
}));

import { TickerControl } from "../SettingsRail";
import { useOptionsStore } from "../../../stores/optionsStore";
import { getMeta, getTickers, postPolygonFetch } from "../../../services/optionsService";
import { metaFixture, metaPolygonFixture, polygonFetchFixture, tickerHits } from "../../../test/fixtures";
import type { TickerSearchResult } from "../../../types/options";

const ready = (hits = tickerHits): TickerSearchResult => ({ status: "ready", hits, note: null });
const BUILDING_NOTE =
  "Building the ticker list (about 4 minutes, first time only). Type a symbol and press Enter to load it now.";
const [USATECH, NDX, AAPL, SPY] = tickerHits;

const box = () => screen.getByLabelText("Ticker") as HTMLInputElement;
const optionIds = () =>
  screen.queryAllByTestId(/^ticker-option-/).map((e) => e.getAttribute("data-testid")!.replace("ticker-option-", ""));
const store = () => useOptionsStore.getState();

function setup() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <TickerControl />
    </QueryClientProvider>,
  );
}

/** Wait until the first option is highlighted, which only happens once the answer for the typed text is on screen. */
const highlighted = (id: string) =>
  waitFor(() => expect(screen.getByTestId(`ticker-option-${id}`)).toHaveClass("Mui-focused"));

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  store().initFromMeta(metaFixture);
  store().setTickerLoading(false);
  vi.mocked(getTickers).mockResolvedValue(ready());
  vi.mocked(postPolygonFetch).mockResolvedValue(polygonFetchFixture);
  vi.mocked(getMeta).mockImplementation((source) => Promise.resolve(source === "class" ? metaFixture : metaPolygonFixture));
});

afterEach(() => vi.restoreAllMocks());

describe("TickerSearch", () => {
  it("shows the loaded ticker when not focused", () => {
    setup();
    expect(box()).toHaveValue("USATECH");
    expect(document.querySelector('[data-setting="market.ticker"] [data-testid="ticker-search"]')).not.toBeNull();
    expect(getTickers).not.toHaveBeenCalled();
  });

  it("typing asks the server after the debounce and lists hits in server order", async () => {
    // The server's order is kept: SPY is listed before AAPL.
    vi.mocked(getTickers).mockImplementation((q) => Promise.resolve(ready(q === "ap" ? [SPY, AAPL] : tickerHits)));
    const user = userEvent.setup();
    setup();
    await user.click(box());
    await user.keyboard("ap");
    await waitFor(() => expect(optionIds()).toEqual(["SPY", "AAPL"]));
    expect(getTickers).toHaveBeenCalledWith("ap", 20);
    // "a" was replaced before the 150 ms were up: the server never saw it.
    expect(getTickers).not.toHaveBeenCalledWith("a", 20);
  });

  it("option shows symbol, name and kind chip", async () => {
    const user = userEvent.setup();
    setup();
    await user.click(box());
    await user.keyboard("{Backspace}");
    await screen.findByTestId("ticker-option-AAPL");
    const expected: [string, string, string, string][] = [
      ["USATECH", "USATECH", "US Tech 100 (class data set)", "Class data"],
      ["I:NDX", "NDX", "Nasdaq-100 Index", "Index"],
      ["AAPL", "AAPL", "Apple Inc.", "Stock"],
      ["SPY", "SPY", "SPDR S&P 500 ETF Trust", "ETF"],
    ];
    for (const [symbol, display, name, chip] of expected) {
      const option = within(screen.getByTestId(`ticker-option-${symbol}`));
      expect(option.getByText(display)).toBeInTheDocument();
      expect(option.getByText(name)).toBeInTheDocument();
      expect(option.getByText(chip)).toBeInTheDocument();
    }
  });

  it("picking a hit loads it", async () => {
    const user = userEvent.setup();
    setup();
    await user.click(box());
    await user.click(await screen.findByTestId("ticker-option-USATECH"));
    await waitFor(() => expect(getMeta).toHaveBeenCalledWith("class", "USATECH"));
    expect(postPolygonFetch).not.toHaveBeenCalled();

    vi.mocked(getMeta).mockClear();
    await user.click(box());
    await user.click(await screen.findByTestId("ticker-option-AAPL"));
    await waitFor(() => expect(getMeta).toHaveBeenCalledWith("polygon", "AAPL"));
    expect(postPolygonFetch).toHaveBeenCalledWith({ ticker: "AAPL", refresh: false });
    expect(vi.mocked(postPolygonFetch).mock.invocationCallOrder[0]).toBeLessThan(
      vi.mocked(getMeta).mock.invocationCallOrder[0],
    );
  });

  it("Enter loads the highlighted first hit", async () => {
    // "tech" is not a symbol: the typed text would load Polygon TECH, the first hit loads the class data set.
    vi.mocked(getTickers).mockImplementation((q) => Promise.resolve(ready(q === "tech" ? [USATECH, NDX] : tickerHits)));
    const user = userEvent.setup();
    setup();
    await user.click(box());
    await user.keyboard("tech");
    await highlighted("USATECH");
    await user.keyboard("{Enter}");
    await waitFor(() => expect(getMeta).toHaveBeenCalledWith("class", "USATECH"));
    expect(postPolygonFetch).not.toHaveBeenCalled();
  });

  it("Enter before the answer arrives loads the typed text upper-cased", async () => {
    // "a" is answered and on screen; the answer for "ap" never comes.
    vi.mocked(getTickers).mockImplementation((q) =>
      q === "ap" ? new Promise(() => {}) : Promise.resolve(ready(q === "a" ? [USATECH, NDX] : tickerHits)),
    );
    const user = userEvent.setup();
    setup();
    await user.click(box());
    await user.keyboard("a");
    await highlighted("USATECH");
    await user.keyboard("p{Enter}");
    // The earlier text's first hit (USATECH) is not taken: no option is highlighted for "ap".
    await waitFor(() => expect(postPolygonFetch).toHaveBeenCalledWith({ ticker: "AP", refresh: false }));
    expect(getMeta).toHaveBeenCalledWith("polygon", "AP");
    expect(getMeta).not.toHaveBeenCalledWith("class", "USATECH");
  });

  it("Enter with no hit loads the typed text upper-cased", async () => {
    vi.mocked(getTickers).mockResolvedValue(ready([]));
    const user = userEvent.setup();
    setup();
    await user.click(box());
    await user.keyboard("zzz");
    await screen.findByText("No match. Press Enter to load ZZZ.");
    await user.keyboard("{Enter}");
    await waitFor(() => expect(postPolygonFetch).toHaveBeenCalledWith({ ticker: "ZZZ", refresh: false }));
    expect(getMeta).toHaveBeenCalledWith("polygon", "ZZZ");

    // USATECH typed in lower case is the class data set, not a Polygon ticker.
    vi.mocked(getMeta).mockClear();
    vi.mocked(postPolygonFetch).mockClear();
    await user.click(box());
    await user.keyboard("usatech{Enter}");
    await waitFor(() => expect(getMeta).toHaveBeenCalledWith("class", "USATECH"));
    expect(postPolygonFetch).not.toHaveBeenCalled();
  });

  it("empty text and Enter does nothing", async () => {
    const user = userEvent.setup();
    setup();
    await user.click(box());
    await user.keyboard("{Enter}");
    await user.keyboard("{Backspace}{Enter}");
    expect(box()).toHaveValue("");
    await user.keyboard("{Enter}");
    expect(getMeta).not.toHaveBeenCalled();
    expect(postPolygonFetch).not.toHaveBeenCalled();
  });

  it("typing does not change market.ticker", async () => {
    const user = userEvent.setup();
    setup();
    await user.click(box());
    await user.keyboard("aap");
    expect(box()).toHaveValue("aap");
    expect(store().settings!.market.ticker).toBe("USATECH");
    expect(store().settings!.market.source).toBe("class");
  });

  it("failed load keeps the old ticker and shows the error", async () => {
    vi.mocked(postPolygonFetch).mockRejectedValue(new Error("Your Polygon plan does not cover ZZZ (403)"));
    const settings = store().settings;
    const user = userEvent.setup();
    setup();
    await user.click(box());
    await user.keyboard("zzz{Enter}");
    await waitFor(() =>
      expect(screen.getByTestId("polygon-status").textContent).toContain("Your Polygon plan does not cover ZZZ (403)"),
    );
    expect(store().settings).toBe(settings);
    expect(store().tickerLoading).toBe(false);
    expect(box()).toHaveValue("USATECH");
  });

  it("blur restores the loaded ticker", async () => {
    const user = userEvent.setup();
    setup();
    await user.click(box());
    // On focus the loaded ticker is selected, so typing replaces it.
    expect([box().selectionStart, box().selectionEnd]).toEqual([0, "USATECH".length]);
    await user.keyboard("zz");
    expect(box()).toHaveValue("zz");
    await user.tab();
    expect(box()).toHaveValue("USATECH");
  });

  it("recent tickers are stored and listed first on empty text", async () => {
    const user = userEvent.setup();
    setup();
    await user.click(box());
    await user.click(await screen.findByTestId("ticker-option-SPY"));
    await waitFor(() => expect(getMeta).toHaveBeenCalledWith("polygon", "SPY"));
    await waitFor(() => expect(JSON.parse(localStorage.getItem("options_recent_tickers")!)).toHaveLength(1));
    expect(JSON.parse(localStorage.getItem("options_recent_tickers")!)[0].symbol).toBe("SPY");

    // Empty text: "Recent" holds SPY, "Most traded" the server's hits without it.
    await user.click(box());
    await user.keyboard("{Backspace}");
    await screen.findByText("Most traded");
    expect(screen.getByText("Recent")).toBeInTheDocument();
    expect(optionIds()).toEqual(["SPY", "USATECH", "I:NDX", "AAPL"]);
  });

  it("storage errors are ignored", async () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("full");
    });
    const user = userEvent.setup();
    setup();
    await user.click(box());
    await user.click(await screen.findByTestId("ticker-option-AAPL"));
    await waitFor(() => expect(getMeta).toHaveBeenCalledWith("polygon", "AAPL"));
    expect(screen.getByTestId("polygon-status").textContent?.trim()).toBe("");
    await user.click(box());
    await user.keyboard("{Backspace}");
    await screen.findByTestId("ticker-option-USATECH");
    expect(screen.queryByText("Recent")).toBeNull();
  });

  it("note is shown when the list is building", async () => {
    vi.mocked(getTickers).mockResolvedValue({ status: "building", hits: [USATECH, NDX], note: BUILDING_NOTE });
    const user = userEvent.setup();
    setup();
    await user.click(box());
    expect(await screen.findByTestId("ticker-search-note")).toHaveTextContent(BUILDING_NOTE);
    expect(optionIds()).toEqual(["USATECH", "I:NDX"]);
  });
});
