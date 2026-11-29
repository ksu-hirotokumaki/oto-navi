import { useEffect, useState } from "react";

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
  const [categories, setCategories] = useState([]);
  const [kind, setKind] = useState("");
  const [category, setCategory] = useState("");
  const [query, setQuery] = useState({ kind: "", category: "" });
  const categoryChoices = categories.filter((option) => !kind || option.kind === kind);

  useEffect(() => {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 4000);
    let active = true;

    async function loadCatalog() {
      try {
        const params = new URLSearchParams();
        if (query.kind) params.set("kind", query.kind);
        if (query.category) params.set("category", query.category);
        const response = await fetch(`/api/audio-search/?${params}`, {
          signal: controller.signal,
        });
        if (!response.ok) throw new Error("Search request failed");
        const data = await response.json();
        if (!Array.isArray(data.items) || !Array.isArray(data.categories)) {
          throw new Error("Invalid search response");
        }
        if (active) {
          setCategories(data.categories);
          setResult({ status: "loaded", ...data });
        }
      } catch {
        if (active) setResult({ status: "error" });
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
  }, [query]);

  function runSearch(nextQuery) {
    setResult({ status: "loading" });
    setQuery(nextQuery);
  }

  function changeKind(event) {
    const nextKind = event.target.value;
    setKind(nextKind);
    const selectedCategory = categories.find((option) => option.code === category);
    if (nextKind && selectedCategory && selectedCategory.kind !== nextKind) setCategory("");
  }

  function submitSearch(event) {
    event.preventDefault();
    runSearch({ kind, category });
  }

  function clearFilters() {
    setKind("");
    setCategory("");
    runSearch({ kind: "", category: "" });
  }

  let resultMessage = "";
  if (result.status === "loading") {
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
          <select value={kind} onChange={changeKind}>
            <option value="">すべての種類</option>
            {Object.entries(kindLabels).map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
        </label>
        <label>
          カテゴリー
          <select value={category} onChange={(event) => setCategory(event.target.value)}>
            <option value="">すべてのカテゴリー</option>
            {categoryChoices.map((option) => (
              <option key={option.code} value={option.code}>{option.label}</option>
            ))}
          </select>
        </label>
        <div className="search-actions">
          <button type="submit">検索</button>
          <button type="button" className="secondary-button" onClick={clearFilters}>条件を解除</button>
        </div>
      </form>
      <p className="search-status" role="status" aria-atomic="true">{resultMessage}</p>
      {result.status === "error" && (
        <>
          <p role="alert">音源を読み込めませんでした。</p>
          <button type="button" onClick={() => runSearch({ ...query })}>音源を再読み込み</button>
        </>
      )}
      {result.status === "loaded" && result.items.length > 0 && (
        <ul className="audio-list">
          {result.items.map((item) => (
            <AudioCard key={item.code} item={item} matchReason={result.match_reason} />
          ))}
        </ul>
      )}
    </section>
  );
}
