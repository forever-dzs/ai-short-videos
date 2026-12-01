import { describe, expect, it } from "vitest";
import {
  buildDefaultProtocol,
  protocolForConfig,
} from "@/pages/setting/modelConfigProtocol";

describe("custom HTTP protocol defaults", () => {
  it("builds a full language model endpoint", () => {
    const protocol = buildDefaultProtocol("LLM");
    expect(protocol.endpoint_url).toBe(
      "https://api.example.com/v1/chat/completions",
    );
    expect(protocol.response_mapping).toMatchObject({
      content_path: "choices.0.message.content",
      finish_reason_path: "choices.0.finish_reason",
    });
    expect(protocol.request_template).toMatchObject({
      max_completion_tokens: 8192,
    });
  });

  it("uses an existing base URL when no protocol is available", () => {
    const protocol = protocolForConfig(
      {
        provider: "custom-http",
        base_url: "https://example.com/v1/",
        protocol_config: null,
      },
      "IMAGE",
    );
    expect(protocol.endpoint_url).toBe(
      "https://example.com/v1/images/generations",
    );
    expect(protocol.response_mapping).toMatchObject({
      image_url_path: "data.0.url",
    });
  });

  it("preserves an existing custom protocol", () => {
    const existing = {
      schema_version: "1.0",
      endpoint_url: "https://example.com/custom",
      request_template: { prompt: "{{prompt}}" },
      response_mapping: { image_url_path: "image" },
    };
    expect(
      protocolForConfig(
        {
          provider: "custom-http",
          base_url: null,
          protocol_config: existing,
        },
        "IMAGE",
      ),
    ).toBe(existing);
  });

  it("includes generic media mappings in the video template", () => {
    const protocol = buildDefaultProtocol("VIDEO");
    expect(protocol.media_mappings).toEqual(
      expect.arrayContaining([
        expect.objectContaining({ source: "first_frame", operation: "append" }),
        expect.objectContaining({
          source: "reference_images",
          operation: "append_each",
        }),
      ]),
    );
    expect(protocol.video).toMatchObject({ max_reference_media: 9 });
  });
});
