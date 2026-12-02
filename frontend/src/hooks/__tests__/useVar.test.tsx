import type { ReactNode } from "react";
import { renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../../services/optionsService", () => ({ postVar: vi.fn() }));

import { useVar } from "../useOptionsQuery";
import { useOptionsStore } from "../../stores/optionsStore";
import * as service from "../../services/optionsService";
import { metaFixture, varFixture } from "../../test/fixtures";

const postVar = vi.mocked(service.postVar);

const wrapper = ({ children }: { children: ReactNode }) => (
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    {children}
  </QueryClientProvider>
);

describe("useVar", () => {
  beforeEach(() => {
    postVar.mockReset();
    postVar.mockResolvedValue(varFixture);
    useOptionsStore.getState().initFromMeta(metaFixture);
  });

  it("asks for historical and parametric at 95% and 99%, the rest of the VaR settings as stored", async () => {
    useOptionsStore.getState().setSettings("var.horizon_days", 5);
    renderHook(() => useVar(true), { wrapper });
    await waitFor(() => expect(postVar).toHaveBeenCalledTimes(1));
    const sent = postVar.mock.calls[0][0];
    expect(sent.settings.var).toEqual({
      ...metaFixture.defaults.var,
      methods: ["historical", "parametric"],
      levels: [0.95, 0.99],
      horizon_days: 5,
    });
    expect(sent.book).toEqual(useOptionsStore.getState().book);
  });
});
