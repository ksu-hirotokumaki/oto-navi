import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import AudioCatalog from "./AudioCatalog.jsx";
import "./styles.css";

const statusText = {
  checking: ["確認中", "Django API と SQLite の接続を確認しています。"],
  connected: ["接続できました", "Django API と SQLite が応答しました。"],
  databaseError: [
    "SQLite に接続できません",
    "Django API は応答しました。データベースを確認してから再試行してください。",
  ],
  apiError: [
    "API に接続できません",
    "Django を起動してから、接続をもう一度確認してください。",
  ],
};

function App() {
  const [status, setStatus] = useState("checking");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 4000);
    let active = true;

    async function checkConnection() {
      let result = "apiError";
      try {
        const response = await fetch("/api/health/", {
          cache: "no-store",
          signal: controller.signal,
        });
        const data = await response.json();
        if (response.ok && data?.status === "ok" && data.database === "ok") {
          result = "connected";
        } else if (response.status === 503 && data?.database === "unavailable") {
          result = "databaseError";
        }
      } catch {
        // A failed request, timeout or non-JSON response is an API error.
      } finally {
        window.clearTimeout(timeout);
        if (active) setStatus(result);
      }
    }

    void checkConnection();
    return () => {
      active = false;
      window.clearTimeout(timeout);
      controller.abort();
    };
  }, [attempt]);

  function retry() {
    setStatus("checking");
    setAttempt((value) => value + 1);
  }

  const [label, detail] = statusText[status];
  return (
    <main>
      <h1>おとなび</h1>
      <AudioCatalog />
      <section aria-labelledby="heading">
        <h2 id="heading">ローカル動作確認</h2>
        <div role="status">
          <p className="status" data-state={status}>{label}</p>
          <p>{detail}</p>
        </div>
        <button type="button" onClick={retry} disabled={status === "checking"}>
          接続を再確認
        </button>
      </section>
    </main>
  );
}

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
