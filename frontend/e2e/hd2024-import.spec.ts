import { readFileSync } from "node:fs";

import type { APIResponse, Page } from "@playwright/test";

import { assertDisposableE2ETarget, createMember, E2E_DATABASE_URL, grantStaff, WEB_URL } from "./support/app";
import { expect, test } from "./support/fixtures";

/**
 * Opt-in load check (not part of the regular suite): the complete official HD2024 release through
 * the Next.js proxy and the staff service, as the admin interface sends it. It needs the official
 * archive (E2E_HD2024_ZIP=/path/to/HD2024.zip) and a dedicated disposable database named
 * `unibridge_hd2024_e2e`; it refuses anything else. It applies and rolls back, so nothing is left
 * published (it never publishes). Apply and rollback run as background jobs; this polls them.
 */

const ZIP = process.env.E2E_HD2024_ZIP;
const RELEASE = "HD2024 (final)";

test.skip(!ZIP, "set E2E_HD2024_ZIP to the official HD2024.zip to run this check");

async function staffPost(page: Page, path: string, init: { data?: unknown; body?: Buffer; query?: Record<string, string> }) {
  const csrf = (await page.context().cookies()).find((c) => c.name === "ub_staff_csrf")?.value ?? "";
  const url = new URL(`/api/v1${path}`, WEB_URL);
  for (const [k, v] of Object.entries(init.query ?? {})) url.searchParams.set(k, v);
  const started = performance.now();
  const response = await page.request.fetch(url.toString(), {
    method: "POST",
    headers: {
      "X-Staff-CSRF-Token": csrf,
      Origin: WEB_URL,
      ...(init.body ? { "Content-Type": "application/octet-stream" } : {}),
    },
    ...(init.body ? { data: init.body } : init.data !== undefined ? { data: init.data } : {}),
    timeout: 0,
  });
  return { response, seconds: (performance.now() - started) / 1000 };
}

async function json(response: APIResponse): Promise<Record<string, unknown>> {
  return (await response.json()) as Record<string, unknown>;
}

test("the complete HD2024 release previews, applies and rolls back through the proxy", async ({ browser }) => {
  test.setTimeout(30 * 60_000);
  assertDisposableE2ETarget();
  expect(new URL(E2E_DATABASE_URL.replace(/^postgresql\+asyncpg:/, "postgresql:")).pathname).toBe("/unibridge_hd2024_e2e");
  const archive = readFileSync(ZIP!);
  const context = await browser.newContext();
  const page = await context.newPage();
  const admin = await createMember(page, { tag: "hd2024-adm", name: "Morgan Vale" });
  await grantStaff(page, admin.email, "admin");
  const timings: Record<string, string> = {};
  const note = (key: string, value: string) => {
    timings[key] = value;
    console.log(`[hd2024] ${key}: ${value}`);
  };

  // Upload alone: a release name the server refuses after reading the whole body.
  const upload = await staffPost(page, "/admin/directory/imports/dry-run", {
    body: archive,
    query: { release: "not-a-release", file_name: "HD2024.zip" },
  });
  expect(upload.response.status()).toBe(400);
  note("upload (1.1 MB, refused release)", `${upload.seconds.toFixed(2)} s`);

  const preview = await staffPost(page, "/admin/directory/imports/dry-run", {
    body: archive,
    query: { release: "HD2024", file_name: "HD2024.zip" },
  });
  note("dry run", `${preview.seconds.toFixed(2)} s, HTTP ${preview.response.status()}`);
  expect(preview.response.status()).toBe(201);
  const reviewed = await json(preview.response);
  expect((reviewed.report as { scope: { in_scope: number } }).scope.in_scope).toBe(3980);

  // Apply runs as a background job: the request returns at once; poll the job.
  const waitJob = async (jobId: string) => {
    const started = performance.now();
    for (;;) {
      const r = await page.request.get(new URL(`/api/v1/admin/directory/jobs/${jobId}`, WEB_URL).toString());
      const body = await json(r);
      if (body.status !== "running") return { job: body, seconds: (performance.now() - started) / 1000 };
      await new Promise((resolve) => setTimeout(resolve, 500));
    }
  };
  const applyRequest = await staffPost(page, `/admin/directory/imports/${reviewed.id}/apply`, {
    body: archive,
    query: { confirm: RELEASE, file_name: "HD2024.zip" },
  });
  expect(applyRequest.response.status()).toBe(202);
  const applied = await waitJob((await json(applyRequest.response)).id as string);
  note("apply request (job recorded)", `${applyRequest.seconds.toFixed(2)} s, HTTP 202`);
  note("apply job", `${applied.seconds.toFixed(1)} s, ${applied.job.status}`);
  expect(applied.job.status).toBe("succeeded");
  const runId = applied.job.result_run_id as string;
  const run = await json(await page.request.get(new URL(`/api/v1/admin/directory/imports/${runId}`, WEB_URL).toString()));
  expect(run).toMatchObject({ status: "applied", institutions: 3980, published: 0 });
  const review = await json(await page.request.get(new URL(`/api/v1/admin/directory/imports/${runId}/review`, WEB_URL).toString()));
  note("validation sample", `${review.total} institutions, ${review.decided} decided`);
  expect(review).toMatchObject({ total: 50, decided: 0, complete: false });

  // Retry of the same reviewed dry run: the job fails (stale), nothing duplicated.
  const again = await staffPost(page, `/admin/directory/imports/${reviewed.id}/apply`, {
    body: archive,
    query: { confirm: RELEASE, file_name: "HD2024.zip" },
  });
  const retried = await waitJob((await json(again.response)).id as string);
  note("repeat apply", `job ${retried.job.status} (${retried.job.error_code})`);
  expect(retried.job.status).toBe("failed");

  const rollbackRequest = await staffPost(page, `/admin/directory/imports/${runId}/rollback`, { data: { confirm: RELEASE } });
  expect(rollbackRequest.response.status()).toBe(202);
  const rolled = await waitJob((await json(rollbackRequest.response)).id as string);
  note("rollback job", `${rolled.seconds.toFixed(1)} s, ${rolled.job.status} ${JSON.stringify(rolled.job.result)}`);
  expect(rolled.job.status).toBe("succeeded");

  // A double submit: two applies of one fresh dry run at once. One job; the other is refused.
  const second = await staffPost(page, "/admin/directory/imports/dry-run", {
    body: archive,
    query: { release: "HD2024", file_name: "HD2024.zip" },
  });
  expect(second.response.status()).toBe(201);
  const secondId = (await json(second.response)).id as string;
  const both = await Promise.all(
    [0, 1].map(() =>
      staffPost(page, `/admin/directory/imports/${secondId}/apply`, {
        body: archive,
        query: { confirm: RELEASE, file_name: "HD2024.zip" },
      }),
    ),
  );
  const statuses = both.map((b) => b.response.status()).sort();
  note("concurrent applies", statuses.join(", "));
  expect(statuses).toEqual([202, 409]);
  const winner = await waitJob((await json(both.find((b) => b.response.status() === 202)!.response)).id as string);
  expect(winner.job.status).toBe("succeeded");
  const cleanup = await staffPost(page, `/admin/directory/imports/${winner.job.result_run_id}/rollback`, { data: { confirm: RELEASE } });
  expect((await waitJob((await json(cleanup.response)).id as string)).job.status).toBe("succeeded");
  console.log(`[hd2024] summary ${JSON.stringify(timings)}`);
  await context.close();
});
