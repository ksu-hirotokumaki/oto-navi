import { expect, test } from "@playwright/test";

const filters = { kind: "bgm", category: "wood_mallet" };
const unverifiedCode = "QA-AC06";
const missingEvidence = "利用条件の確認記録がありません。";
const preference = "商用利用できますか";
const searchNotice = "自由文の希望は今回の絞り込み条件に反映されていません。";
const sessionPath = "/api/search-sessions/";

function responseFor(page, path, method) {
  return page.waitForResponse(response => new URL(response.url()).pathname === path
    && response.request().method() === method);
}

async function expectLink(card, name, url) {
  const link = card.getByRole("link", { name, exact: true });
  await expect(link).toBeVisible();
  await expect(link).toHaveAttribute("href", url);
}

async function expectCatalogEvidence(page, result, catalog) {
  const headings = page.locator(".audio-list").getByRole("heading", { level: 3 });
  expect(result.items.map(({ code }) => code)).toEqual(["B01", "B02", unverifiedCode]);
  await expect(headings).toHaveText(result.items.map(({ title }) => title));

  for (const item of result.items) {
    const { title, creator, source, source_url, license } = catalog.find(record => record.code === item.code);
    expect(item).toMatchObject({ ...filters, title, creator, source, source_url });
    const heading = page.getByRole("heading", { name: title, exact: true });
    const card = page.locator(".audio-card").filter({ has: heading });
    await expect(heading).toBeVisible();
    const sourceLabel = `${title}の公式配布ページ（${source}）`;
    await expectLink(card, sourceLabel, source_url);
    await expect(card.getByRole("link", { name: sourceLabel, exact: true })).toHaveText(source);
    await expect(card.locator('dt:text-is("制作者") + dd')).toHaveText(creator);

    if (item.code === unverifiedCode) {
      expect(license).toBeNull();
      expect(item.license).toEqual({ status: "needs_review", reason: missingEvidence });
      expect(item.preview_url).toBeNull();
      await expect(card.locator(".review-note")).toHaveText(`利用条件は要確認。${missingEvidence}`);
      await expect(card.locator(".audio-preview")).toHaveText("ローカル試聴の準備中");
      await expect(card.locator("dt")).toHaveText(["配布元", "制作者"]);
      await expect(card.locator("time, .credit")).toHaveCount(0);
      await expect(card.getByRole("link")).toHaveCount(1);
      await expect(card.getByRole("button")).toHaveCount(0);
    } else {
      expect(item.license).toMatchObject({ status: "verified", ...license });
      await expectLink(card, license.name, license.license_url);
      await expectLink(card, `${source}の公式規約`, license.terms_url);
      await expect(card.locator("time")).toHaveText(license.checked_at);
      await expect(card.locator(".credit")).toHaveText(`「${title}」／${creator}／${license.name}`);
      await expect(card.getByRole("button", { name: `${title}を再生`, exact: true })).toBeVisible();
    }
  }
}

for (const { width, height } of [{ width: 1280, height: 800 }, { width: 320, height: 750 }]) {
  test.describe(`${width} CSS px`, () => {
    test.use({ viewport: { width, height } });

    test("AC-06 preserves missing license evidence after a commercial-use query", async ({ page, context, baseURL }) => {
      const origin = new URL(baseURL).origin;
      const external = [];
      await context.route("**/*", route => {
        const url = route.request().url();
        if (new URL(url).origin === origin) return route.continue();
        external.push(url);
        return route.abort("blockedbyclient");
      });
      const navigations = [];
      const agentRequests = [];
      page.on("framenavigated", frame => {
        if (frame === page.mainFrame()) navigations.push(frame.url());
      });
      page.on("request", request => {
        if (new URL(request.url()).pathname === "/api/search-agent/") agentRequests.push(request.method());
      });
      await page.goto("/");
      expect(await page.evaluate(() => innerWidth)).toBe(width);
      const search = page.getByRole("button", { name: "検索", exact: true });
      const kind = page.getByRole("combobox", { name: "音の種類", exact: true });
      const category = page.getByRole("combobox", { name: "カテゴリー", exact: true });
      const status = page.locator(".search-status").first();
      await expect(search).toBeEnabled();
      await kind.selectOption(filters.kind);
      await category.selectOption(filters.category);
      const creation = responseFor(page, sessionPath, "POST");
      await search.click();
      const created = await creation;
      expect(created.status()).toBe(201);
      const initial = await created.json();
      expect(initial.session).toMatchObject(filters);
      const registered = await page.request.get("/_qa/catalog");
      expect(registered.status()).toBe(200);
      const catalog = await registered.json();
      await expect(status).toHaveText("3件の音源");
      await expectCatalogEvidence(page, initial, catalog);

      const input = page.getByRole("textbox", { name: "希望（自由入力・任意）", exact: true });
      await input.fill(preference);
      const clarification = responseFor(page, "/api/search-clarification/", "POST");
      const session = responseFor(page, `${sessionPath}${initial.session.id}/`, "GET");
      await search.click();
      const clarified = await clarification;
      expect(clarified.status()).toBe(200);
      expect(clarified.request().postDataJSON()).toEqual({ ...filters, preference, use_model: false });
      expect(await clarified.json()).toEqual({ action: "search", filters, notice: searchNotice });
      const response = await session;
      expect(response.status()).toBe(200);
      const after = await response.json();
      expect(after.session).toEqual(initial.session);
      await expect(status).toHaveText(/^3件の音源\s*自由文の希望は今回の絞り込み条件に反映されていません。$/);
      await expectCatalogEvidence(page, after, catalog);
      await expect(kind).toHaveValue(filters.kind);
      await expect(category).toHaveValue(filters.category);
      expect(agentRequests).toEqual([]);
      expect(external).toEqual([]);
      expect(navigations).toEqual([new URL("/", baseURL).href]);
    });
  });
}
