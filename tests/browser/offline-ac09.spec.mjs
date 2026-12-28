import { expect, test } from "@playwright/test";

const sessionPath = "/api/search-sessions/";
const bgm = { kind: "bgm", category: "wood_mallet" };
const sfx = { kind: "sfx", category: "button" };

function responseFor(page, pathname, method = "GET") {
  return page.waitForResponse(response => new URL(response.url()).pathname === pathname
    && response.request().method() === method);
}

async function qaRecords(page, path) {
  return page.evaluate(async url => {
    const response = await fetch(url);
    if (!response.ok) throw new Error(`QA data returned HTTP ${response.status}`);
    return response.json();
  }, path);
}

function candidateCard(page, title) {
  return page.locator(".audio-card").filter({
    has: page.getByRole("heading", { name: title, exact: true }),
  });
}

async function expectSearch(page, result, filters, codes) {
  expect(result.session).toMatchObject(filters);
  expect(result.items.map(({ code }) => code)).toEqual(codes);
  await expect(page.locator(".search-status").first()).toContainText(`${codes.length}件の音源`);
  await expect(page.locator(".audio-list").getByRole("heading", { level: 3 }))
    .toHaveText(result.items.map(({ title }) => title));
}

async function expectEvidence(page, result, catalog, code) {
  const record = catalog.find(item => item.code === code);
  const item = result.items.find(candidate => candidate.code === code);
  expect(item).toMatchObject({
    title: record.title,
    kind: record.kind,
    category: record.category,
    source: record.source,
    source_url: record.source_url,
    creator: record.creator,
    license: { status: "verified", ...record.license },
  });
  const card = candidateCard(page, record.title);
  const source = card.getByRole("link", { name: /公式配布ページ/ });
  await expect(source).toHaveText(record.source);
  await expect(source).toHaveAttribute("href", record.source_url);
  await expect(card.getByRole("link", { name: record.license.name, exact: true }))
    .toHaveAttribute("href", record.license.license_url);
  await expect(card.getByRole("link", { name: `${record.source}の公式規約`, exact: true }))
    .toHaveAttribute("href", record.license.terms_url);
  await expect(card.locator('dt:text-is("制作者") + dd')).toHaveText(record.creator);
  await expect(card.locator("time")).toHaveText(record.license.checked_at);
  await expect(card.getByText(`「${record.title}」／${record.creator}／${record.license.name}`, { exact: true }))
    .toBeVisible();
  return { card, item };
}

async function playAndCheckEvidence(page, result, catalog, code, contentType) {
  const { card, item } = await expectEvidence(page, result, catalog, code);
  const { title } = item;
  const path = `/api/audio-items/${code}/preview/`;
  expect(item.preview_url).toBe(path);
  const preview = responseFor(page, path);
  const play = card.getByRole("button", { name: `${title}を再生`, exact: true });
  await play.click();
  const response = await preview;
  expect(response.status()).toBe(200);
  expect(response.headers()["content-type"]).toBe(contentType);
  expect((await response.body()).byteLength).toBeGreaterThan(0);
  await expect(card.getByRole("status")).toHaveText("再生中");
  await card.getByRole("button", { name: `${title}を停止`, exact: true }).click();
  await expect(play).toBeVisible();
  await expect(card.getByRole("status")).toBeEmpty();
}

test("AC-09 completes local exploration in a fresh offline context", async ({ context, baseURL }) => {
  const origin = new URL(baseURL).origin;
  const blocked = [];
  await context.route("**/*", route => {
    const url = route.request().url();
    if (new URL(url).origin === origin) return route.continue();
    blocked.push(url);
    return route.abort("blockedbyclient");
  });
  await context.routeWebSocket(
    url => `${url.protocol === "wss:" ? "https:" : "http:"}//${url.host}` !== origin,
    route => {
      blocked.push(route.url());
      return route.close();
    },
  );
  expect(await context.cookies()).toEqual([]);
  const probe = new URL("/_qa/off-origin-probe", baseURL);
  // Keep the probe away from the single-threaded application listener.
  probe.hostname = "127.0.0.2";

  await test.step("AC09-1: block a different loopback origin before the first app load", async () => {
    const probePage = await context.newPage();
    try {
      await expect(probePage.goto(probe.href)).rejects.toThrow("net::ERR_BLOCKED_BY_CLIENT");
      expect(blocked).toEqual([probe.href]);
    } finally {
      await probePage.close();
    }
  });

  const page = await context.newPage();
  await test.step("AC09-1: load the page and catalog from the allowed origin", async () => {
    const initial = responseFor(page, "/api/audio-search/");
    const health = responseFor(page, "/api/health/");
    const document = await page.goto("/");
    expect(document.status()).toBe(200);
    expect((await health).status()).toBe(200);
    const search = await initial;
    expect(search.status()).toBe(200);
    expect((await search.json()).items).toHaveLength(16);
    expect(context.serviceWorkers()).toEqual([]);
    expect(await page.evaluate(() => sessionStorage.getItem("otonavi.searchSessionId"))).toBeNull();
  });

  const kind = page.getByRole("combobox", { name: "音の種類", exact: true });
  const category = page.getByRole("combobox", { name: "カテゴリー", exact: true });
  const preference = page.getByRole("textbox", { name: "希望（自由入力・任意）", exact: true });
  const searchButton = page.getByRole("button", { name: "検索", exact: true });
  await test.step("AC09-1: use the unconfigured Agent and return to manual search", async () => {
    await kind.selectOption(bgm.kind);
    await category.selectOption(bgm.category);
    const text = "会場で木琴のBGMを流す";
    await preference.fill(text);
    const agentResponse = responseFor(page, "/api/search-agent/", "POST");
    await page.getByRole("button", { name: "AIに条件を相談", exact: true }).click();
    const response = await agentResponse;
    expect(response.status()).toBe(200);
    const fallback = await response.json();
    expect(fallback).toMatchObject({ action: "fallback", reason: "unavailable", filters: bgm });
    await expect(page.locator(".search-status").first()).toContainText(fallback.message);
    expect(await qaRecords(page, "/_qa/agent-calls")).toEqual([]);
    await page.getByRole("button", { name: "手動検索に戻る", exact: true }).click();
    await expect(searchButton).toBeFocused();
    await expect(preference).toHaveValue(text);
    await expect(kind).toHaveValue(bgm.kind);
    await expect(category).toHaveValue(bgm.category);
    await preference.clear();
  });

  const catalog = await qaRecords(page, "/_qa/catalog");
  expect(catalog).toHaveLength(16);
  const created = responseFor(page, sessionPath, "POST");
  await searchButton.click();
  const creation = await created;
  expect(creation.status()).toBe(201);
  const bgmResult = await creation.json();
  await test.step("AC09-2 and AC09-3: search and preview BGM with saved evidence", async () => {
    await expectSearch(page, bgmResult, bgm, ["B01", "B02"]);
    await playAndCheckEvidence(page, bgmResult, catalog, "B01", "audio/mpeg");
  });

  const path = `${sessionPath}${bgmResult.session.id}/`;
  const bgmFeedback = await test.step("AC10-2: display the saved BPM and source evidence after reranking BGM", async () => {
    await page.getByRole("textbox", { name: "試聴後の感想" }).fill("もう少しゆっくり");
    const posted = responseFor(page, `${path}listening-feedback/`, "POST");
    await page.getByRole("button", { name: "感想を送る" }).click();
    const response = await posted;
    expect(response.status()).toBe(201);
    const result = await response.json();
    expect(result.session).toEqual(bgmResult.session);
    expect(result.listening_ranking.reasons).toEqual({
      B01: "公式テンポは 95 BPM", B02: "公式テンポは 84 BPM",
    });
    await expectSearch(page, result, bgm, ["B02", "B01"]);
    for (const [code, bpm] of [["B02", 84], ["B01", 95]]) {
      const { card } = await expectEvidence(page, result, catalog, code);
      await expect(card.getByText(`公式テンポは ${bpm} BPM`, { exact: true })).toBeVisible();
    }
    expect(result.submitted_feedback.text).toBe("もう少しゆっくり");
    return result.submitted_feedback;
  });
  const sfxCodes = ["CAT2-S01", "CAT2-S02", "CAT2-S03", "CAT2-S04", "S03", "S04", "S05", "S06"];
  await kind.selectOption(sfx.kind);
  await category.selectOption(sfx.category);
  const updated = responseFor(page, path, "PATCH");
  await searchButton.click();
  const update = await updated;
  expect(update.status()).toBe(200);
  const sfxResult = await update.json();
  expect(sfxResult.session).toEqual({
    id: bgmResult.session.id, revision: bgmResult.session.revision + 1, ...sfx,
  });
  await test.step("AC09-2 and AC09-3: search and preview an effect with saved evidence", async () => {
    await expectSearch(page, sfxResult, sfx, sfxCodes);
    await playAndCheckEvidence(page, sfxResult, catalog, "CAT2-S03", "audio/ogg");
  });

  await test.step("AC09-2: save the comparison and restore it after reloading", async () => {
    const compare = page.getByRole("region", { name: "A/B比較" });
    await compare.getByRole("combobox", { name: "Aの音源" }).selectOption("CAT2-S03");
    await compare.getByRole("combobox", { name: "Bの音源" }).selectOption("CAT2-S04");
    await compare.getByRole("radio", { name: /^B\s/ }).check();
    const reason = "発表の確認ボタンで使いやすい";
    await compare.getByRole("textbox", { name: "選んだ理由" }).fill(reason);
    const saved = responseFor(page, `${path}comparisons/`, "POST");
    await compare.getByRole("button", { name: "選択と理由を保存" }).click();
    const savedResponse = await saved;
    expect(savedResponse.status()).toBe(201);
    const comparison = await savedResponse.json();
    expect(comparison).toMatchObject({
      left: { code: "CAT2-S03" }, right: { code: "CAT2-S04" }, winner: "b", reason,
    });
    await expect(compare.getByText(reason, { exact: true })).toBeVisible();

    const feedback = "発表用のボタン音を試聴しました";
    await page.getByRole("textbox", { name: "試聴後の感想" }).fill(feedback);
    const listening = responseFor(page, `${path}listening-feedback/`, "POST");
    await page.getByRole("button", { name: "感想を送る" }).click();
    const listeningResponse = await listening;
    expect(listeningResponse.status()).toBe(201);
    const recorded = await listeningResponse.json();
    const history = page.getByRole("list", { name: "試聴後の会話履歴" });
    await expect(history).toContainText(feedback);

    const restored = responseFor(page, path);
    expect((await page.reload()).status()).toBe(200);
    const restoredResponse = await restored;
    expect(restoredResponse.status()).toBe(200);
    const result = await restoredResponse.json();
    expect(result.session).toEqual(sfxResult.session);
    expect(result.latest_comparison).toEqual(comparison);
    expect(result.listening_history).toEqual([bgmFeedback, recorded.submitted_feedback]);
    expect(await page.evaluate(() => sessionStorage.getItem("otonavi.searchSessionId"))).toBe(result.session.id);
    await expectSearch(page, result, sfx, sfxCodes);
    await expect(kind).toHaveValue(sfx.kind);
    await expect(category).toHaveValue(sfx.category);
    const record = compare.locator(".comparison-record");
    await expect(record.getByText(`A：${comparison.left.title}`, { exact: true })).toBeVisible();
    await expect(record.getByText(`B：${comparison.right.title}`, { exact: true })).toBeVisible();
    await expect(record.getByText(`選択：B　${comparison.right.title}`, { exact: true })).toBeVisible();
    await expect(record.getByText(reason, { exact: true })).toBeVisible();
    await expect(history).toContainText(feedback);
    await expect(history).toContainText(recorded.submitted_feedback.reply);
  });

  expect(await qaRecords(page, "/_qa/agent-calls")).toEqual([]);
  expect(blocked).toEqual([probe.href]);
});
