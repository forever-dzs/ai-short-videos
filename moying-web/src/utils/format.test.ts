import {
  deriveAspectRatio,
  estimateShotCount,
  formatCurrencyCosts,
  formatDuration,
  formatMoney,
  formatWordCount,
} from "@/utils/format";

describe("format", () => {
  it("formats short and minute durations", () => {
    expect(formatDuration(15)).toBe("15s");
    expect(formatDuration(90)).toBe("1:30");
    expect(formatDuration(161)).toBe("2:41");
  });

  it("formats money and word count with a currency or unit", () => {
    expect(formatMoney(186.42, "CNY")).toBe("¥ 186.42");
    expect(formatWordCount(124000)).toBe("12.4 万字");
  });

  it("keeps shot estimation as a reference value only", () => {
    expect(estimateShotCount(90, 15)).toBe(6);
    expect(estimateShotCount(100, 15)).toBe(7);
  });

  it("keeps currencies separate and derives video ratios", () => {
    expect(
      formatCurrencyCosts([
        {
          currency: "CNY",
          amount: 12,
          estimated_amount: 2,
          provider_reported_amount: 10,
        },
        {
          currency: "USD",
          amount: 3,
          estimated_amount: 1,
          provider_reported_amount: 2,
        },
      ]),
    ).toContain("CNY");
    expect(deriveAspectRatio(1080, 1920)).toBe("9:16");
    expect(deriveAspectRatio(1920, 1080)).toBe("16:9");
  });
});
