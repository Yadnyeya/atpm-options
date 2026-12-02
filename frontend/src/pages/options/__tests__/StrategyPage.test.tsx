import { act, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../../../components/options/Plot", () => ({
  default: () => <div data-testid="plot" />,
}));

vi.mock("../../../hooks/useOptionsQuery", () => ({ useChain: vi.fn() }));

import StrategyPage from "../StrategyPage";
import { useChain } from "../../../hooks/useOptionsQuery";
import { useOptionsStore } from "../../../stores/optionsStore";
import { chainFixture, metaStraddleFixture, greeksFixture } from "../../../test/fixtures";

beforeEach(() => {
  useOptionsStore.getState().initFromMeta(metaStraddleFixture);
  vi.mocked(useChain).mockReturnValue({ data: chainFixture, isLoading: false, error: null } as ReturnType<typeof useChain>);
});

const renderPage = () =>
  render(
    <MemoryRouter>
      <StrategyPage data={greeksFixture} isLoading={false} error={undefined} />
    </MemoryRouter>,
  );

describe("StrategyPage", () => {
  it("renders the book panel, the strategy chart and the Next: Risk link", () => {
    renderPage();
    expect(screen.getAllByTestId("leg-row")).toHaveLength(2);
    expect(screen.getByTestId("strategy-chart")).toBeInTheDocument();
    const link = screen.getByTestId("next-risk");
    expect(link).toHaveTextContent("Next: Risk");
    expect(link).toHaveAttribute("href", "/risk");
  });

  it("Add from chain holds the compact chain", () => {
    renderPage();
    const details = screen.getByTestId("add-from-chain");
    expect(details.tagName).toBe("DETAILS");
    expect(details).not.toHaveAttribute("open");
    expect(within(details).getByText("Add from chain")).toBeInTheDocument();
    // compact grid: add buttons, model prices, no chain controls, no market columns
    expect(within(details).getByTestId("chain-row-650")).toBeInTheDocument();
    expect(within(details).getByLabelText("Buy 650 call")).toBeInTheDocument();
    expect(details.querySelector("[data-setting]")).toBeNull();
    expect(within(details).queryByText("Open int")).not.toBeInTheDocument();
    // sits between the book panel and the strategy chart
    const before = screen.getAllByTestId("leg-row")[0];
    const after = screen.getByTestId("strategy-chart");
    expect(before.compareDocumentPosition(details) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(details.compareDocumentPosition(after) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("pick opens the chain", () => {
    renderPage();
    const details = screen.getByTestId("add-from-chain");
    expect(details).not.toHaveAttribute("open");
    act(() => useOptionsStore.getState().setPickTarget(0));
    expect(details).toHaveAttribute("open");
  });
});
