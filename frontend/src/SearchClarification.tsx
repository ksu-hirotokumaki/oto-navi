import type { Ref } from "react";

type Filters = { kind: "" | "bgm" | "sfx"; category: string };
type Choice = { label: string; filters: Filters };
type Question = {
  prompt: string;
  options: readonly Choice[];
  agent_message?: string;
  suggestion?: Choice;
};

type SearchClarificationProps = {
  question: Question;
  headingRef: Ref<HTMLHeadingElement>;
  onSelect: (filters: Filters, suggested?: boolean) => void;
  onCancel: () => void;
};

export default function SearchClarification({
  question, headingRef, onSelect, onCancel,
}: SearchClarificationProps) {
  const { suggestion } = question;
  return (
    <div className="clarification" role="group" aria-labelledby="clarification-heading">
      <h3 id="clarification-heading" tabIndex={-1} ref={headingRef}>{question.prompt}</h3>
      {question.agent_message && <p role="status">{question.agent_message}</p>}
      {suggestion && (
        <p>
          <button type="button" onClick={() => onSelect(suggestion.filters, true)}>
            提案を適用（{suggestion.label}）
          </button>
        </p>
      )}
      <div className="search-actions">
        {question.options.map((choice) => (
          <button key={choice.label} type="button" onClick={() => onSelect(choice.filters)}>
            {choice.label}
          </button>
        ))}
        <button type="button" className="secondary-button" onClick={onCancel}>
          {question.agent_message ? "入力に戻る" : "質問を取り消す"}
        </button>
      </div>
    </div>
  );
}
