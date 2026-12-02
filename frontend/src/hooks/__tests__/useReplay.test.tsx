import type { ReactNode } from "react";
import { act, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../../services/optionsService", () => ({ postReplay: vi.fn() }));

import { useReplay } from "../useOptionsQuery";
import { useOptionsStore } from "../../stores/optionsStore";
import * as service from "../../services/optionsService";
import { metaFixture, replayFixture } from "../../test/fixtures";

const postReplay = vi.mocked(service.postReplay);

const wrapper = ({ children }: { children: ReactNode }) => (
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    {children}
  </QueryClientProvider>
);

describe("useReplay", () => {
  beforeEach(() => {
    postReplay.mockReset();
    postReplay.mockResolvedValue(replayFixture);
    useOptionsStore.getState().initFromMeta(metaFixture);
  });

  it("replay does not run without a start", async () => {
    expect(useOptionsStore.getState().settings?.replay.start).toBeNull();
    const { result } = renderHook(() => useReplay(true), { wrapper });
    await new Promise((r) => setTimeout(r, 600));   // longer than the debounce
    expect(postReplay).not.toHaveBeenCalled();
    expect(result.current.data).toBeUndefined();

    act(() => useOptionsStore.getState().setSettings("replay.start", "2020-07-01"));
    await waitFor(() => expect(postReplay).toHaveBeenCalledTimes(1));
    expect(postReplay.mock.calls[0][0].settings.replay.start).toBe("2020-07-01");
  });
});
