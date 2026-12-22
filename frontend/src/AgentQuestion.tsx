import { useState } from "react";
import type { FormEvent, Ref } from "react";

type AgentQuestionProps = {
  prompt: string;
  headingRef: Ref<HTMLHeadingElement>;
  onAnswer: (answer: string) => void;
  onCancel: () => void;
};

export default function AgentQuestion({ prompt, headingRef, onAnswer, onCancel }: AgentQuestionProps) {
  const [answer, setAnswer] = useState("");

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = answer.trim();
    if (text) onAnswer(text);
  }

  return (
    <div className="clarification" role="group" aria-labelledby="clarification-heading">
      <h3 id="clarification-heading" tabIndex={-1} ref={headingRef}>{prompt}</h3>
      <form className="search-form" onSubmit={submit}>
        <label className="preference-field">
          質問への回答
          <input className="search-text-input" type="text" value={answer} maxLength={200} required
            onChange={(event) => setAnswer(event.target.value)} />
        </label>
        <div className="search-actions">
          <button type="submit" aria-disabled={!answer.trim()}>回答して続ける</button>
          <button type="button" className="secondary-button" onClick={onCancel}>入力に戻る</button>
        </div>
      </form>
    </div>
  );
}
