import { useEffect, useRef, useState } from "react";
import type { RefObject } from "react";
import type { AudioItem, PreviewState } from "./catalogTypes";

type PreviewEntry = { audio: HTMLAudioElement; code: string };

function releasePreview(current: RefObject<PreviewEntry | null>) {
  const entry = current.current;
  current.current = null;
  if (!entry) return;
  entry.audio.onended = null;
  entry.audio.onpause = null;
  entry.audio.onerror = null;
  entry.audio.pause();
  entry.audio.removeAttribute("src");
  entry.audio.load();
}

export default function useAudioPreview() {
  const current = useRef<PreviewEntry | null>(null);
  const [preview, setPreview] = useState<PreviewState | null>(null);
  useEffect(() => () => releasePreview(current), []);

  function stopPreview() {
    releasePreview(current);
    setPreview(null);
  }

  function togglePreview(item: AudioItem) {
    if (!item.preview_url) return;
    if (current.current?.code === item.code) {
      stopPreview();
      return;
    }

    releasePreview(current);
    const audio = new Audio(item.preview_url);
    const entry = { audio, code: item.code };
    current.current = entry;
    setPreview({ code: item.code, status: "loading" });

    function finish() {
      if (current.current === entry) stopPreview();
    }

    function fail(error?: unknown) {
      if (current.current !== entry) return;
      releasePreview(current);
      const blocked = error instanceof DOMException && error.name === "NotAllowedError";
      const message = blocked
        ? "ブラウザが再生を許可しませんでした。"
        : "音源ファイルを読み込めません。配置とファイル形式を確認してください。";
      setPreview({ code: item.code, status: "error", message });
    }

    audio.onended = finish;
    audio.onpause = finish;
    audio.onerror = () => fail();
    audio.play().then(() => {
      if (current.current === entry) setPreview({ code: item.code, status: "playing" });
    }).catch(fail);
  }

  return { preview, togglePreview, stopPreview };
}
