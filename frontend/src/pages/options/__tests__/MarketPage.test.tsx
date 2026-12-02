import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { vi } from "vitest";

vi.mock("../../../services/optionsService", async (orig) => ({
  ...(await orig<typeof import("../../../services/optionsService")>()),
  postChain: vi.fn(),
}));

import MarketPage from "../MarketPage";
import * as service from "../../../services/optionsService";
import { useOptionsStore } from "../../../stores/optionsStore";
import { chainFixture, metaFixture } from "../../../test/fixtures";

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter><MarketPage /></MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("MarketPage", () => {
  beforeEach(() => {
    vi.mocked(service.postChain).mockReset();
    vi.mocked(service.postChain).mockResolvedValue(chainFixture);
    useOptionsStore.getState().initFromMeta(metaFixture);
    localStorage.clear();
  });

  it("market page has no volatility panel", async () => {
    renderPage();
    await screen.findByTestId("chain-row-650");
    expect(screen.queryByRole("button", { name: /volatility/i })).toBeNull();
    expect(screen.queryByTestId("vol-smile")).toBeNull();
  });

  it("market chain has no buy sell buttons", async () => {
    renderPage();
    await screen.findByTestId("chain-row-650");
    expect(screen.queryByRole("button", { name: /^(Buy|Sell) / })).toBeNull();
    expect(screen.queryByLabelText("Add")).toBeNull();
    expect(screen.getAllByText("Bid")).toHaveLength(2);
  });
});
