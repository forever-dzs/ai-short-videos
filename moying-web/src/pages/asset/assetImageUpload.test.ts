import { describe, expect, it } from "vitest";
import {
  MAX_ASSET_IMAGE_SIZE_BYTES,
  validateAssetImageFile,
  validateAssetImageFiles,
} from "@/pages/asset/assetImageUpload";

const image = (
  name: string,
  type = "image/png",
  size = 1024,
) => ({ name, type, size });

describe("asset image upload validation", () => {
  it("accepts all supported raster extensions", () => {
    expect(validateAssetImageFile(image("a.jpg", "image/jpeg"))).toBeNull();
    expect(validateAssetImageFile(image("b.jpeg", "image/jpeg"))).toBeNull();
    expect(validateAssetImageFile(image("c.png", "image/png"))).toBeNull();
    expect(validateAssetImageFile(image("d.webp", "image/webp"))).toBeNull();
  });

  it("limits each file to 8MB", () => {
    expect(
      validateAssetImageFile(
        image("large.png", "image/png", MAX_ASSET_IMAGE_SIZE_BYTES + 1),
      ),
    ).toBe("每张图片不能超过 8MB");
  });

  it("limits a single selection to five files", () => {
    expect(
      validateAssetImageFiles(
        Array.from({ length: 6 }, (_, index) => image(`${index}.png`)),
      ),
    ).toBe("一次最多上传 5 张图片");
  });

  it("rejects unsupported and mismatched formats", () => {
    expect(validateAssetImageFile(image("a.gif", "image/gif"))).not.toBeNull();
    expect(validateAssetImageFile(image("a.jpg", "image/png"))).not.toBeNull();
  });
});
