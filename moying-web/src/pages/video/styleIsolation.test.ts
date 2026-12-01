import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const readCss = (path: string) =>
  readFileSync(new URL(path, import.meta.url), "utf8");

describe("video library style ownership", () => {
  it("does not depend on asset styles for video hierarchy layout", () => {
    const assetCss = readCss("../asset/asset.css");
    const videoCss = readCss("./video.css");

    expect(assetCss).not.toContain(".video-hierarchy");
    expect(assetCss).not.toContain(".video-script-head");
    expect(videoCss).toContain(".video-hierarchy");
    expect(videoCss).toContain(".video-script-head");
    expect(videoCss).toContain(".video-episode-head");
  });

  it("keeps shared library controls in global styles", () => {
    const appCss = readCss("../../app.css");

    expect(appCss).toContain(".filter-count");
    expect(appCss).toContain(".select-all-label");
  });
});
