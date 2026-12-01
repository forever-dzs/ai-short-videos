import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  getPromptTemplates,
  restorePromptTemplate,
  updatePromptTemplate,
} from "@/api/prompt";
import { get, request } from "@/http";

vi.mock("@/http", () => ({
  get: vi.fn(),
  request: vi.fn(),
}));

describe("prompt template API", () => {
  beforeEach(() => {
    vi.mocked(get).mockReset();
    vi.mocked(request).mockReset();
  });

  it("lists managed prompt templates", async () => {
    vi.mocked(get).mockResolvedValue([]);

    await getPromptTemplates();

    expect(get).toHaveBeenCalledWith("/prompts");
  });

  it("saves a prompt template", async () => {
    vi.mocked(request).mockResolvedValue({});

    await updatePromptTemplate("script.writer", {
      content: "创作要求 $script_context $review_feedback",
    });

    expect(request).toHaveBeenCalledWith({
      method: "PUT",
      url: "/prompts/script.writer",
      data: { content: "创作要求 $script_context $review_feedback" },
    });
  });

  it("restores the system prompt", async () => {
    vi.mocked(request).mockResolvedValue({});

    await restorePromptTemplate("storyboard.writer");

    expect(request).toHaveBeenCalledWith({
      method: "DELETE",
      url: "/prompts/storyboard.writer",
    });
  });
});
