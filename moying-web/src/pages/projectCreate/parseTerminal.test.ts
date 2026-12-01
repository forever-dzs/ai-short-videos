import { describe, expect, it } from "vitest";
import { parseTerminalAction } from "@/pages/projectCreate/parseTerminal";

describe("parseTerminalAction", () => {
  it("treats cancelled parse jobs as cancellation instead of failure", () => {
    expect(parseTerminalAction("CANCELLED")).toBe("cancelled");
  });

  it("keeps succeeded and failed job outcomes distinct", () => {
    expect(parseTerminalAction("SUCCEEDED")).toBe("succeeded");
    expect(parseTerminalAction("FAILED")).toBe("failed");
  });
});
