import { useEffect, useRef, useState } from "react";
import AgentQuestion from "./AgentQuestion";
import AudioCard from "./AudioCard";
import AudioComparison from "./AudioComparison.jsx";
import ListeningConversation from "./ListeningConversation";
import SearchClarification from "./SearchClarification";
import { kindLabels } from "./catalogTypes";
import {
  askSearchAgent, clarifySearch, loadSearch, rememberSearch, savedSearchId, saveListeningFeedback, saveSearch,
} from "./searchApi.js";
import useAudioPreview from "./useAudioPreview";

function revealKeyboardTextarea(event) {
  const field = event.target;
  if (!(field instanceof HTMLTextAreaElement) || !field.matches(":focus-visible")) return;
  window.requestAnimationFrame(() => {
    if (document.activeElement === field) field.scrollIntoView({ block: "nearest" });
  });
}

export default function AudioCatalog() {
  const [result, setResult] = useState({ status: "loading" });
  const [kind, setKind] = useState("");
  const [category, setCategory] = useState("");
  const [preference, setPreference] = useState("");
  const [listeningText, setListeningText] = useState("");
  const [job, setJob] = useState(() => ({ type: "load", id: savedSearchId() }));
  const questionHeading = useRef(null);
  const searchButton = useRef(null);
  const resultStatus = useRef(null);
  const { preview, togglePreview, stopPreview } = useAudioPreview();
  const pending = result.status === "loading";
  const question = result.status === "question" ? result.question : null;
  const agentFallback = result.status === "loaded" ? result.agentFallback : null;
  const showAgentFallback = agentFallback && !agentFallback.dismissed;
  const canSearch = Boolean(result.items) && !pending && !question;
  const canAskModel = canSearch && Boolean(preference.trim());
  const categories = result.categories ?? [];
  const categoryChoices = categories.filter((option) => !kind || option.kind === kind);

  useEffect(() => {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), job.type === "agent" ? 11000 : 4000);
    let active = true;

    async function loadCatalog() {
      try {
        const signal = controller.signal;
        let filters = job.filters;
        let notice = job.notice;
        let agentResults;
        if (job.type === "agent") {
          let decision;
          try {
            decision = await askSearchAgent(filters, job.preference, signal, job.followUp);
          } catch {
            if (!active) return;
            decision = { action: "fallback", message: "AIとの通信に失敗しました。手動検索を続けられます。" };
          }
          if (!active) return;
          if (decision.action === "fallback") {
            setResult((previous) => ({
              ...previous, status: "loaded", question: null, errorStatus: undefined,
              agentFallback: { message: decision.message, answer: job.followUp?.answer },
            }));
            return;
          }
          if (decision.action === "ask") {
            setResult((previous) => ({
              ...previous, status: "question", question: { agent: true, prompt: decision.question },
            }));
            return;
          }
          filters = decision.filters;
          agentResults = decision.results;
        }
        if (job.type === "clarify") {
          const decision = await clarifySearch(filters, job.preference, signal);
          if (!active) return;
          if (decision.action === "ask") {
            setResult((previous) => ({ ...previous, status: "question", question: decision }));
            return;
          }
          if (decision.action !== "search") throw new Error("Invalid clarification response");
          filters = decision.filters;
          notice = decision.notice;
        }
        let data;
        if (job.type === "load") {
          data = await loadSearch(job.id, signal);
        } else if (job.type === "listen") {
          data = await saveListeningFeedback(job.id, {
            id: job.feedbackId, revision: job.session.revision, text: job.text,
          }, signal);
          const reply = data.submitted_feedback.reply;
          if (!data.listening_ranking?.message.endsWith(reply)) notice = reply;
        } else {
          data = await saveSearch({ ...job, filters }, signal);
          // A saved comparison or listening feedback can reorder the same catalog candidates.
          if (agentResults && !data.listening_ranking && !data.feedback_ranking) {
            const { items, categories, match_reason, empty_reason } = agentResults;
            data = { ...data, items, categories, match_reason, empty_reason };
          }
        }
        if (active) {
          rememberSearch(data.session?.id);
          setKind(data.session?.kind ?? "");
          setCategory(data.session?.category ?? "");
          setPreference("");
          const filtersChanged = (job.type === "save" || job.type === "clarify" || job.type === "agent")
            && data.session?.revision !== job.session?.revision;
          if (job.type === "listen" || data.session?.id !== job.id || filtersChanged) {
            setListeningText("");
          }
          setResult({ status: "loaded", ...data, notice });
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

  useEffect(() => {
    if (question) questionHeading.current?.focus();
  }, [question]);

  function run(nextJob) {
    if (pending) return;
    stopPreview();
    setResult((previous) => ({ ...previous, status: "loading", agentFallback: null }));
    setJob(nextJob);
  }

  function runSearch(filters, { text = "", notice = "", agent = false, followUp } = {}) {
    const session = result.session;
    const type = agent ? "agent" : text ? "clarify" : "save";
    const retryingCreate = job.type === type && !job.session
      && job.filters.kind === filters.kind && job.filters.category === filters.category
      && job.preference === text
      && job.followUp?.question === followUp?.question
      && job.followUp?.answer === followUp?.answer;
    const id = session?.id ?? (retryingCreate ? job.id : window.crypto.randomUUID());
    run({ type, id, session, filters, preference: text, notice, followUp });
  }

  function changeKind(event) {
    const nextKind = event.target.value;
    setKind(nextKind);
    const selectedCategory = categories.find((option) => option.code === category);
    if (nextKind && selectedCategory && selectedCategory.kind !== nextKind) setCategory("");
  }

  function submitSearch(event) {
    event.preventDefault();
    if (canSearch) runSearch({ kind, category }, { text: preference.trim() });
  }

  function askModel() {
    if (!canAskModel) return;
    runSearch({ kind, category }, { text: preference.trim(), agent: true });
    resultStatus.current?.focus();
  }

  function answerAgentQuestion(answer) {
    runSearch(job.filters, {
      text: job.preference, agent: true, followUp: { question: question.prompt, answer },
    });
    resultStatus.current?.focus();
  }

  function answerQuestion(filters, suggested = false) {
    runSearch(filters, {
      notice: suggested ? "AIの提案を確認した条件で検索しました。" : question.notice,
    });
    searchButton.current?.focus();
  }

  function cancelQuestion() {
    if (!question.agent && !question.agent_message) {
      setKind(result.session?.kind ?? "");
      setCategory(result.session?.category ?? "");
      setPreference("");
    }
    setResult((previous) => ({ ...previous, status: "loaded", question: null }));
    searchButton.current?.focus();
  }

  function returnToManualSearch() {
    setResult((previous) => ({
      ...previous, agentFallback: { ...previous.agentFallback, dismissed: true },
    }));
    searchButton.current?.focus();
  }

  function clearFilters() {
    if (!canSearch) return;
    if (result.session) runSearch({ kind: "", category: "" });
    else run({ type: "load", id: null });
  }

  function applyComparison() {
    if (!result.session || pending) return;
    run({ type: "load", id: result.session.id });
    resultStatus.current?.focus();
  }

  function rememberComparison(session, comparison) {
    setResult((previous) => {
      if (previous.session?.id !== session.id || previous.session.revision !== session.revision) return previous;
      return { ...previous, savedComparison: comparison };
    });
  }

  function submitListeningFeedback(event) {
    event.preventDefault();
    const session = result.session;
    const text = listeningText.trim();
    if (!canSearch || !session || !text) return;
    const retrying = result.status === "error" && job.type === "listen" && job.id === session.id
      && job.session.revision === session.revision && job.text === text;
    run({
      type: "listen", id: session.id, session, text,
      feedbackId: retrying ? job.feedbackId : window.crypto.randomUUID(),
    });
    resultStatus.current?.focus();
  }

  const restoreRequired = result.errorStatus === 409 || result.errorStatus === 404;
  const listeningFailed = result.status === "error" && job.type === "listen";
  const savedComparison = result.savedComparison ?? result.latest_comparison;
  const showSavedComparison = result.status === "error" && !restoreRequired && !listeningFailed
    && result.session?.id === job.id && Boolean(savedComparison);
  const ranking = result.listening_ranking ?? result.feedback_ranking;
  const listeningHistory = result.listening_history ?? [];
  let resultMessage = "";
  if (pending) {
    if (job.type === "agent") resultMessage = "AIが検索条件を確認しています。";
    else if (job.type === "listen") resultMessage = "感想を保存しています。";
    else resultMessage = "音源を読み込んでいます。";
  } else if (question) {
    resultMessage = "確認する項目が1つあります。";
  } else if (showAgentFallback) {
    resultMessage = `AIの相談を続けられませんでした。${agentFallback.message}`;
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
    <section aria-labelledby="catalog-heading" onFocus={revealKeyboardTextarea}>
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
        <label className="preference-field">
          希望（自由入力・任意）
          <input
            className="search-text-input"
            type="text"
            value={preference}
            maxLength={200}
            onChange={(event) => setPreference(event.target.value)}
            disabled={!canSearch}
          />
        </label>
        <div className="search-actions">
          <button type="submit" ref={searchButton} aria-disabled={!canSearch}>検索</button>
          <button type="button" className="secondary-button" onClick={askModel} aria-disabled={!canAskModel}>
            AIに条件を相談
          </button>
          <button type="button" className="secondary-button" onClick={clearFilters} aria-disabled={!canSearch}>
            条件を解除
          </button>
          <button
            type="button"
            className="secondary-button"
            onClick={() => {
              if (canSearch && result.session) run({ type: "load", id: null });
            }}
            aria-disabled={!canSearch || !result.session}
          >
            新しい探索
          </button>
        </div>
      </form>
      <p className="search-status" role="status" aria-atomic="true" tabIndex={-1} ref={resultStatus}>
        {resultMessage}
        {result.status === "loaded" && result.notice && (
          <span className="search-notice">{result.notice}</span>
        )}
        {result.status === "loaded" && ranking && (
          <span className="search-notice">{ranking.message}</span>
        )}
      </p>
      {question?.agent && (
        <AgentQuestion
          prompt={question.prompt}
          headingRef={questionHeading}
          onAnswer={answerAgentQuestion}
          onCancel={cancelQuestion}
        />
      )}
      {question && !question.agent && (
        <SearchClarification
          question={question}
          headingRef={questionHeading}
          onSelect={answerQuestion}
          onCancel={cancelQuestion}
        />
      )}
      {agentFallback?.answer && <p>質問への回答　{agentFallback.answer}</p>}
      {showAgentFallback && (
        <button type="button" className="secondary-button" onClick={returnToManualSearch}>
          手動検索に戻る
        </button>
      )}
      {result.status === "error" && (
        <>
          <p role="alert">
            {restoreRequired
              ? "探索条件が変わりました。保存済みの条件を読み直してください。"
              : listeningFailed ? "感想を送信できませんでした。" : "音源を読み込めませんでした。"}
          </p>
          <button
            type="button"
            onClick={() => run(restoreRequired ? { type: "load", id: job.id } : { ...job })}
          >
            {restoreRequired ? "保存済みの条件を読み込む"
              : listeningFailed ? "感想の送信を再試行" : "音源を再読み込み"}
          </button>
        </>
      )}
      {result.items?.length > 0 && (
        <ul className="audio-list">
          {result.items.map((item) => (
            <AudioCard
              key={item.code}
              item={item}
              matchReason={result.match_reason}
              feedbackReason={ranking?.reasons?.[item.code]}
              preview={preview?.code === item.code ? preview : null}
              togglePreview={togglePreview}
            />
          ))}
        </ul>
      )}
      {result.session && (listeningHistory.length > 0 || result.items.some((item) => item.preview_url)) && (
        <ListeningConversation
          history={listeningHistory}
          text={listeningText}
          onTextChange={setListeningText}
          canSend={canSearch && !restoreRequired}
          onSubmit={submitListeningFeedback}
        />
      )}
      {result.session && (result.status === "loaded" || question?.agent
        || pending && job.type === "agent" || showSavedComparison) && (
        <AudioComparison
          key={`${result.session.id}:${result.session.revision}`}
          items={result.items}
          session={result.session}
          latestComparison={result.latest_comparison}
          initialComparison={showSavedComparison ? savedComparison : result.latest_comparison}
          listeningRanking={Boolean(result.listening_ranking)}
          preview={preview}
          togglePreview={togglePreview}
          stopPreview={stopPreview}
          applyComparison={applyComparison}
          onSaved={rememberComparison}
          disabled={!canSearch || showSavedComparison}
        />
      )}
    </section>
  );
}
