import { expect, test } from "@playwright/test";

const clarificationPath = "/api/search-clarification/";
const sessionPath = "/api/search-sessions/";
const agentPath = "/api/search-agent/";
const filters = { kind: "sfx", category: "button" };
const preference = "画面のボタンを押したときのクリック音";
const notice = "自由文の希望は今回の絞り込み条件に反映されていません。";
const codes = ["CAT2-S01", "CAT2-S02", "CAT2-S03", "CAT2-S04", "S03", "S04", "S05", "S06"];

function postResponse(page, path) {
  return page.waitForResponse(response => new URL(response.url()).pathname === path
    && response.request().method() === "POST");
}

for (const { width, height } of [{ width: 1280, height: 800 }, { width: 320, height: 750 }]) {
  test.describe(`${width} CSS px`, () => {
    test.use({ viewport: { width, height } });

    test("AC-01 manual SFX search retains both required filters and reports unapplied free text", async ({
      page, context, baseURL,
    }) => {
      const origin = new URL(baseURL).origin;
      await context.route("**/*", route => new URL(route.request().url()).origin === origin
        ? route.continue()
        : route.abort("blockedbyclient"));
      const requests = [];
      page.on("request", request => {
        const path = new URL(request.url()).pathname;
        if (path === clarificationPath || path.startsWith(sessionPath) || path === agentPath) {
          requests.push(`${request.method()} ${path}`);
        }
      });
      await page.goto("/");
      expect(await page.evaluate(() => innerWidth)).toBe(width);
      const kind = page.getByRole("combobox", { name: "音の種類", exact: true });
      const category = page.getByRole("combobox", { name: "カテゴリー", exact: true });
      const search = page.getByRole("button", { name: "検索", exact: true });
      await expect(search).toBeEnabled();
      expect(await page.evaluate(() => sessionStorage.getItem("otonavi.searchSessionId"))).toBeNull();
      expect(requests).toEqual([]);

      const catalogResponse = await page.request.get("/_qa/catalog");
      expect(catalogResponse.status()).toBe(200);
      const catalog = await catalogResponse.json();
      expect(catalog).toHaveLength(16);
      const registered = catalog.filter(item => item.kind === filters.kind && item.category === filters.category);
      expect(registered.map(item => item.code)).toEqual(codes);

      await kind.selectOption({ label: "効果音" });
      await category.selectOption({ label: "ボタン操作" });
      await page.getByRole("textbox", { name: "希望（自由入力・任意）", exact: true }).fill(preference);
      const clarified = postResponse(page, clarificationPath);
      const created = postResponse(page, sessionPath);
      await search.click();
      const decision = await clarified;
      expect(decision.status()).toBe(200);
      expect(decision.request().postDataJSON()).toEqual({ ...filters, preference, use_model: false });
      expect(await decision.json()).toEqual({ action: "search", filters, notice });

      const creation = await created;
      expect(creation.status()).toBe(201);
      const result = await creation.json();
      expect(creation.request().postDataJSON()).toEqual({ id: result.session.id, ...filters });
      expect(result.session).toMatchObject({ ...filters, revision: 1 });
      expect(result.items.map(item => item.code)).toEqual(codes);
      for (const [index, item] of result.items.entries()) {
        const { title, kind, category, category_label } = registered[index];
        expect(item).toMatchObject({ title, kind, category, category_label });
      }

      const status = page.locator(".search-status").first();
      const cards = page.locator(".audio-list .audio-card");
      await expect(status).toContainText("8件の音源");
      await expect(status.getByText(notice, { exact: true })).toBeVisible();
      await expect(kind).toHaveValue(filters.kind);
      await expect(category).toHaveValue(filters.category);
      await expect(kind.locator("option:checked")).toHaveText("効果音");
      await expect(category.locator("option:checked")).toHaveText("ボタン操作");
      await expect(cards.getByRole("heading", { level: 3 })).toHaveText(result.items.map(item => item.title));
      await expect(cards.locator(".kind")).toHaveText(registered.map(item => `${item.kind_label} · ${item.category_label}`));
      await expect(page.locator(".clarification")).toHaveCount(0);
      expect(requests).toEqual([`POST ${clarificationPath}`, `POST ${sessionPath}`]);
    });
  });
}
