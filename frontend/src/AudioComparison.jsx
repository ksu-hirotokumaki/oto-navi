import { useEffect, useRef, useState } from "react";
import { saveComparison } from "./searchApi.js";

function ComparisonSound({ item, side, preview, togglePreview }) {
  const state = preview?.code === item.code ? preview : null;
  const label = state?.status === "loading" || state?.status === "playing" ? "停止" : "再生";
  return (
    <div className="comparison-sound">
      <button
        type="button"
        aria-label={`${side}の${item.title}を${label}`}
        onClick={() => togglePreview(item)}
      >
        {side}を{label}
      </button>
      {state?.status === "error" && <p>{state.message}</p>}
    </div>
  );
}

export default function AudioComparison({
  items, session, latestComparison, initialComparison, listeningRanking, preview, togglePreview,
  stopPreview, applyComparison, onSaved, disabled = false,
}) {
  const playable = items.filter((item) => item.preview_url);
  const choices = playable.filter((item) =>
    playable.some((other) => other.code !== item.code && other.kind === item.kind),
  );
  const initialLeft = choices.find((item) => item.code === initialComparison?.left.code) ?? choices[0];
  const initialRightChoices = choices.filter(
    (item) => item.kind === initialLeft?.kind && item.code !== initialLeft?.code,
  );
  const initialRight = initialRightChoices.find(
    (item) => item.code === initialComparison?.right.code,
  ) ?? initialRightChoices[0];
  const [leftId, setLeftId] = useState(initialLeft?.code ?? "");
  const [rightId, setRightId] = useState(initialRight?.code ?? "");
  const [winner, setWinner] = useState("");
  const [reason, setReason] = useState("");
  const [saved, setSaved] = useState(initialComparison);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const activeRequest = useRef(null);
  const pendingFeedback = useRef(null);

  const left = choices.find((item) => item.code === leftId);
  const rightChoices = choices.filter((item) => item.kind === left?.kind && item.code !== leftId);
  const right = rightChoices.find((item) => item.code === rightId);

  useEffect(() => () => {
    const controller = activeRequest.current;
    activeRequest.current = null;
    controller?.abort();
  }, []);

  function resetSelection() {
    stopPreview();
    setWinner("");
    setReason("");
    setMessage("");
    setError("");
  }

  function changeLeft(event) {
    const code = event.target.value;
    const item = choices.find((choice) => choice.code === code);
    const remaining = choices.filter((choice) => choice.kind === item.kind && choice.code !== code);
    setLeftId(code);
    if (!remaining.some((choice) => choice.code === rightId)) setRightId(remaining[0]?.code ?? "");
    resetSelection();
  }

  function changeRight(event) {
    setRightId(event.target.value);
    resetSelection();
  }

  async function submitFeedback(event) {
    event.preventDefault();
    if (disabled || activeRequest.current || !left || !right || !winner || !reason.trim()) return;

    const values = {
      revision: session.revision,
      left_id: left.code,
      right_id: right.code,
      winner,
      reason: reason.trim(),
    };
    const signature = JSON.stringify(values);
    if (pendingFeedback.current?.signature !== signature) {
      pendingFeedback.current = { id: window.crypto.randomUUID(), signature };
    }

    const controller = new AbortController();
    activeRequest.current = controller;
    const timeout = window.setTimeout(() => controller.abort(), 4000);
    setSaving(true);
    setError("");
    setMessage("比較結果を保存しています。");
    try {
      const feedback = await saveComparison(
        session.id, { id: pendingFeedback.current.id, ...values }, controller.signal,
      );
      if (activeRequest.current !== controller) return;
      setSaved(feedback);
      onSaved(session, feedback);
      setWinner("");
      setReason("");
      pendingFeedback.current = null;
      setMessage("比較結果を保存しました。");
    } catch (problem) {
      if (activeRequest.current !== controller) return;
      setMessage("");
      setError(problem.status === 409
        ? "探索条件が変わりました。画面を再読み込みしてください。"
        : "比較結果を保存できませんでした。試聴できる候補と理由を確認し、再試行してください。");
    } finally {
      window.clearTimeout(timeout);
      if (activeRequest.current === controller) {
        activeRequest.current = null;
        setSaving(false);
      }
    }
  }

  if (!saved && !left) return null;
  const selected = saved?.winner === "a" ? saved.left : saved?.right;
  const canApply = !listeningRanking || saved?.id !== latestComparison?.id;

  return (
    <section className="audio-comparison" aria-labelledby="comparison-heading">
      <h3 id="comparison-heading">A/B比較</h3>
      {left && right && (
        <form onSubmit={submitFeedback}>
          <fieldset disabled={saving || disabled}>
            <legend>聞き比べる音源</legend>
            <div className="comparison-options">
              <label>
                Aの音源
                <select value={leftId} onChange={changeLeft}>
                  {choices.map((item) => <option key={item.code} value={item.code}>{item.title}</option>)}
                </select>
              </label>
              <label>
                Bの音源
                <select value={rightId} onChange={changeRight}>
                  {rightChoices.map((item) => (
                    <option key={item.code} value={item.code}>{item.title}</option>
                  ))}
                </select>
              </label>
            </div>
            <div className="search-actions">
              <ComparisonSound item={left} side="A" preview={preview} togglePreview={togglePreview} />
              <ComparisonSound item={right} side="B" preview={preview} togglePreview={togglePreview} />
            </div>
          </fieldset>
          <fieldset disabled={saving || disabled}>
            <legend>どちらが希望に近いですか？</legend>
            <label className="comparison-choice">
              <input type="radio" name="comparison-choice" value="a" required
                checked={winner === "a"} onChange={() => setWinner("a")} />
              A　{left.title}
            </label>
            <label className="comparison-choice">
              <input type="radio" name="comparison-choice" value="b" required
                checked={winner === "b"} onChange={() => setWinner("b")} />
              B　{right.title}
            </label>
            <label className="comparison-reason">
              選んだ理由
              <textarea required maxLength={200} rows={2} value={reason}
                onChange={(event) => setReason(event.target.value)} />
            </label>
          </fieldset>
          <button type="submit" disabled={disabled} aria-disabled={saving || disabled || !winner || !reason.trim()}>
            選択と理由を保存
          </button>
        </form>
      )}
      <p className="search-status" role="status" aria-atomic="true">{message}</p>
      {error && <p role="alert">{error}</p>}
      {saved && (
        <div className="comparison-record">
          <h4>最後の比較記録</h4>
          <p>A：{saved.left.title}</p>
          <p>B：{saved.right.title}</p>
          <p>選択：{saved.winner.toUpperCase()}　{selected.title}</p>
          <p className="saved-reason">{saved.reason}</p>
          {canApply ? (
            <button type="button" className="rerank-button" onClick={applyComparison} disabled={saving || disabled}>
              選んだ理由で再検索
            </button>
          ) : <p>この比較のあとに送った感想が、現在の順位に反映されています。</p>}
        </div>
      )}
    </section>
  );
}
