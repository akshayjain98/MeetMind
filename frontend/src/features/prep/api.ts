import { type ApiClient, type Schemas, getApiClient, unwrap } from "@/lib/api/client";

export type PrepState = Schemas["PrepState"];
export type PreparedAnswer = Schemas["PreparedAnswerRead"];

export interface PrepApi {
  get(projectId: string): Promise<PrepState>;
  suggest(projectId: string, count?: number): Promise<PrepState>;
  add(projectId: string, question: string): Promise<PreparedAnswer>;
  update(projectId: string, id: string, question: string, answerText: string): Promise<PreparedAnswer>;
  regenerate(projectId: string, id: string): Promise<PreparedAnswer>;
  remove(projectId: string, id: string): Promise<void>;
}

export function createPrepApi(client: ApiClient = getApiClient()): PrepApi {
  const project = (id: string) => ({ path: { project_id: id } });
  const item = (projectId: string, id: string) => ({ path: { project_id: projectId, prepared_id: id } });
  return {
    get: (projectId) => unwrap(client.GET("/api/v1/projects/{project_id}/prep", { params: project(projectId) })),
    suggest: (projectId, count = 15) =>
      unwrap(
        client.POST("/api/v1/projects/{project_id}/prep/suggest", { params: project(projectId), body: { count } }),
      ),
    add: (projectId, question) =>
      unwrap(
        client.POST("/api/v1/projects/{project_id}/prep/answers", { params: project(projectId), body: { question } }),
      ),
    update: (projectId, id, question, answerText) =>
      unwrap(
        client.PUT("/api/v1/projects/{project_id}/prep/answers/{prepared_id}", {
          params: item(projectId, id),
          body: { question, answer_text: answerText },
        }),
      ),
    regenerate: (projectId, id) =>
      unwrap(
        client.POST("/api/v1/projects/{project_id}/prep/answers/{prepared_id}/regenerate", {
          params: item(projectId, id),
        }),
      ),
    async remove(projectId, id) {
      await unwrap(
        client.DELETE("/api/v1/projects/{project_id}/prep/answers/{prepared_id}", { params: item(projectId, id) }),
      );
    },
  };
}

export function isBusy(state: PrepState): boolean {
  return state.suggesting || state.items.some((i) => i.status === "pending");
}
