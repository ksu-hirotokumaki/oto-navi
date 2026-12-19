import { expect, test } from "@playwright/test";

const clarificationPath = "/api/search-clarification/";
const sessionPath = "/api/search-sessions/";
const agentPath = "/api/search-agent/";
const filters = { kind: "bgm", category: "wood_mallet" };
const prompt = "木琴とポップス・ピアノなら、どちらがイメージに近いですか？";
const cases = [
  { name: "asks once before saving", input: "明るい感じ", category: "", asks: true },
  { name: "searches directly when the filters are explicit", input: "木琴", category: "wood_mallet", asks: false },
];

function responseFor(page, path, method) {
  return page.waitForResponse(response => new URL(response.url()).pathname === path
    && response.request().method() === method);
}

function currentSessionId(page) {
  return page.evaluate(() => sessionStorage.getItem("otonavi.searchSessionId"));
}

for (const { width, height } of [{ width: 1280, height: 800 }, { width: 320, height: 750 }]) {
  test.describe(`${width} CSS px`, () => {
    test.use({ viewport: { width, height } });

    for (const scenario of cases) {
      test(`AC-02 ${scenario.name}`, async ({ page, context, baseURL }) => {
        const origin = new URL(baseURL).origin;
        await context.route("**/*", route => new URL(route.request().url()).origin === origin
          ? route.continue()
          : route.abort("blockedbyclient"));
        const searchRequests = [];
        page.on("request", request => {
          const path = new URL(request.url()).pathname;
          if (path === clarificationPath || path.startsWith(sessionPath) || path === agentPath) {
            searchRequests.push(`${request.method()} ${path}`);
          }
        });
        await page.addInitScript(() => {
          // Record even briefly inserted question headings without modifying the UI.
          window.qaQuestionHeadings = [];
          new MutationObserver(records => {
            for (const record of records) {
              for (const node of record.addedNodes) {
                if (!(node instanceof Element)) continue;
                const heading = node.matches("#clarification-heading") ? node : node.querySelector("#clarification-heading");
                if (heading) window.qaQuestionHeadings.push(heading.textContent);
              }
            }
          }).observe(document, { childList: true, subtree: true });
        });

        const bootstrap = responseFor(page, "/api/audio-search/", "GET");
        await page.goto("/");
        expect(await page.evaluate(() => innerWidth)).toBe(width);
        const initial = await bootstrap;
        expect(initial.status()).toBe(200);
        const initialItems = (await initial.json()).items;
        expect(initialItems).toHaveLength(16);
        const headings = page.locator(".audio-list").getByRole("heading", { level: 3 });
        const kind = page.getByRole("combobox", { name: "音の種類", exact: true });
        const category = page.getByRole("combobox", { name: "カテゴリー", exact: true });
        const input = page.getByRole("textbox", { name: "希望（自由入力・任意）", exact: true });
        const search = page.getByRole("button", { name: "検索", exact: true });
        const status = page.locator(".search-status").first();
        const question = page.locator(".clarification");
        const newSearch = page.getByRole("button", { name: "新しい探索", exact: true });
        await expect(headings).toHaveText(initialItems.map(item => item.title));
        await expect(search).toBeEnabled();
        await expect(newSearch).toBeDisabled();
        expect(await currentSessionId(page)).toBeNull();
        expect(searchRequests).toEqual([]);
        await kind.selectOption(filters.kind);
        if (scenario.category) await category.selectOption(scenario.category);
        await expect(category).toHaveValue(scenario.category);
        await input.fill(scenario.input);

        const decisionResponse = responseFor(page, clarificationPath, "POST");
        const creationResponse = responseFor(page, sessionPath, "POST");
        await search.click();
        const decided = await decisionResponse;
        expect(decided.status()).toBe(200);
        expect(decided.request().postDataJSON()).toEqual({
          kind: filters.kind, category: scenario.category, preference: scenario.input, use_model: false,
        });
        const decision = await decided.json();
        if (scenario.asks) {
          expect(decision).toMatchObject({
            action: "ask", code: "category_needed", prompt,
            options: [
              { label: "木琴", filters },
              { label: "ポップス・ピアノ", filters: { kind: "bgm", category: "pop_piano" } },
              { label: "どちらでもよい", filters: { kind: "bgm", category: "" } },
            ],
          });
          await expect(question).toHaveCount(1);
          await expect(question.getByRole("heading")).toHaveText(prompt);
          await expect(question.getByRole("heading")).toBeFocused();
          await expect(status).toHaveText("確認する項目が1つあります。");
          await expect(input).toHaveValue(scenario.input);
          await expect(category).toHaveValue("");
          await expect(search).toBeDisabled();
          await expect(newSearch).toBeDisabled();
          await expect(headings).toHaveText(initialItems.map(item => item.title));
          expect(await currentSessionId(page)).toBeNull();
          expect(searchRequests).toEqual([`POST ${clarificationPath}`]);
          await question.getByRole("button", { name: "木琴", exact: true }).click();
        } else {
          expect(decision).toEqual({ action: "search", filters, notice: "" });
        }

        const created = await creationResponse;
        expect(created.status()).toBe(201);
        const result = await created.json();
        expect(created.request().postDataJSON()).toEqual({ id: result.session.id, ...filters });
        expect(result.session).toMatchObject({ ...filters, revision: 1 });
        expect(result.items.map(item => item.code)).toEqual(["B01", "B02"]);
        await expect(headings).toHaveText(result.items.map(item => item.title));
        await expect(status).toContainText("2件の音源");
        await expect(kind).toHaveValue(filters.kind);
        await expect(category).toHaveValue(filters.category);
        await expect(newSearch).toBeEnabled();
        await expect(question).toHaveCount(0);
        expect(await currentSessionId(page)).toBe(result.session.id);
        expect(await page.evaluate(() => window.qaQuestionHeadings)).toEqual(scenario.asks ? [prompt] : []);
        expect(searchRequests).toEqual([`POST ${clarificationPath}`, `POST ${sessionPath}`]);
      });
    }
  });
}
