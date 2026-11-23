import { type ApiClient, type Schemas, getApiClient, unwrap } from "@/lib/api/client";

export type ProjectRead = Schemas["ProjectRead"];
export type ProjectSummary = Schemas["ProjectSummary"];
export type ProjectInput = Schemas["ProjectCreate"];

export interface ProjectsApi {
  list(): Promise<ProjectSummary[]>;
  get(id: string): Promise<ProjectRead>;
  create(input: ProjectInput): Promise<ProjectRead>;
  update(id: string, input: ProjectInput): Promise<ProjectRead>;
  remove(id: string): Promise<void>;
}

export function createProjectsApi(client: ApiClient = getApiClient()): ProjectsApi {
  const path = (id: string) => ({ params: { path: { project_id: id } } });
  return {
    list: () => unwrap(client.GET("/api/v1/projects")),
    get: (id) => unwrap(client.GET("/api/v1/projects/{project_id}", path(id))),
    create: (input) => unwrap(client.POST("/api/v1/projects", { body: input })),
    update: (id, input) =>
      unwrap(client.PUT("/api/v1/projects/{project_id}", { ...path(id), body: input })),
    async remove(id) {
      await unwrap(client.DELETE("/api/v1/projects/{project_id}", path(id)));
    },
  };
}
