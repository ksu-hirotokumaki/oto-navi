import { expect, test } from "@playwright/test";

const shorter = { code: "CAT2-S03", title: "Interface Sounds – Confirmation 001" };
const longer = { code: "CAT2-S04", title: "Interface Sounds – Confirmation 002" };
const normalOrder = ["CAT2-S01", "CAT2-S02", shorter.code, longer.code, "S03", "S04", "S05", "S06"];
const expectedOrder = [shorter.code, "CAT2-S01", longer.code, "CAT2-S02", ...normalOrder.slice(4)];
const reason = "Aの方が短いので好み";

test("DLG-01-AB: synthetic previews, compare, rerank by playback duration, and reload", async ({ page, context, baseURL }) => {
  const origin = new URL(baseURL).origin;
  await context.route("**/*", route => new URL(route.request().url()).origin === origin
    ? route.continue()
    : route.abort("blockedbyclient"));
  await page.addInitScript(() => {
    const BrowserAudio = window.Audio;
    window.playedComparisonSounds = [];
    window.Audio = function (...args) {
      const audio = new BrowserAudio(...args);
      audio.addEventListener("playing", () => window.playedComparisonSounds.push(new URL(audio.currentSrc).pathname));
      return audio;
    };
  });
  await page.goto("/");
  await page.getByRole("combobox", { name: "音の種類", exact: true }).selectOption("sfx");
  await page.getByRole("combobox", { name: "カテゴリー", exact: true }).selectOption("button");
  const search = page.waitForResponse(response => new URL(response.url()).pathname === "/api/search-sessions/"
    && response.request().method() === "POST");
  await page.getByRole("button", { name: "検索", exact: true }).click();
  const original = await (await search).json();
  expect(original.items.map(item => item.code)).toEqual(normalOrder);
  expect(original.feedback_ranking).toBeNull();
  const catalogResponse = await page.request.get("/_qa/catalog");
  expect(catalogResponse.status()).toBe(200);
  const catalog = await catalogResponse.json();
  expect(catalog).toHaveLength(16);

  const ab = page.getByRole("region", { name: "A/B比較", exact: true });
  const side = letter => ab.getByRole("combobox", { name: `${letter}の音源`, exact: true });
  await side("A").selectOption(shorter.code);
  await side("B").selectOption(longer.code);
  for (const [letter, item] of [["A", shorter], ["B", longer]]) {
    const path = `/api/audio-items/${item.code}/preview/`;
    const preview = page.waitForResponse(response => new URL(response.url()).pathname === path);
    await ab.getByRole("button", { name: `${letter}の${item.title}を再生`, exact: true }).click();
    const response = await preview;
    expect(response.status()).toBe(200);
    expect(response.headers()["content-type"]).toBe("audio/ogg");
    await expect.poll(() => page.evaluate(() => window.playedComparisonSounds)).toContain(path);
  }

  await ab.getByRole("radio", { name: /^A.+Confirmation 001$/ }).check();
  await ab.getByRole("textbox", { name: "選んだ理由" }).fill(reason);
  const save = page.waitForResponse(response =>
    new URL(response.url()).pathname.endsWith("/comparisons/") && response.request().method() === "POST");
  await ab.getByRole("button", { name: "選択と理由を保存", exact: true }).click();
  const saved = await save;
  expect(saved.status()).toBe(201);
  const comparison = await saved.json();
  expect(comparison).toMatchObject({ left: { code: shorter.code }, right: { code: longer.code }, winner: "a", reason });
  expect(comparison.id).toBeTruthy();

  const sessionPath = `/api/search-sessions/${original.session.id}/`;
  const loadSession = () => page.waitForResponse(response =>
    new URL(response.url()).pathname === sessionPath && response.request().method() === "GET");
  const rerun = loadSession();
  await ab.getByRole("button", { name: "選んだ理由で再検索" }).click();
  const applied = await (await rerun).json();
  expect(applied.session).toEqual(original.session);
  expect(applied.latest_comparison).toEqual(comparison);
  expect(applied.items.map(item => item.code)).toEqual(expectedOrder);
  expect(Object.fromEntries(applied.items.map(item => [item.code, item])))
    .toEqual(Object.fromEntries(original.items.map(item => [item.code, item])));
  expect(applied.feedback_ranking).toMatchObject({ status: "applied", axis: "duration" });
  await expect(page.locator(".search-notice")).toContainText("再生時間（実測 290 ms）");
  const cards = page.locator(".audio-card");
  await expect(cards.getByRole("heading")).toHaveText(applied.items.map(item => item.title));
  await expect(cards.first()).toContainText("配布OGGを実測 290 ms");
  await expect(cards.nth(1)).toContainText("実測 100 ms（選んだ音源との差 190 ms）");
  for (const { code, title } of [shorter, longer]) {
    const record = catalog.find(item => item.code === code);
    const card = cards.filter({ has: page.getByRole("heading", { name: title, exact: true }) });
    expect(applied.items.find(item => item.code === code)).toMatchObject({
      source: record.source, source_url: record.source_url, license: { status: "verified", ...record.license },
    });
    await expect(card.getByRole("link", { name: /公式配布ページ/ })).toHaveAttribute("href", record.source_url);
    await expect(card.getByRole("link", { name: record.license.name, exact: true }))
      .toHaveAttribute("href", record.license.license_url);
    await expect(card.getByRole("link", { name: /公式規約/ })).toHaveAttribute("href", record.license.terms_url);
  }

  const restore = loadSession();
  await page.reload();
  const restored = await (await restore).json();
  expect(restored.session).toEqual(original.session);
  expect(restored.latest_comparison).toEqual(comparison);
  expect(restored.feedback_ranking).toEqual(applied.feedback_ranking);
  expect(restored.items.map(item => item.code)).toEqual(expectedOrder);
  await expect(side("A")).toHaveValue(shorter.code);
  await expect(side("B")).toHaveValue(longer.code);
  await expect(ab.getByText(reason, { exact: true })).toBeVisible();
  await expect(cards.getByRole("heading")).toHaveText(applied.items.map(item => item.title));
  await expect(cards.first()).toContainText("配布OGGを実測 290 ms");
  console.log("Synthetic DLG-01-AB:", JSON.stringify({
    session: restored.session, comparison: restored.latest_comparison,
    order: expectedOrder, ranking: restored.feedback_ranking,
  }));
});
