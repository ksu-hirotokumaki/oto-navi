import { expect, test } from "@playwright/test";
import { join } from "node:path";

const filters = { kind: "bgm", category: "wood_mallet" };

function responseFor(page, path, method = "GET") {
  return page.waitForResponse(response => new URL(response.url()).pathname === path
    && response.request().method() === method);
}

function cardControls(page, item) {
  const card = page.locator(".audio-card").filter({
    has: page.getByRole("heading", { name: item.title, exact: true }),
  });
  return {
    card,
    play: card.getByRole("button", { name: `${item.title}を再生`, exact: true }),
    stop: card.getByRole("button", { name: `${item.title}を停止`, exact: true }),
    source: card.getByRole("link", { name: `${item.title}の公式配布ページ（${item.source}）`, exact: true }),
    license: card.getByRole("link", { name: item.license.name, exact: true }),
    terms: card.getByRole("link", { name: `${item.source}の公式規約`, exact: true }),
  };
}

for (const { width, height } of [{ width: 1280, height: 800 }, { width: 320, height: 750 }]) {
  test.describe(`${width} CSS px`, () => {
    test.use({ viewport: { width, height } });

    test("AC-08 navigates from search to playback, evidence and comparison by keyboard", async ({
      page, context, baseURL,
    }) => {
      const origin = new URL(baseURL).origin;
      const blocked = [];
      await context.route("**/*", route => {
        const url = route.request().url();
        if (new URL(url).origin === origin) return route.continue();
        blocked.push(url);
        return route.abort("blockedbyclient");
      });
      const agentRequests = [];
      page.on("request", request => {
        if (new URL(request.url()).pathname === "/api/search-agent/") agentRequests.push(request.method());
      });
      const cdp = await context.newCDPSession(page);
      await page.goto("/");
      expect(await page.evaluate(() => innerWidth)).toBe(width);
      let frame = 0;
      async function focusMark(target, label) {
        await expect(target, label).toBeFocused();
        const readIndicator = () => target.evaluate(element => {
          const bounds = element.getBoundingClientRect();
          const style = getComputedStyle(element);
          const outline = parseFloat(style.outlineWidth) + parseFloat(style.outlineOffset);
          return {
            visible: element.matches(":focus-visible"),
            outlined: style.outlineStyle === "solid" && parseFloat(style.outlineWidth) >= 2,
            onScreen: bounds.top - outline >= -1
              && bounds.bottom + outline <= document.documentElement.clientHeight + 1,
          };
        });
        await expect.poll(readIndicator, { message: label }).toEqual({ visible: true, outlined: true, onScreen: true });
        if (process.env.OTONAVI_QA_VISUAL_DIR) {
          const number = String(++frame).padStart(2, "0");
          const file = `${number}-${label}.png`;
          await page.screenshot({ path: join(process.env.OTONAVI_QA_VISUAL_DIR, String(width), file) });
          console.log(`[AC-08 visual] ${width} ${file} ${JSON.stringify(await target.boundingBox())}`);
        }
      }
      async function tabTo(target, label, key = "Tab") {
        await page.keyboard.press(key);
        await focusMark(target, label);
      }
      async function typeOptionCharacter(character) {
        // Send a character key event to Chrome's native select typeahead.
        await cdp.send("Input.dispatchKeyEvent", {
          type: "char", text: character, unmodifiedText: character, key: character,
        });
      }

      const kind = page.getByRole("combobox", { name: "音の種類", exact: true });
      const category = page.getByRole("combobox", { name: "カテゴリー", exact: true });
      const preference = page.getByRole("textbox", { name: "希望（自由入力・任意）", exact: true });
      const search = page.getByRole("button", { name: "検索", exact: true });
      await expect(search).toBeEnabled();
      await tabTo(kind, "kind");
      await page.keyboard.press("b");
      await expect(kind).toHaveValue(filters.kind);
      await tabTo(category, "category");
      await typeOptionCharacter("木");
      await expect(category).toHaveValue(filters.category);
      await tabTo(preference, "preference");
      await page.keyboard.insertText("木琴");
      await expect(preference).toHaveValue("木琴");
      await tabTo(search, "search");
      const clarification = responseFor(page, "/api/search-clarification/", "POST");
      const creation = responseFor(page, "/api/search-sessions/", "POST");
      await page.keyboard.press("Enter");
      const clarified = await clarification;
      expect(clarified.status()).toBe(200);
      expect(clarified.request().postDataJSON()).toEqual({
        ...filters, preference: "木琴", use_model: false,
      });
      expect(await clarified.json()).toMatchObject({ action: "search", filters });
      const created = await creation;
      expect(created.status()).toBe(201);
      const result = await created.json();
      expect(result.session).toMatchObject(filters);
      expect(result.items.map(({ code }) => code)).toEqual(["B01", "B02"]);
      await expect(page.locator(".audio-list").getByRole("heading", { level: 3 }))
        .toHaveText(result.items.map(({ title }) => title));
      await focusMark(search, "after-search");
      await tabTo(preference, "back-to-preference", "Shift+Tab");
      await tabTo(search, "back-to-search");
      await tabTo(page.getByRole("button", { name: "AIに条件を相談" }), "consult");
      await tabTo(page.getByRole("button", { name: "条件を解除" }), "clear");
      await tabTo(page.getByRole("button", { name: "新しい探索" }), "new-search");

      const [first, second] = result.items.map(item => cardControls(page, item));
      const catalog = await page.evaluate(async () => {
        const response = await fetch("/_qa/catalog");
        if (!response.ok) throw new Error("The fixture catalog could not be read");
        return response.json();
      });
      async function playAndStop(controls, item, key) {
        const preview = responseFor(page, `/api/audio-items/${item.code}/preview/`);
        await page.keyboard.press(key);
        expect((await preview).status()).toBe(200);
        await expect(controls.card.getByRole("status")).toHaveText("再生中");
        await focusMark(controls.stop, `${item.code}-stop`);
        await page.keyboard.press(key);
        await expect(controls.card.getByRole("status")).toBeEmpty();
        await focusMark(controls.play, `${item.code}-stopped`);
      }
      async function cardLinks(controls, item) {
        const record = catalog.find(({ code }) => code === item.code);
        await tabTo(controls.source, `${item.code}-source`);
        await expect(controls.source).toHaveAttribute("href", record.source_url);
        await tabTo(controls.license, `${item.code}-license`);
        await tabTo(controls.terms, `${item.code}-terms`);
      }

      await tabTo(first.play, "B01-play");
      await playAndStop(first, result.items[0], "Enter");
      await cardLinks(first, result.items[0]);
      await tabTo(second.play, "B02-play");
      await playAndStop(second, result.items[1], "Space");
      await tabTo(first.terms, "reverse-B01-terms", "Shift+Tab");
      await tabTo(first.license, "reverse-B01-license", "Shift+Tab");
      await tabTo(first.source, "reverse-B01-source", "Shift+Tab");
      await tabTo(first.play, "reverse-B01-play", "Shift+Tab");
      await tabTo(first.source, "forward-B01-source");
      await tabTo(first.license, "forward-B01-license");
      await tabTo(first.terms, "forward-B01-terms");
      await tabTo(second.play, "forward-B02-play");
      await cardLinks(second, result.items[1]);
      await tabTo(page.getByRole("textbox", { name: "試聴後の感想" }), "listening");
      await tabTo(page.getByRole("button", { name: "感想を送る" }), "listening-submit");

      const compare = page.getByRole("region", { name: "A/B比較" });
      const left = compare.getByRole("combobox", { name: "Aの音源" });
      const right = compare.getByRole("combobox", { name: "Bの音源" });
      await tabTo(left, "comparison-left");
      await typeOptionCharacter("穏");
      await expect(left).toHaveValue("B02");
      await tabTo(right, "comparison-right");
      await typeOptionCharacter("穏");
      await expect(right).toHaveValue("B01");
      await tabTo(compare.getByRole("button", { name: `Aの${result.items[1].title}を再生` }), "comparison-play-left");
      await tabTo(compare.getByRole("button", { name: `Bの${result.items[0].title}を再生` }), "comparison-play-right");
      const leftChoice = compare.getByRole("radio", { name: /^A\s/ });
      const rightChoice = compare.getByRole("radio", { name: /^B\s/ });
      await tabTo(leftChoice, "comparison-choose-A");
      await page.keyboard.press("Space");
      await expect(leftChoice).toBeChecked();
      await tabTo(rightChoice, "comparison-choose-B", "ArrowRight");
      await expect(rightChoice).toBeChecked();
      await expect(leftChoice).not.toBeChecked();
      const reason = compare.getByRole("textbox", { name: "選んだ理由" });
      const save = compare.getByRole("button", { name: "選択と理由を保存" });
      await tabTo(reason, "comparison-reason");
      await page.keyboard.insertText("会場の雰囲気に合う");
      await expect(reason).toHaveValue("会場の雰囲気に合う");
      await tabTo(rightChoice, "reverse-comparison-choice", "Shift+Tab");
      await tabTo(reason, "forward-comparison-reason");
      await tabTo(save, "comparison-save");
      const saved = responseFor(page, `/api/search-sessions/${result.session.id}/comparisons/`, "POST");
      await page.keyboard.press("Enter");
      const response = await saved;
      expect(response.status()).toBe(201);
      const comparison = await response.json();
      expect(comparison).toMatchObject({
        left: { code: "B02", title: result.items[1].title },
        right: { code: "B01", title: result.items[0].title },
        winner: "b", reason: "会場の雰囲気に合う",
      });
      const record = compare.locator(".comparison-record");
      await expect(record.getByText(`A：${comparison.left.title}`, { exact: true })).toBeVisible();
      await expect(record.getByText(`B：${comparison.right.title}`, { exact: true })).toBeVisible();
      await expect(record.getByText(`選択：B　${comparison.right.title}`, { exact: true })).toBeVisible();
      await expect(record.getByText(comparison.reason, { exact: true })).toBeVisible();
      await focusMark(save, "after-save");
      await tabTo(compare.getByRole("button", { name: "選んだ理由で再検索" }), "comparison-rerank");
      await tabTo(save, "reverse-comparison-save", "Shift+Tab");
      expect(agentRequests).toEqual([]);
      expect(blocked).toEqual([]);
    });
  });
}
