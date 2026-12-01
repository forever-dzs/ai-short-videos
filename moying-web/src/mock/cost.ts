import { http } from "msw";
import type { CostSummary } from "@/interface/cost";
import { db } from "@/mock/data/db";
import { delay, ok, paginate, readNumber } from "@/mock/utils";

export const costHandlers = [
  http.get("/api/v1/costs/summary", async ({ request }) => {
    await delay(220);
    const range =
      new URL(request.url).searchParams.get("range") ?? "TODAY";
    const records = db.costs;
    const amount = records.reduce((sum, record) => sum + record.amount, 0);
    const estimated = records
      .filter((record) => record.source === "ESTIMATED")
      .reduce((sum, record) => sum + record.amount, 0);
    const providerReported = records
      .filter((record) => record.source === "PROVIDER_REPORTED")
      .reduce((sum, record) => sum + record.amount, 0);
    const summary: CostSummary = {
      range: range as CostSummary["range"],
      from: new Date(Date.now() - 86400_000).toISOString(),
      to: new Date().toISOString(),
      record_count: records.length,
      by_currency: [
        {
          currency: "CNY",
          amount,
          estimated_amount: estimated,
          provider_reported_amount: providerReported,
        },
      ],
      updated_at: new Date().toISOString(),
    };
    return ok(summary);
  }),
  http.get("/api/v1/costs", async ({ request }) => {
    await delay(260);
    const url = new URL(request.url);
    const projectId = url.searchParams.get("project_id");
    const jobId = url.searchParams.get("job_id");
    const modelType = url.searchParams.get("model_type");
    const source = url.searchParams.get("source");
    const items = db.costs.filter(
      (item) =>
        (!projectId || item.project_id === projectId) &&
        (!jobId || item.job_id === jobId) &&
        (!modelType || item.model_type === modelType) &&
        (!source || item.source === source),
    );
    return ok(
      paginate(
        items,
        readNumber(url.searchParams.get("page"), 1),
        readNumber(url.searchParams.get("page_size"), 20),
      ),
    );
  }),
  http.get("/api/v1/projects/:id/costs", async ({ params }) => {
    await delay(220);
    const items = db.costs.filter((item) => item.project_id === params.id);
    return ok({ items, total: items.length, page: 1, page_size: 100 });
  }),
];
