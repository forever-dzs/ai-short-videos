import { setupWorker } from "msw/browser";
import { assetHandlers } from "@/mock/asset";
import { authHandlers } from "@/mock/auth";
import { costHandlers } from "@/mock/cost";
import { episodeHandlers } from "@/mock/episode";
import { jobHandlers } from "@/mock/job";
import { modelConfigHandlers } from "@/mock/modelConfig";
import { novelHandlers } from "@/mock/novel";
import { preferenceHandlers } from "@/mock/preference";
import { projectHandlers } from "@/mock/project";
import { resourceHandlers } from "@/mock/resource";
import { scriptHandlers } from "@/mock/script";
import { shotHandlers } from "@/mock/shot";
import { videoHandlers } from "@/mock/video";

const worker = setupWorker(
  ...authHandlers,
  ...projectHandlers,
  ...resourceHandlers,
  ...novelHandlers,
  ...preferenceHandlers,
  ...scriptHandlers,
  ...episodeHandlers,
  ...shotHandlers,
  ...assetHandlers,
  ...videoHandlers,
  ...jobHandlers,
  ...modelConfigHandlers,
  ...costHandlers,
);

let started = false;

export const startMockServer = async (): Promise<void> => {
  if (started) return;
  await worker.start({
    onUnhandledRequest: "bypass",
    quiet: true,
    serviceWorker: { url: "/mockServiceWorker.js" },
  });
  started = true;
};

