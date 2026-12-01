import { describe, expect, it } from "vitest";
import { validatePhone } from "@/utils/validate";

describe("validatePhone", () => {
  it("accepts mainland mobile numbers and normalizes separators", () => {
    expect(validatePhone("139 1234-5678").valid).toBe(true);
  });

  it("rejects empty and malformed phone numbers", () => {
    expect(validatePhone("").valid).toBe(false);
    expect(validatePhone("12345").valid).toBe(false);
    expect(validatePhone("12912345678").valid).toBe(false);
  });
});
