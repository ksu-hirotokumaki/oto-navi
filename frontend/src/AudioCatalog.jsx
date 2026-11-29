import { useEffect, useState } from "react";

function AudioCard({ item }) {
  const { license } = item;
  return (
    <li className="audio-card">
      <p className="kind">{item.kind === "bgm" ? "BGM" : "効果音"}</p>
      <h3>{item.title}</h3>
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
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 4000);
    let active = true;

    async function loadCatalog() {
      try {
        const response = await fetch("/api/audio-items/", { signal: controller.signal });
        if (!response.ok) throw new Error("Catalog request failed");
        const items = await response.json();
        if (!Array.isArray(items)) throw new Error("Invalid catalog response");
        if (active) setResult({ status: "loaded", items });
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
  }, [attempt]);

  function retry() {
    setResult({ status: "loading" });
    setAttempt((value) => value + 1);
  }

  return (
    <section aria-labelledby="catalog-heading">
      <h2 id="catalog-heading">音源カタログ</h2>
      {result.status === "loading" && <p role="status">音源を読み込んでいます。</p>}
      {result.status === "error" && (
        <>
          <p role="alert">音源を読み込めませんでした。</p>
          <button type="button" onClick={retry}>音源を再読み込み</button>
        </>
      )}
      {result.status === "loaded" && (
        result.items.length ? (
          <ul className="audio-list">
            {result.items.map((item) => <AudioCard key={item.code} item={item} />)}
          </ul>
        ) : <p role="status">登録されている音源はありません。</p>
      )}
    </section>
  );
}
