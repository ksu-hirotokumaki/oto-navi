import { expect, test } from "@playwright/test";

const agentPath = "/api/search-agent/";
const fallbackText = "手動検索の案内を確認";
const interruptedText = "Agentへの通信中断を確認";
const scenarios = [
  {
    kind: "bgm", category: "wood_mallet",
    direct: "会場で流す木琴のBGM",
    preference: "ピアノの音は避けたい。".padEnd(200, "音"),
    question: "どんな場面で使う音を探していますか？", answer: "会場で使います",
    codes: ["B01", "B02"], preview: "B01", listening: "もう少しゆっくり",
  },
  {
    kind: "sfx", category: "button",
    direct: "確認ボタンを押したときの効果音",
    preference: "ボタン操作の音",
    question: "選択済みの検索条件を変更しますか？", answer: "はい",
    codes: ["CAT2-S01", "CAT2-S02", "CAT2-S03", "CAT2-S04", "S03", "S04", "S05", "S06"],
    preview: "CAT2-S03", listening: "発表で使う効果音の試聴",
  },
];

function controls(page) {
  return {
    kind: page.getByRole("combobox", { name: "音の種類", exact: true }),
    category: page.getByRole("combobox", { name: "カテゴリー", exact: true }),
    preference: page.getByRole("textbox", { name: "希望（自由入力・任意）", exact: true }),
    answer: page.getByRole("textbox", { name: "質問への回答", exact: true }),
    submit: page.getByRole("button", { name: "検索", exact: true }),
    agent: page.getByRole("button", { name: "AIに条件を相談", exact: true }),
    continue: page.getByRole("button", { name: "回答して続ける", exact: true }),
    manual: page.getByRole("button", { name: "手動検索に戻る", exact: true }),
    comparison: page.getByRole("region", { name: "A/B比較" }),
    history: page.getByRole("list", { name: "試聴後の会話履歴" }),
    status: page.locator(".search-status").first(),
  };
}

function card(page, title) {
  return page.locator(".audio-card").filter({ has: page.getByRole("heading", { name: title, exact: true }) });
}

async function setup(page, scenario) {
  await page.goto("/");
  const ui = controls(page);
  await expect(ui.submit).toBeEnabled();
  await ui.kind.selectOption(scenario.kind);
  await ui.category.selectOption(scenario.category);
  const response = await page.request.get("/_qa/catalog");
  expect(response.ok()).toBeTruthy();
  const catalog = await response.json();
  expect(catalog).toHaveLength(16);
  const expected = catalog.filter(({ kind, category }) => kind === scenario.kind && category === scenario.category);
  expect(expected.map(({ code }) => code)).toEqual(scenario.codes);
  return { ui, expected };
}

function agentResponse(page) {
  return page.waitForResponse(response => new URL(response.url()).pathname === agentPath
    && response.request().method() === "POST");
}

async function mockCalls(page) {
  const response = await page.request.get("/_qa/agent-calls");
  expect(response.ok()).toBeTruthy();
  return response.json();
}

async function expectFilters(ui, { kind, category }) {
  await expect(ui.kind).toHaveValue(kind);
  await expect(ui.category).toHaveValue(category);
}

async function expectCandidates(page, records) {
  const headings = page.locator(".audio-list").getByRole("heading", { level: 3 });
  await expect(headings).toHaveCount(records.length);
  for (const record of records) {
    await expect(card(page, record.title).getByRole("heading")).toBeVisible();
  }
}

function sessionId(page) {
  return page.evaluate(() => sessionStorage.getItem("otonavi.searchSessionId"));
}

async function session(page) {
  const id = await sessionId(page);
  expect(id).toBeTruthy();
  const response = await page.request.get(`/api/search-sessions/${id}/`);
  expect(response.ok()).toBeTruthy();
  return response.json();
}

async function saveComparison(page, left, reason) {
  const { comparison } = controls(page);
  await comparison.getByRole("radio", { name: /^A/ }).check();
  await comparison.getByRole("textbox", { name: "選んだ理由" }).fill(reason);
  const response = page.waitForResponse(reply => reply.request().method() === "POST"
    && new URL(reply.url()).pathname.endsWith("/comparisons/"));
  await comparison.getByRole("button", { name: "選択と理由を保存" }).click();
  const saved = await response;
  expect(saved.status()).toBe(201);
  expect((await saved.json()).left.code).toBe(left);
  await expect(comparison.getByText(reason, { exact: true })).toBeVisible();
}

async function saveListening(page, text) {
  await page.getByRole("textbox", { name: "試聴後の感想" }).fill(text);
  await page.getByRole("button", { name: "感想を送る" }).click();
  await expect(controls(page).history).toContainText(text);
}

async function expectHistory(page, initial, reason, listening) {
  const ui = controls(page);
  await expect(ui.comparison.getByText(reason, { exact: true })).toBeVisible();
  await expect(ui.history).toContainText(listening);
  const saved = await session(page);
  expect(saved.session).toEqual(initial.session);
  expect(saved.latest_comparison).toEqual(initial.latest_comparison);
  expect(saved.listening_history).toEqual(initial.listening_history);
}

async function playAndStop(page, record, fromKeyboard = false) {
  const candidate = card(page, record.title);
  const play = candidate.getByRole("button", { name: `${record.title}を再生`, exact: true });
  const stop = candidate.getByRole("button", { name: `${record.title}を停止`, exact: true });
  const response = page.waitForResponse(reply => new URL(reply.url()).pathname === `/api/audio-items/${record.code}/preview/`);
  if (fromKeyboard) {
    await tabTo(page, play);
    await page.keyboard.press("Enter");
  } else {
    await play.click();
  }
  expect((await response).ok()).toBeTruthy();
  await expect(candidate.getByRole("status")).toHaveText("再生中");
  if (fromKeyboard) {
    await expect(stop).toBeFocused();
    await page.keyboard.press("Enter");
  } else {
    await stop.click();
  }
  await expect(play).toBeVisible();
  await expect(candidate.getByRole("status")).toBeEmpty();
}

async function tabTo(page, target, key = "Tab") {
  for (let step = 0; step < 40; step++) {
    if (await target.evaluate(element => element === document.activeElement)) return;
    await page.keyboard.press(key);
  }
  await expect(target).toBeFocused();
}

function inputAppearance(input) {
  return input.evaluate(element => {
    const style = getComputedStyle(element);
    return {
      boxSizing: style.boxSizing,
      minHeight: style.minHeight,
      padding: style.padding,
      border: style.border,
      borderRadius: style.borderRadius,
      color: style.color,
      backgroundColor: style.backgroundColor,
      font: style.font,
    };
  });
}

test.beforeEach(async ({ context, baseURL }) => {
  const origin = new URL(baseURL).origin;
  await context.route("**/*", route => new URL(route.request().url()).origin === origin
    ? route.continue()
    : route.abort("blockedbyclient"));
});

for (const scenario of scenarios) {
  test(`QA-01-1 ${scenario.kind} consultation, catalog evidence and playback`, async ({ page }) => {
    const { ui, expected } = await setup(page, scenario);
    await ui.preference.fill(scenario.direct);
    const response = agentResponse(page);
    await ui.agent.click();
    const reply = await response;
    expect(reply.status()).toBe(200);
    const decision = await reply.json();
    expect(decision.action).toBe("search");
    expect(decision.filters).toEqual({ kind: scenario.kind, category: scenario.category });
    expect(decision.results.items.map(({ code }) => code)).toEqual(scenario.codes);
    expect(reply.request().postDataJSON()).toEqual({ ...decision.filters, preference: scenario.direct });
    await expectFilters(ui, scenario);
    await expectCandidates(page, expected);
    for (const record of expected) {
      const candidate = card(page, record.title);
      const item = decision.results.items.find(({ code }) => code === record.code);
      expect([item.kind, item.category]).toEqual([record.kind, record.category]);
      await expect(candidate.locator(".kind")).toHaveText(`${record.kind_label} · ${record.category_label}`);
      await expect(candidate.getByRole("link", { name: /公式配布ページ|制作記録/ }))
        .toHaveAttribute("href", record.source_url);
      if (record.license) {
        await expect(candidate.getByRole("link", { name: record.license.name, exact: true }))
          .toHaveAttribute("href", record.license.license_url);
        await expect(candidate.getByRole("link", { name: `${record.source}の公式規約`, exact: true }))
          .toHaveAttribute("href", record.license.terms_url);
        await expect(candidate.locator("time")).toHaveText(record.license.checked_at);
      } else {
        await expect(candidate.getByRole("link", { name: /公式規約/ })).toHaveCount(0);
      }
    }
    await playAndStop(page, expected.find(({ code }) => code === scenario.preview));
  });

  test(`QA-01-2 ${scenario.kind} follow-up preserves preference and history`, async ({ page }) => {
    const { ui, expected } = await setup(page, scenario);
    await ui.submit.click();
    const reason = "保存済みの比較理由";
    await saveComparison(page, scenario.preview, reason);
    await saveListening(page, scenario.listening);
    const initial = await session(page);
    const callsBefore = (await mockCalls(page)).length;
    await ui.preference.fill(scenario.preference);
    await ui.agent.click();
    const question = page.getByRole("heading", { name: scenario.question, exact: true });
    await expect(question).toBeFocused();
    await expect(ui.preference).toHaveValue(scenario.preference);
    await expectFilters(ui, scenario);
    await expectHistory(page, initial, reason, scenario.listening);

    await ui.answer.fill(scenario.answer);
    const response = agentResponse(page);
    await ui.continue.click();
    const reply = await response;
    expect(reply.status()).toBe(200);
    const decision = await reply.json();
    expect(decision.action).toBe("search");
    const filters = { kind: scenario.kind, category: scenario.category };
    const followUp = { question: scenario.question, answer: scenario.answer };
    expect(reply.request().postDataJSON()).toEqual({ ...filters, preference: scenario.preference, follow_up: followUp });
    expect((await mockCalls(page)).slice(callsBefore)).toEqual([
      { filters, preference: scenario.preference },
      { filters, preference: scenario.preference, follow_up: followUp },
    ]);
    expect(decision.results.items.map(({ code }) => code)).toEqual(scenario.codes);
    await expect(ui.preference).toHaveValue("");
    await expect(question).toHaveCount(0);
    await expectCandidates(page, expected);
    await expectFilters(ui, scenario);
    await expectHistory(page, initial, reason, scenario.listening);
  });
}

test("QA-01-3 API fallback, browser abort, manual preview and reload", async ({ page }) => {
  const scenario = scenarios[0];
  const { ui, expected } = await setup(page, scenario);
  const preview = expected.find(({ code }) => code === scenario.preview);
  await ui.submit.click();
  const reason = "最初の比較記録";
  await saveComparison(page, scenario.preview, reason);
  await saveListening(page, scenario.listening);
  const initial = await session(page);
  const callsBefore = (await mockCalls(page)).length;

  await ui.preference.fill(fallbackText);
  const response = agentResponse(page);
  await ui.agent.click();
  const reply = await response;
  expect(reply.status()).toBe(200);
  const fallback = await reply.json();
  expect(fallback).toMatchObject({ action: "fallback", reason: "unavailable" });
  await expect(ui.status).toContainText(fallback.message);
  await expect(ui.preference).toHaveValue(fallbackText);
  await expectFilters(ui, scenario);
  await expectHistory(page, initial, reason, scenario.listening);
  await ui.manual.click();
  await expect(ui.submit).toBeFocused();
  await expect(ui.preference).toHaveValue(fallbackText);
  await expectFilters(ui, scenario);
  await ui.preference.fill("");
  await ui.submit.click();
  await expect(ui.submit).toBeEnabled();
  await expectHistory(page, initial, reason, scenario.listening);
  await playAndStop(page, preview);

  await ui.preference.fill(interruptedText);
  const fail = page.waitForEvent("requestfailed", { predicate: request => new URL(request.url()).pathname === agentPath });
  await page.route(`**${agentPath}`, route => route.abort("connectionreset"), { times: 1 });
  await ui.agent.click();
  expect((await fail).postDataJSON()).toMatchObject({ preference: interruptedText });
  await expect(ui.status).toContainText("AIとの通信に失敗しました。");
  await expect(ui.preference).toHaveValue(interruptedText);
  await expectFilters(ui, scenario);
  expect((await mockCalls(page)).slice(callsBefore).map(call => call.preference)).toEqual([fallbackText]);
  await expectHistory(page, initial, reason, scenario.listening);
  await ui.manual.click();
  await expect(ui.submit).toBeFocused();
  await expect(ui.preference).toHaveValue(interruptedText);
  await expectFilters(ui, scenario);
  await ui.preference.fill("");
  await ui.submit.click();
  await expect(ui.submit).toBeEnabled();
  await expectHistory(page, initial, reason, scenario.listening);
  await playAndStop(page, preview);
  // Keep the first selection even if the history reorders the displayed candidates.
  await ui.comparison.getByRole("combobox", { name: "Aの音源" }).selectOption(scenario.preview);
  await saveComparison(page, scenario.preview, "手動復帰後の比較記録");
  const saved = await session(page);
  expect(saved.session).toEqual(initial.session);
  await page.reload();
  await expectFilters(ui, scenario);
  await expectHistory(page, saved, "手動復帰後の比較記録", scenario.listening);
});

const agentFailures = [
  { preference: "AC-07の未設定を確認", reason: "unavailable" },
  { preference: "AC-07の429を確認", reason: "rate_limited" },
  { preference: "AC-07のタイムアウトを確認", reason: "timeout" },
  { preference: "AC-07の不正応答を確認", reason: "invalid_response" },
];

for (const { preference, reason } of agentFailures) {
  test(`AC-07 ${reason} preserves the search and allows manual playback`, async ({ page, baseURL }) => {
    const scenario = scenarios[0];
    const { ui, expected } = await setup(page, scenario);
    const filters = { kind: scenario.kind, category: scenario.category };
    const comparisonReason = "AC-07の保存済み比較";
    await ui.submit.click();
    await saveComparison(page, scenario.preview, comparisonReason);
    await saveListening(page, scenario.listening);
    const initial = await session(page);
    expect(initial.session).toMatchObject({ ...filters, id: expect.any(String), revision: expect.any(Number) });
    expect(initial.items.map(({ code }) => code)).toEqual(["B02", "B01"]);
    expect(initial.latest_comparison.reason).toBe(comparisonReason);
    expect(initial.listening_history).toHaveLength(1);

    const expectRetainedSearch = async () => {
      await expectFilters(ui, scenario);
      await expect(page.locator(".audio-list").getByRole("heading", { level: 3 }))
        .toHaveText(initial.items.map(({ title }) => title));
      await expect(ui.comparison.getByText(comparisonReason, { exact: true })).toBeVisible();
      await expect(ui.history).toContainText(scenario.listening);
      expect(await session(page)).toEqual(initial);
    };

    const callsBefore = (await mockCalls(page)).length;
    if (reason === "unavailable") {
      await page.route(new URL(agentPath, baseURL).href, route => route.continue({
        headers: { ...route.request().headers(), "X-OtoNavi-QA-Unconfigured-Agent": "1" },
      }), { times: 1 });
    }
    await ui.preference.fill(preference);
    const response = agentResponse(page);
    await ui.agent.click();
    const reply = await response;
    expect(reply.status()).toBe(200);
    expect(reply.request().postDataJSON()).toEqual({ ...filters, preference });
    const fallback = await reply.json();
    expect(fallback).toMatchObject({ action: "fallback", reason, filters });
    expect((await mockCalls(page)).slice(callsBefore)).toEqual(
      reason === "unavailable" ? [] : [{ filters, preference }],
    );
    await expect(ui.status).toContainText("AIの相談を続けられませんでした。現在の条件を使って手動検索を続けられます。");
    await expect(ui.preference).toHaveValue(preference);
    await expectRetainedSearch();

    await ui.manual.click();
    await expect(ui.submit).toBeFocused();
    await expect(ui.manual).toHaveCount(0);
    await expect(ui.preference).toHaveValue(preference);
    await expectRetainedSearch();

    await ui.preference.fill("");
    const manualResponse = page.waitForResponse(response => response.request().method() === "GET"
      && new URL(response.url()).pathname === `/api/search-sessions/${initial.session.id}/`);
    await ui.submit.click();
    const manualReply = await manualResponse;
    expect(manualReply.status()).toBe(200);
    expect(await manualReply.json()).toEqual(initial);
    await expect(ui.submit).toBeEnabled();
    await expectRetainedSearch();
    await playAndStop(page, expected.find(({ code }) => code === scenario.preview));
  });
}

for (const viewport of [{ width: 1280, height: 800 }, { width: 320, height: 750 }]) {
  test.describe(`QA-01-4 / UI-01 keyboard flow at ${viewport.width}px`, () => {
    test.use({ viewport });

    test("consult, answer, play, stop and return without horizontal scrolling", async ({ page }) => {
      const scenario = scenarios[0];
      const { ui, expected } = await setup(page, scenario);
      const noHorizontalScroll = async () => {
        const size = await page.evaluate(() => ({
          width: innerWidth,
          client: document.documentElement.clientWidth,
          scroll: document.documentElement.scrollWidth,
        }));
        expect(size.width).toBe(viewport.width);
        expect(size.scroll).toBe(size.client);
      };
      await tabTo(page, ui.preference);
      await page.keyboard.insertText(scenario.preference);
      await expect(ui.preference).toHaveValue(scenario.preference);
      const searchInputStyle = await inputAppearance(ui.preference);
      await expect(ui.preference).toHaveCSS("outline-style", "solid");
      await noHorizontalScroll();
      await tabTo(page, ui.agent);
      await page.keyboard.press("Enter");
      const question = page.getByRole("heading", { name: scenario.question, exact: true });
      await expect(question).toBeFocused();
      await expect(question).toHaveCSS("outline-style", "solid");
      await noHorizontalScroll();
      await page.keyboard.press("Tab");
      await expect(ui.answer).toBeFocused();
      await expect(ui.answer).toHaveCSS("outline-style", "solid");
      await expect(ui.answer).toHaveAttribute("maxlength", "200");
      await expect(ui.answer).toHaveAttribute("required", "");
      expect(await inputAppearance(ui.answer)).toEqual(searchInputStyle);
      await expect(ui.continue).toHaveAttribute("aria-disabled", "true");
      const callsBeforeBlankAnswer = await mockCalls(page);
      await page.keyboard.insertText(" ");
      await page.keyboard.press("Tab");
      await expect(ui.continue).toBeFocused();
      await page.keyboard.press("Enter");
      await expect(question).toBeVisible();
      expect(await mockCalls(page)).toEqual(callsBeforeBlankAnswer);
      await page.keyboard.press("Shift+Tab");
      await expect(ui.answer).toBeFocused();
      await page.keyboard.insertText(scenario.answer);
      await noHorizontalScroll();
      await page.keyboard.press("Tab");
      await expect(ui.continue).toBeFocused();
      await expect(ui.continue).toHaveAttribute("aria-disabled", "false");
      const response = agentResponse(page);
      await page.keyboard.press("Enter");
      const reply = await response;
      expect(reply.status()).toBe(200);
      expect(reply.request().postDataJSON().follow_up).toEqual({
        question: scenario.question, answer: scenario.answer,
      });
      await expect(ui.preference).toHaveValue("");
      await expectCandidates(page, expected);
      await noHorizontalScroll();
      await playAndStop(page, expected.find(({ code }) => code === scenario.preview), true);

      await tabTo(page, ui.preference, "Shift+Tab");
      await page.keyboard.insertText(fallbackText);
      await tabTo(page, ui.agent);
      await page.keyboard.press("Enter");
      await expect(ui.status).toContainText("現在の条件を使って手動検索を続けられます。");
      await noHorizontalScroll();
      await tabTo(page, ui.manual);
      await page.keyboard.press("Enter");
      await expect(ui.submit).toBeFocused();
      await expect(ui.preference).toHaveValue(fallbackText);
      await expectFilters(ui, scenario);
      await noHorizontalScroll();
    });
  });
}
