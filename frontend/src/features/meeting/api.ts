import { type ApiClient, type Schemas, getApiClient, unwrap } from "@/lib/api/client";

export type MeetingRead = Schemas["MeetingRead"];
export type TranscriptSegment = Schemas["TranscriptSegmentRead"];
export type AnswerRead = Schemas["AnswerRead"];
export type MeetingSummary = Schemas["MeetingSummary"];

export interface MeetingsApi {
  create(projectId: string, title: string | null): Promise<MeetingRead>;
  end(meetingId: string): Promise<MeetingRead>;
  /** Single-use ticket for the meeting WebSocket (valid ~30 s). */
  wsTicket(): Promise<string>;
  transcript(meetingId: string): Promise<TranscriptSegment[]>;
  answers(meetingId: string): Promise<AnswerRead[]>;
  get(meetingId: string): Promise<MeetingRead>;
  listAll(): Promise<MeetingSummary[]>;
}

export function createMeetingsApi(client: ApiClient = getApiClient()): MeetingsApi {
  return {
    create: (projectId, title) =>
      unwrap(
        client.POST("/api/v1/projects/{project_id}/meetings", {
          params: { path: { project_id: projectId } },
          body: { title },
        }),
      ),
    end: (meetingId) =>
      unwrap(client.POST("/api/v1/meetings/{meeting_id}/end", { params: { path: { meeting_id: meetingId } } })),
    answers: (meetingId) =>
      unwrap(client.GET("/api/v1/meetings/{meeting_id}/answers", { params: { path: { meeting_id: meetingId } } })),
    get: (meetingId) =>
      unwrap(client.GET("/api/v1/meetings/{meeting_id}", { params: { path: { meeting_id: meetingId } } })),
    listAll: () => unwrap(client.GET("/api/v1/meetings")),
    transcript: (meetingId) =>
      unwrap(
        client.GET("/api/v1/meetings/{meeting_id}/transcript", { params: { path: { meeting_id: meetingId } } }),
      ),
    async wsTicket() {
      return (await unwrap(client.POST("/api/v1/auth/ws-ticket"))).ticket;
    },
  };
}

/**
 * The meeting socket connects straight to the backend (a ticket in the URL authenticates it, so no
 * cookie or proxy is needed). Configurable at build time; defaults to this host on port 8000.
 */
export function defaultWsBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_MEETMIND_WS_URL;
  if (configured) return configured.replace(/\/$/, "");
  const scheme = window.location.protocol === "https:" ? "wss" : "ws";
  return `${scheme}://${window.location.hostname}:8000`;
}
