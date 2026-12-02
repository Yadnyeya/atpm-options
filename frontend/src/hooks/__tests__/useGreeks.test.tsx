import type { ReactNode } from "react";
import { renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../../services/optionsService", () => ({ postGreeks: vi.fn() }));

import { useGreeks } from "../useOptionsQuery";
import { useOptionsStore } from "../../stores/optionsStore";
import * as service from "../../services/optionsService";
import { greeksFixture, metaFixture } from "../../test/fixtures";
import type { Book, GreeksRequest } from "../../types/options";

const postGreeks = vi.mocked(service.postGreeks);

const wrapper = ({ children }: { children: ReactNode }) => (
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    {children}
  </QueryClientProvider>
);

const sent = (): GreeksRequest => postGreeks.mock.calls[0][0];

describe("useGreeks", () => {
  beforeEach(() => {
    postGreeks.mockReset();
    postGreeks.mockResolvedValue(greeksFixture);
    useOptionsStore.getState().initFromMeta(metaFixture);
    useOptionsStore.getState().setGreeksView({ leg_index: 1 });
  });

  it("sends the stored leg_index for the store book", async () => {
    renderHook(() => useGreeks(), { wrapper });
    await waitFor(() => expect(postGreeks).toHaveBeenCalledTimes(1));
    expect(sent().leg_index).toBe(1);
  });

  it("useGreeks sends leg_index 0 for a book override", async () => {
    const oneLeg: Book = { legs: [useOptionsStore.getState().contract], as_of: null };
    renderHook(() => useGreeks(oneLeg), { wrapper });
    await waitFor(() => expect(postGreeks).toHaveBeenCalledTimes(1));
    expect(sent().leg_index).toBe(0);
    expect(sent().book).toEqual(oneLeg);
    expect(useOptionsStore.getState().greeksView.leg_index).toBe(1);
  });
});
