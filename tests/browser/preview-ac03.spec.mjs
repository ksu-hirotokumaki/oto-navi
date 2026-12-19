import { expect, test } from "@playwright/test";

const searchPath = "/api/search-sessions/";
const filters = { kind: "bgm", category: "wood_mallet" };
const previewError = "音源ファイルを読み込めません。配置とファイル形式を確認してください。";

function responseFor(page, path, method = "GET") {
  return page.waitForResponse(response => new URL(response.url()).pathname === path
    && response.request().method() === method);
}

function previewControls(page, item) {
  const card = page.locator(".audio-card").filter({
    has: page.getByRole("heading", { name: item.title, exact: true }),
  });
  return {
    card,
    play: card.getByRole("button", { name: `${item.title}を再生`, exact: true }),
    stop: card.getByRole("button", { name: `${item.title}を停止`, exact: true }),
    status: card.getByRole("status"),
  };
}

async function expectEvidence(card, record) {
  await expect(card.getByRole("heading", { name: record.title, exact: true })).toBeVisible();
  for (const [name, url] of [
    [`${record.title}の公式配布ページ（${record.source}）`, record.source_url],
    [record.license.name, record.license.license_url],
    [`${record.source}の公式規約`, record.license.terms_url],
  ]) {
    const link = card.getByRole("link", { name, exact: true });
    await expect(link).toBeVisible();
    await expect(link).toHaveAttribute("href", url);
  }
}

for (const { width, height } of [{ width: 1280, height: 800 }, { width: 320, height: 750 }]) {
  test.describe(`${width} CSS px`, () => {
    test.use({ viewport: { width, height } });

    test("AC-03 reports a real preview decode failure and plays another candidate", async ({ page, context, baseURL }) => {
      const origin = new URL(baseURL).origin;
      const external = [];
      await context.route("**/*", route => {
        const url = route.request().url();
        if (new URL(url).origin === origin) return route.continue();
        external.push(url);
        return route.abort("blockedbyclient");
      });
      const navigations = [];
      const apiRequests = [];
      const mediaRequests = [];
      page.on("framenavigated", frame => {
        if (frame === page.mainFrame()) navigations.push(frame.url());
      });
      page.on("request", request => {
        const path = new URL(request.url()).pathname;
        if (path.startsWith("/api/")) apiRequests.push(path);
        if (request.resourceType() === "media" || path.endsWith("/preview/")) mediaRequests.push(path);
      });

      await page.goto("/");
      expect(await page.evaluate(() => innerWidth)).toBe(width);
      const kind = page.getByRole("combobox", { name: "音の種類", exact: true });
      const category = page.getByRole("combobox", { name: "カテゴリー", exact: true });
      const search = page.getByRole("button", { name: "検索", exact: true });
      await expect(search).toBeEnabled();
      await kind.selectOption(filters.kind);
      await category.selectOption(filters.category);
      const creation = responseFor(page, searchPath, "POST");
      await search.click();
      const created = await creation;
      expect(created.status()).toBe(201);
      const initial = await created.json();
      expect(initial.session).toMatchObject(filters);
      const paths = ["B01", "B02"].map(code => `/api/audio-items/${code}/preview/`);
      expect(initial.items.map(({ code, preview_url }) => [code, preview_url]))
        .toEqual([["B01", paths[0]], ["B02", paths[1]]]);
      const headings = page.locator(".audio-list").getByRole("heading", { level: 3 });
      const titles = initial.items.map(({ title }) => title);
      await expect(headings).toHaveText(titles);
      const [first, second] = initial.items.map(item => previewControls(page, item));
      await expect(first.play).toBeVisible();
      await expect(second.play).toBeVisible();
      await expect(first.status).toBeEmpty();
      await expect(second.status).toBeEmpty();
      const fixture = await page.request.get("/_qa/catalog");
      expect(fixture.status()).toBe(200);
      const catalog = await fixture.json();
      const records = initial.items.map(({ code }) => catalog.find(record => record.code === code));

      expect(mediaRequests).toEqual([]);
      expect(navigations).toEqual([new URL("/", baseURL).href]);
      const requestCount = apiRequests.length;
      const unreadable = responseFor(page, paths[0]);
      await first.play.click();
      const badResponse = await unreadable;
      expect(badResponse.status()).toBe(200);
      expect(badResponse.headers()["content-type"]).toBe("audio/mpeg");
      expect((await badResponse.body()).toString("ascii")).toBe("AC-03 invalid MP3 fixture\n");
      await expect(first.status).toHaveText(previewError);
      await expect(first.stop).toHaveCount(0);
      await expect(first.play).toBeEnabled();
      await expect(second.status).toBeEmpty();
      await expect(second.play).toBeEnabled();
      await expectEvidence(first.card, records[0]);
      await expectEvidence(second.card, records[1]);
      expect(mediaRequests).toEqual([paths[0]]);

      const playable = responseFor(page, paths[1]);
      await second.play.click();
      const goodResponse = await playable;
      expect(goodResponse.status()).toBe(200);
      expect(goodResponse.headers()["content-type"]).toBe("audio/mpeg");
      expect((await goodResponse.body()).byteLength).toBeGreaterThan(0);
      await expect(second.status).toHaveText("再生中");
      await expect(first.status).toBeEmpty();
      await second.stop.click();
      await expect(second.play).toBeVisible();
      await expect(second.status).toBeEmpty();
      await expect(first.status).toBeEmpty();
      await expect(headings).toHaveText(titles);
      await expect(kind).toHaveValue(filters.kind);
      await expect(category).toHaveValue(filters.category);
      await expectEvidence(first.card, records[0]);
      await expectEvidence(second.card, records[1]);
      expect(await page.evaluate(() => sessionStorage.getItem("otonavi.searchSessionId"))).toBe(initial.session.id);

      // Observe persistence separately so this verification cannot reload the app.
      const persisted = await page.request.get(`${searchPath}${initial.session.id}/`);
      expect(persisted.status()).toBe(200);
      const after = await persisted.json();
      expect(after.session).toEqual(initial.session);
      expect(after.items.map(({ code }) => code)).toEqual(["B01", "B02"]);
      expect(mediaRequests).toEqual(paths);
      expect(apiRequests.slice(requestCount)).toEqual(paths);
      expect(apiRequests).not.toContain("/api/search-agent/");
      expect(navigations).toEqual([new URL("/", baseURL).href]);
      expect(external).toEqual([]);
    });
  });
}
