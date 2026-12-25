import { kindLabels } from "./catalogTypes";
import type { AudioItem, PreviewState } from "./catalogTypes";

type AudioCardProps = {
  item: AudioItem;
  matchReason?: { label: string } | null;
  feedbackReason?: string;
  preview: PreviewState | null;
  togglePreview: (item: AudioItem) => void;
};

export default function AudioCard({
  item, matchReason, feedbackReason, preview, togglePreview,
}: AudioCardProps) {
  const { license } = item;
  const demoOnly = license.status === "demo_only";
  const active = preview?.status === "loading" || preview?.status === "playing";
  const label = active ? "停止" : "再生";
  return (
    <li className="audio-card">
      <p className="kind">{[kindLabels[item.kind], item.category_label].filter(Boolean).join(" · ")}</p>
      <h3>{item.title}</h3>
      {matchReason && <p className="match-reason">{matchReason.label}</p>}
      {feedbackReason && <p className="match-reason">{feedbackReason}</p>}
      <div className="audio-preview">
        {item.preview_url ? (
          <>
            <button type="button" aria-label={`${item.title}を${label}`} onClick={() => togglePreview(item)}>
              {label}
            </button>
            <p className="preview-status" role="status">
              {preview?.status === "loading" && "音源を読み込んでいます。"}
              {preview?.status === "playing" && "再生中"}
              {preview?.status === "error" && preview.message}
            </p>
          </>
        ) : <p>ローカル試聴の準備中</p>}
      </div>
      <dl>
        <dt>{demoOnly ? "制作元" : "配布元"}</dt>
        <dd>
          {item.source_url ? (
            <a
              href={item.source_url}
              aria-label={demoOnly
                ? `${item.title}の制作記録`
                : `${item.title}の公式配布ページ（${item.source}）`}
            >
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
      {demoOnly && (
        <p className="review-note"><strong>授業デモ用</strong>。{license.reason}</p>
      )}
      {license.status === "needs_review" && (
        <p className="review-note"><strong>利用条件は要確認</strong>。{license.reason}</p>
      )}
    </li>
  );
}
