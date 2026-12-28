export const kindLabels = { bgm: "BGM", sfx: "効果音" } as const;

type AudioLicense =
  | {
      status: "verified";
      name: string;
      license_url: string;
      terms_url: string;
      checked_at: string;
      credit: string;
    }
  | { status: "demo_only" | "needs_review"; reason: string };

export type AudioItem = {
  code: string;
  title: string;
  kind: keyof typeof kindLabels;
  category_label: string;
  preview_url: string | null;
  source: string;
  source_url: string | null;
  creator: string;
  license: AudioLicense;
};

export type PreviewState =
  | { code: string; status: "loading" | "playing" }
  | { code: string; status: "error"; message: string };

export type ListeningEntry = { id: string; text: string; reply: string };
