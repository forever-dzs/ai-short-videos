import { fireEvent, render, screen } from "@testing-library/react";
import { beforeAll, describe, expect, it, vi } from "vitest";
import { ProtocolConfigGuide } from "@/pages/setting/components/ProtocolConfigGuide";

beforeAll(() => {
  const original = window.getComputedStyle.bind(window);
  vi.spyOn(window, "getComputedStyle").mockImplementation((element) =>
    original(element),
  );
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
});

describe("ProtocolConfigGuide", () => {
  it("opens the field guide from the video model section", async () => {
    render(<ProtocolConfigGuide />);
    const button = screen.getByRole("button", { name: /协议配置说明/ });
    expect(button).toHaveClass("protocol-guide-button");
    fireEvent.click(button);
    expect(await screen.findByText("视频模型协议配置说明")).toBeInTheDocument();
    expect(screen.getAllByText("endpoint_url").length).toBeGreaterThan(0);
    expect(screen.getAllByText("media_mappings").length).toBeGreaterThan(0);
    expect(screen.getByText("参考图配置示例")).toBeInTheDocument();
  });

  it("documents structured output fields for LLM models", async () => {
    render(<ProtocolConfigGuide modelType="LLM" />);
    fireEvent.click(screen.getByRole("button", { name: /协议配置说明/ }));
    expect(await screen.findByText("语言模型协议配置说明")).toBeInTheDocument();
    expect(screen.getAllByText(/max_completion_tokens/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/finish_reason_path/).length).toBeGreaterThan(0);
    expect(screen.getByText("语言模型配置示例")).toBeInTheDocument();
    expect(screen.queryByText("参考图配置示例")).not.toBeInTheDocument();
  });
});
