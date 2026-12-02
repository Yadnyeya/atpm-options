import { beforeEach, describe, expect, it, vi } from "vitest";
import axios from "axios";
import * as service from "../optionsService";

const { getMock, postMock } = vi.hoisted(() => ({
  getMock: vi.fn(),
  postMock: vi.fn(),
}));

vi.mock("../api", () => ({
  default: { get: getMock, post: postMock },
}));

beforeEach(() => {
  vi.clearAllMocks();
});

describe("optionsService", () => {
  it("postGreeks posts to /options/greeks", async () => {
    postMock.mockResolvedValue({ data: { ok: true } });
    const res = await service.postGreeks({
      settings: {} as never,
      book: { legs: [], as_of: null },
    });
    expect(res).toEqual({ ok: true });
    expect(postMock).toHaveBeenCalledWith(
      "/options/greeks",
      expect.any(Object),
    );
  });

  it("postChain posts to its URL and returns the body", async () => {
    postMock.mockResolvedValue({ data: { ok: true } });
    expect(await service.postChain({} as never)).toEqual({ ok: true });
    expect(postMock).toHaveBeenLastCalledWith("/options/chain", expect.any(Object));
  });

  it("getMeta sends source and ticker params", async () => {
    getMock.mockResolvedValue({ data: { ok: true } });
    await service.getMeta("class", "AAPL");
    expect(getMock).toHaveBeenCalledWith("/options/meta", {
      params: { source: "class", ticker: "AAPL" },
    });
  });

  it("errorMessage reads a string detail", () => {
    const err = new axios.AxiosError("Request failed", "ERR_BAD_REQUEST", undefined, undefined, {
      data: { detail: "Bad request payload" },
      status: 400,
      statusText: "",
      headers: {},
      config: {} as never,
    });
    expect(service.errorMessage(err)).toBe("Bad request payload");
  });

  it("errorMessage formats a 422 detail array", () => {
    const err = new axios.AxiosError("Request failed", "ERR_BAD_REQUEST", undefined, undefined, {
      data: {
        detail: [
          {
            loc: ["body", "settings", "vol", "manual"],
            msg: "ensure this value is greater than 0",
            type: "value_error",
          },
        ],
      },
      status: 422,
      statusText: "",
      headers: {},
      config: {} as never,
    });
    expect(service.errorMessage(err)).toBe(
      "Invalid input: body.settings.vol.manual ensure this value is greater than 0",
    );
  });

  it("errorMessage falls back to message", () => {
    expect(service.errorMessage(new Error("boom"))).toBe("boom");
  });
});
