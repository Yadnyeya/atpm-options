import { describe, expect, it } from "vitest";
import { fmtDecPct, fmtNum, fmtPct, fmtStrike, fmtUsd } from "../format";

describe("format", () => {
  it("fmtUsd rounds and signs", () => {
    expect(fmtUsd(-1234.4)).toBe("-$1,234");
  });

  it("fmtUsd rounds up for positive", () => {
    expect(fmtUsd(1234.5)).toBe("$1,235");
  });

  it("fmtUsd null", () => {
    expect(fmtUsd(null)).toBe("—");
  });

  it("fmtPct", () => {
    expect(fmtPct(2.5)).toBe("2.50%");
  });

  it("fmtDecPct", () => {
    expect(fmtDecPct(0.2)).toBe("20.0%");
  });

  it("fmtStrike drops .00 on whole strikes and keeps decimals otherwise", () => {
    expect(fmtStrike(20000)).toBe("20,000");
    expect(fmtStrike(650)).toBe("650");
    expect(fmtStrike(652.5)).toBe("652.50");
    expect(fmtStrike(null)).toBe("—");
  });

  it("fmtNum NaN", () => {
    expect(fmtNum(NaN)).toBe("—");
  });

  it("fmtNum two decimals", () => {
    expect(fmtNum(1234.567)).toBe("1,234.57");
  });
});
