import { useEffect, useState } from "react";
import { loadSearch, rememberSearch, savedSearchId, saveSearch } from "./searchApi.js";

const kindLabels = { bgm: "BGM", sfx: "効果音" };

function AudioCard({ item, matchReason }) {
  const { license } = item;
  return (
    <li className="audio-card">
      <p className="kind">{[kindLabels[item.kind], item.category_label].filter(Boolean).join(" · ")}</p>
      <h3>{item.title}</h3>
      {matchReason && <p className="match-reason">{matchReason.label}</p>}
      <dl>
        <dt>配布元</dt>
        <dd>
          {item.source_url ? (
            <a href={item.source_url} aria-label={`${item.title}の公式配布ページ（${item.source}）`}>
              {item.source}
            </a>
          ) : item.source}
        </dd>
        <dt>制作者</dt>
        <dd>{item.creator || "要確認"}</dd>
        {license.status === "verified" && (
          <>
            <dt>ライセンス</dt>
            <dd><a href={license.license_url}>{license.name}</a></dd>
            <dt>利用規約</dt>
            <dd><a href={license.terms_url}>{item.source}の公式規約</a></dd>
            <dt>確認日</dt>
            <dd><time dateTime={license.checked_at}>{license.checked_at}</time></dd>
            <dt className="credit-label">クレジット表記例</dt>
            <dd className="credit">{license.credit}</dd>
          </>
        )}
      </dl>
      {license.status === "needs_review" && (
        <p className="review-note"><strong>利用条件は要確認</strong>。{license.reason}</p>
      )}
    </li>
  );
}

export default function AudioCatalog() {
  const [result, setResult] = useState({ status: "loading" });
  const [kind, setKind] = useState("");
  const [category, setCategory] = useState("");
  const [job, setJob] = useState(() => ({ type: "load", id: savedSearchId() }));
  const pending = result.status === "loading";
  const canSearch = Boolean(result.items) && !pending;
  const categories = result.categories ?? [];
  const categoryChoices = categories.filter((option) => !kind || option.kind === kind);

  useEffect(() => {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 4000);
    let active = true;

    async function loadCatalog() {
      try {
        const data = job.type === "save"
          ? await saveSearch(job, controller.signal)
          : await loadSearch(job.id, controller.signal);
        if (active) {
          rememberSearch(data.session?.id);
          setKind(data.session?.kind ?? "");
          setCategory(data.session?.category ?? "");
          setResult({ status: "loaded", ...data });
        }
      } catch (error) {
        if (active) setResult((previous) => ({
          ...previous,
          status: "error",
          errorStatus: error.status,
        }));
      } finally {
        window.clearTimeout(timeout);
      }
    }

    void loadCatalog();
    return () => {
      active = false;
      window.clearTimeout(timeout);
      controller.abort();
    };
  }, [job]);

  function run(nextJob) {
    if (pending) return;
    setResult((previous) => ({ ...previous, status: "loading" }));
    setJob(nextJob);
  }

  function runSearch(filters) {
    const session = result.session;
    const retryingCreate = job.type === "save" && !job.session
      && job.filters.kind === filters.kind && job.filters.category === filters.category;
    const id = session?.id ?? (retryingCreate ? job.id : window.crypto.randomUUID());
    run({ type: "save", id, session, filters });
  }

  function changeKind(event) {
    const nextKind = event.target.value;
    setKind(nextKind);
    const selectedCategory = categories.find((option) => option.code === category);
    if (nextKind && selectedCategory && selectedCategory.kind !== nextKind) setCategory("");
  }

  function submitSearch(event) {
    event.preventDefault();
    if (canSearch) runSearch({ kind, category });
  }

  function clearFilters() {
    if (!canSearch) return;
    if (result.session) runSearch({ kind: "", category: "" });
    else run({ type: "load", id: null });
  }

  const restoreRequired = result.errorStatus === 409 || result.errorStatus === 404;
  let resultMessage = "";
  if (pending) {
    resultMessage = "音源を読み込んでいます。";
  } else if (result.status === "loaded") {
    if (result.items.length) {
      resultMessage = `${result.items.length}件の音源`;
    } else if (result.empty_reason === "no_matches") {
      resultMessage = "条件に合う音源はありません。条件を変更するか、解除してください。";
    } else {
      resultMessage = "登録されている音源はありません。";
    }
  }

  return (
    <section aria-labelledby="catalog-heading">
      <h2 id="catalog-heading">音源カタログ</h2>
      <form className="search-form" onSubmit={submitSearch}>
        <label>
          音の種類
          <select value={kind} onChange={changeKind} disabled={!canSearch}>
            <option value="">すべての種類</option>
            {Object.entries(kindLabels).map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
        </label>
        <label>
          カテゴリー
          <select
            value={category}
            onChange={(event) => setCategory(event.target.value)}
            disabled={!canSearch}
          >
            <option value="">すべてのカテゴリー</option>
            {categoryChoices.map((option) => (
              <option key={option.code} value={option.code}>{option.label}</option>
            ))}
          </select>
        </label>
        <div className="search-actions">
          <button type="submit" aria-disabled={!canSearch}>検索</button>
          <button type="button" className="secondary-button" onClick={clearFilters} aria-disabled={!canSearch}>
            条件を解除
          </button>
          <button
            type="button"
            className="secondary-button"
            onClick={() => {
              if (result.session) run({ type: "load", id: null });
            }}
            aria-disabled={pending || !result.session}
          >
            新しい探索
          </button>
        </div>
      </form>
      <p className="search-status" role="status" aria-atomic="true">{resultMessage}</p>
      {result.status === "error" && (
        <>
          <p role="alert">
            {restoreRequired
              ? "探索条件が変わりました。保存済みの条件を読み直してください。"
              : "音源を読み込めませんでした。"}
          </p>
          <button
            type="button"
            onClick={() => run(restoreRequired ? { type: "load", id: job.id } : { ...job })}
          >
            {restoreRequired ? "保存済みの条件を読み込む" : "音源を再読み込み"}
          </button>
        </>
      )}
      {result.items?.length > 0 && (
        <ul className="audio-list">
          {result.items.map((item) => (
            <AudioCard key={item.code} item={item} matchReason={result.match_reason} />
          ))}
        </ul>
      )}
    </section>
  );
}
