import type { FormEvent } from "react";
import type { ListeningEntry } from "./catalogTypes";

type ListeningConversationProps = {
  history: readonly ListeningEntry[];
  text: string;
  onTextChange: (text: string) => void;
  canSend: boolean;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
};

export default function ListeningConversation({
  history, text, onTextChange, canSend, onSubmit,
}: ListeningConversationProps) {
  return (
    <section className="listening-conversation" aria-labelledby="listening-heading">
      <h3 id="listening-heading">試聴後の会話</h3>
      {history.length > 0 && (
        <ol className="listening-history" aria-label="試聴後の会話履歴">
          {history.map((entry) => (
            <li key={entry.id}>
              <p><strong>あなた：</strong>{entry.text}</p>
              <p><strong>おとなび：</strong>{entry.reply}</p>
            </li>
          ))}
        </ol>
      )}
      <form onSubmit={onSubmit}>
        <label className="listening-feedback">
          試聴後の感想
          <textarea
            value={text}
            onChange={(event) => onTextChange(event.target.value)}
            maxLength={200}
            rows={2}
            required
            disabled={!canSend}
            aria-describedby="listening-example"
          />
        </label>
        <p id="listening-example">木琴BGMなら「もう少しゆっくり」などと伝えられます。</p>
        <button type="submit" aria-disabled={!canSend || !text.trim()}>感想を送る</button>
      </form>
    </section>
  );
}
