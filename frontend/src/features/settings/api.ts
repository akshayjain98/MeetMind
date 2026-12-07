import { type ApiClient, type Schemas, getApiClient, unwrap } from "@/lib/api/client";

export type CopilotSettings = Schemas["CopilotSettings"];
export type AnswerSpeed = CopilotSettings["answer_speed"];
export type AnswerStyle = CopilotSettings["answer_style"];
export type MiniTextSize = CopilotSettings["mini_text_size"];

/** What a new user gets (mirrors the server's defaults). */
export const DEFAULT_SETTINGS: CopilotSettings = {
  answer_speed: "balanced",
  answer_style: "script",
  mini_text_size: "large",
  show_live_words: true,
};

export interface SettingsApi {
  get(): Promise<CopilotSettings>;
  /** Change only the settings given; returns all of them as saved. */
  update(change: Partial<CopilotSettings>): Promise<CopilotSettings>;
}

export function createSettingsApi(client: ApiClient = getApiClient()): SettingsApi {
  return {
    get: () => unwrap(client.GET("/api/v1/settings")),
    update: (change) => unwrap(client.PATCH("/api/v1/settings", { body: change })),
  };
}
