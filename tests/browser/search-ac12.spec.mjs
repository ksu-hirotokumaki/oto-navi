import { expect, test } from "@playwright/test";

const sessionPath = "/api/search-sessions/";
const woodMallet = { kind: "bgm", category: "wood_mallet" };
const gameItem = { kind: "sfx", category: "game_item" };
const buttonSounds = { kind: "sfx", category: "button" };
const loadingMessage = "音源を読み込んでいます。";
const emptyMessage = "条件に合う音源はありません。条件を変更するか、解除してください。";
const failureMessage = "音源を読み込めませんでした。";

function controls(page) {
  return {
    kind: page.getByRole("combobox", { name: "音の種類", exact: true }),
    category: page.getByRole("combobox", { name: "カテゴリー", exact: true }),
    search: page.getByRole("button", { name: "検索", exact: true }),
    status: page.locator(".search-status").first(),
    alert: page.getByRole("alert"),
    retry: page.getByRole("button", { name: "音源を再読み込み", exact: true }),
    headings: page.locator(".audio-list").getByRole("heading", { level: 3 }),
    comparison: page.getByRole("region", { name: "A/B比較" }),
    history: page.getByRole("list", { name: "試聴後の会話履歴" }),
  };
}

async function selectFilters(ui, { kind, category }) {
  await ui.kind.selectOption(kind);
  await ui.category.selectOption(category);
}

function waitForResponse(page, path, method) {
  return page.waitForResponse(response => new URL(response.url()).pathname === path
    && response.request().method() === method);
}

async function expectNoHorizontalScroll(page, width, state) {
  const layout = await page.evaluate(() => ({
    viewport: window.innerWidth,
    client: document.documentElement.clientWidth,
    scroll: document.documentElement.scrollWidth,
  }));
  console.log(`[AC-12] ${state} ${JSON.stringify(layout)}`);
  expect(layout.viewport).toBe(width);
  expect(layout.scroll).toBe(layout.client);
}

async function playAndStop(page, { code, title }) {
  const candidate = page.getByRole("listitem").filter({ has: page.getByRole("heading", { name: title, exact: true }) });
  const play = candidate.getByRole("button", { name: `${title}を再生`, exact: true });
  const preview = waitForResponse(page, `/api/audio-items/${code}/preview/`, "GET");
  await play.click();
  expect((await preview).status()).toBe(200);
  await expect(candidate.getByRole("status")).toHaveText("再生中");
  await candidate.getByRole("button", { name: `${title}を停止`, exact: true }).click();
  await expect(play).toBeVisible();
  await expect(candidate.getByRole("status")).toBeEmpty();
}

async function saveComparison(page, ui, path, reason, side = "A") {
  await ui.comparison.getByRole("radio", { name: new RegExp(`^${side}\\s`) }).check();
  await ui.comparison.getByRole("textbox", { name: "選んだ理由" }).fill(reason);
  const saved = waitForResponse(page, `${path}comparisons/`, "POST");
  await ui.comparison.getByRole("button", { name: "選択と理由を保存" }).click();
  const response = await saved;
  expect(response.status()).toBe(201);
  await expect(ui.comparison.getByText(reason, { exact: true })).toBeVisible();
  return response.json();
}

async function saveListening(page, ui, path, text) {
  await page.getByRole("textbox", { name: "試聴後の感想" }).fill(text);
  const saved = waitForResponse(page, `${path}listening-feedback/`, "POST");
  await page.getByRole("button", { name: "感想を送る" }).click();
  const response = await saved;
  expect(response.status()).toBe(201);
  await expect(ui.history).toContainText(text);
  return response.json();
}

async function interruptSearch(page, ui, searchUrl) {
  await page.route(searchUrl, route => route.abort("connectionreset"), { times: 1 });
  const failed = page.waitForEvent("requestfailed", {
    predicate: request => request.url() === searchUrl && request.method() === "GET",
  });
  await ui.search.click();
  await failed;
  await expect(ui.alert).toHaveText(failureMessage);
  await expect(ui.retry).toBeVisible();
}

test.beforeEach(async ({ page, context, baseURL }) => {
  const origin = new URL(baseURL).origin;
  await context.route("**/*", route => new URL(route.request().url()).origin === origin
    ? route.continue()
    : route.abort("blockedbyclient"));
  await page.goto("/");
  await expect(controls(page).search).toBeEnabled();
});

for (const { width, height } of [{ width: 1280, height: 800 }, { width: 320, height: 750 }]) {
  test.describe(`${width} CSS px`, () => {
    test.use({ viewport: { width, height } });

    test("AC12-1 shows waiting until the search response arrives", async ({ page, baseURL }) => {
      const ui = controls(page);
      await selectFilters(ui, woodMallet);
      const arrived = Promise.withResolvers();
      const release = Promise.withResolvers();
      await page.route(new URL(sessionPath, baseURL).href, async route => {
        arrived.resolve();
        await release.promise;
        await route.continue();
      }, { times: 1 });
      const received = waitForResponse(page, sessionPath, "POST");
      try {
        await ui.search.click();
        await arrived.promise;
        await expect(ui.status).toHaveText(loadingMessage);
        await expect(ui.search).toBeDisabled();
        await expect(ui.alert).toHaveCount(0);
        await expect(page.getByText(emptyMessage, { exact: true })).toHaveCount(0);
        await expectNoHorizontalScroll(page, width, "waiting");
      } finally {
        release.resolve();
      }
      const response = await received;
      expect(response.status()).toBe(201);
      const result = await response.json();
      expect(result.items.map(({ code }) => code)).toEqual(["B01", "B02"]);
      await expect(ui.headings).toHaveText(result.items.map(({ title }) => title));
      await expect(ui.status).toHaveText("2件の音源");
      await expect(ui.search).toBeEnabled();
      await expectNoHorizontalScroll(page, width, "search success");

      expect(result.latest_comparison).toBeNull();
      const path = `${sessionPath}${result.session.id}/`;
      await interruptSearch(page, ui, new URL(path, baseURL).href);
      await expect(ui.comparison).toHaveCount(0);
      const retried = waitForResponse(page, path, "GET");
      await ui.retry.click();
      expect((await retried).status()).toBe(200);
      await expect(ui.alert).toHaveCount(0);
      await expect(ui.comparison.getByRole("heading", { name: "最後の比較記録" })).toHaveCount(0);
    });

    test("AC12-2 recovers from a valid empty category and plays a matching sound", async ({ page }) => {
      const ui = controls(page);
      await selectFilters(ui, gameItem);
      const received = waitForResponse(page, sessionPath, "POST");
      await ui.search.click();
      const response = await received;
      expect(response.status()).toBe(201);
      const empty = await response.json();
      expect(empty).toMatchObject({ session: gameItem, items: [], empty_reason: "no_matches" });
      await expect(ui.status).toHaveText(emptyMessage);
      await expect(ui.headings).toHaveCount(0);
      await expect(ui.alert).toHaveCount(0);
      await expect(ui.category).toBeEnabled();
      await expect(page.getByRole("button", { name: "条件を解除", exact: true })).toBeEnabled();
      await expectNoHorizontalScroll(page, width, "zero matches");

      await ui.category.selectOption(buttonSounds.category);
      const updated = waitForResponse(page, `${sessionPath}${empty.session.id}/`, "PATCH");
      await ui.search.click();
      const refined = await updated;
      expect(refined.status()).toBe(200);
      const result = await refined.json();
      expect(result.session).toEqual({
        id: empty.session.id, revision: empty.session.revision + 1, ...buttonSounds,
      });
      expect(result.items.map(({ code }) => code)).toEqual([
        "CAT2-S01", "CAT2-S02", "CAT2-S03", "CAT2-S04", "S03", "S04", "S05", "S06",
      ]);
      await expect(ui.headings).toHaveText(result.items.map(({ title }) => title));
      await expect(ui.status).toHaveText("8件の音源");
      await expectNoHorizontalScroll(page, width, "search after changing empty category");
      await playAndStop(page, result.items.find(({ code }) => code === "CAT2-S03"));
    });

    test("AC12-3 retains a saved search during a transient failure and retries it", async ({ page, baseURL }) => {
      const ui = controls(page);
      await selectFilters(ui, woodMallet);
      const created = waitForResponse(page, sessionPath, "POST");
      await ui.search.click();
      const creation = await created;
      expect(creation.status()).toBe(201);
      const { session } = await creation.json();
      const path = `${sessionPath}${session.id}/`;
      const feedback = "もう少しゆっくり";
      const previousComparison = await saveComparison(page, ui, path, "ゆっくりで使いやすい", "B");
      const snapshot = await saveListening(page, ui, path, feedback);
      const { submitted_feedback, ...previousSearch } = snapshot;
      expect(previousSearch.latest_comparison).toEqual(previousComparison);
      expect(previousSearch.listening_ranking).not.toBeNull();
      // The latest saved comparison has not been returned by a search or feedback request yet.
      const comparisonReason = "Bの方がゆっくりなので好み";
      const comparison = await saveComparison(page, ui, path, comparisonReason, "B");
      expect(comparison).toMatchObject({
        left: { code: "B01" }, right: { code: "B02" }, winner: "b", reason: comparisonReason,
      });
      const titles = previousSearch.items.map(({ title }) => title);
      expect(previousSearch.items.map(({ code }) => code)).toEqual(["B02", "B01"]);
      await expect(ui.headings).toHaveText(titles);

      const searchUrl = new URL(path, baseURL).href;
      await interruptSearch(page, ui, searchUrl);
      await expect(ui.kind).toHaveValue(woodMallet.kind);
      await expect(ui.category).toHaveValue(woodMallet.category);
      await expect(ui.headings).toHaveText(titles);
      await expect(ui.history).toContainText(feedback);
      expect(await page.evaluate(() => sessionStorage.getItem("otonavi.searchSessionId"))).toBe(session.id);
      const persisted = await page.request.get(path);
      expect(persisted.status()).toBe(200);
      const savedSearch = await persisted.json();
      expect(savedSearch).toMatchObject({
        session, items: previousSearch.items, latest_comparison: comparison, listening_history: [submitted_feedback],
      });
      await expectNoHorizontalScroll(page, width, "one failed GET");
      await test.step("AC12-FIX-1: read the saved pair, winner and reason", async () => {
        const record = ui.comparison.locator(".comparison-record");
        await expect(record.getByText(`A：${comparison.left.title}`, { exact: true })).toBeVisible();
        await expect(record.getByText(`B：${comparison.right.title}`, { exact: true })).toBeVisible();
        await expect(record.getByText(`選択：B　${comparison.right.title}`, { exact: true })).toBeVisible();
        await expect(record.getByText(comparisonReason, { exact: true })).toBeVisible();
      });

      await test.step("AC12-FIX-2: comparison edits, submit and rerank are disabled", async () => {
        await expect(ui.comparison.getByRole("combobox", { name: "Aの音源" })).toBeDisabled();
        await expect(ui.comparison.getByRole("combobox", { name: "Bの音源" })).toBeDisabled();
        await expect(ui.comparison.getByRole("radio", { name: /^A\s/ })).toBeDisabled();
        await expect(ui.comparison.getByRole("radio", { name: /^B\s/ })).toBeDisabled();
        await expect(ui.comparison.getByRole("textbox", { name: "選んだ理由" })).toBeDisabled();
        const save = ui.comparison.getByRole("button", { name: "選択と理由を保存" });
        const rerank = ui.comparison.getByRole("button", { name: "選んだ理由で再検索" });
        await expect(save).toBeDisabled();
        await expect(rerank).toBeDisabled();

        const unexpected = [];
        const recordRequest = request => {
          if (request.url() === searchUrl || request.url() === `${searchUrl}comparisons/`) {
            unexpected.push(request.method());
          }
        };
        page.on("request", recordRequest);
        await save.click({ force: true });
        await rerank.click({ force: true });
        await page.evaluate(() => document.activeElement?.blur());
        await save.focus();
        await expect(save).not.toBeFocused();
        await page.keyboard.press("Enter");
        await expect(ui.alert).toHaveText(failureMessage);
        expect(unexpected).toEqual([]);
        page.off("request", recordRequest);
      });

      const received = waitForResponse(page, path, "GET");
      await ui.retry.click();
      const response = await received;
      expect(response.status()).toBe(200);
      expect(await response.json()).toEqual(savedSearch);
      await expect(ui.alert).toHaveCount(0);
      await expect(ui.retry).toHaveCount(0);
      await expect(ui.status).toContainText("2件の音源");
      await expect(ui.kind).toHaveValue(woodMallet.kind);
      await expect(ui.category).toHaveValue(woodMallet.category);
      await expect(ui.headings).toHaveText(titles);
      await expect(ui.comparison.getByText(comparisonReason, { exact: true })).toBeVisible();
      await expect(ui.history).toContainText(feedback);
      await expect(ui.comparison.getByRole("button", { name: "選んだ理由で再検索" })).toBeEnabled();
      await expectNoHorizontalScroll(page, width, "retry success");
      await playAndStop(page, savedSearch.items.find(({ code }) => code === "B01"));

      const nextComparison = await saveComparison(page, ui, path, "復帰後の比較記録");
      const nextFeedback = await saveListening(page, ui, path, "復帰後の試聴メモ");
      expect(nextFeedback.session).toEqual(session);
      expect(nextFeedback.latest_comparison).toEqual(nextComparison);
      expect(nextFeedback.listening_history.map(({ text }) => text)).toEqual([feedback, "復帰後の試聴メモ"]);
    });
  });
}
