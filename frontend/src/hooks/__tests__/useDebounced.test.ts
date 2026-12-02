import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { renderHook } from "@testing-library/react";
import { useDebounced } from "../useOptionsQuery";

describe("useDebounced", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("only reflects the value after the delay", () => {
    const { result, rerender } = renderHook(
      ({ value }) => useDebounced(value, 300),
      { initialProps: { value: "a" } },
    );

    expect(result.current).toBe("a");
    rerender({ value: "b" });
    // Not yet: still on the previous tick.
    expect(result.current).toBe("a");

    act(() => vi.advanceTimersByTime(299));
    expect(result.current).toBe("a");
    act(() => vi.advanceTimersByTime(1));
    expect(result.current).toBe("b");
  });

  it("resets the timer on rapid changes", () => {
    const { result, rerender } = renderHook(
      ({ value }) => useDebounced(value, 300),
      { initialProps: { value: "a" } },
    );

    rerender({ value: "b" });
    act(() => vi.advanceTimersByTime(150));
    rerender({ value: "c" });
    act(() => vi.advanceTimersByTime(150));
    // 300ms total, but only 150ms since the last change ("c"): timer was reset,
    // so still reflects the pre-"b" value "a".
    expect(result.current).toBe("a");
    act(() => vi.advanceTimersByTime(150));
    expect(result.current).toBe("c");
  });

  it("is not restarted by re-renders that pass an equal new object", () => {
    // Callers build a fresh object literal every render; only a change of content may
    // restart the timer, otherwise steady re-rendering starves the debounce.
    const { result, rerender } = renderHook(
      ({ value }) => useDebounced(value, 300),
      { initialProps: { value: { n: 1 } } },
    );

    rerender({ value: { n: 2 } });
    for (let i = 0; i < 5; i++) {
      act(() => vi.advanceTimersByTime(60));
      rerender({ value: { n: 2 } });
    }
    act(() => vi.advanceTimersByTime(60));
    expect(result.current).toEqual({ n: 2 });
  });
});
