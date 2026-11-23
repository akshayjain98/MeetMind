import { type ApiClient, type Schemas, getApiClient, unwrap } from "@/lib/api/client";

export type ProfileRead = Schemas["ProfileRead"];
export type ProfileUpdate = Schemas["ProfileUpdate"];

export interface ProfileApi {
  get(): Promise<ProfileRead>;
  update(input: ProfileUpdate): Promise<ProfileRead>;
}

export function createProfileApi(client: ApiClient = getApiClient()): ProfileApi {
  return {
    get: () => unwrap(client.GET("/api/v1/profile")),
    update: (input) => unwrap(client.PUT("/api/v1/profile", { body: input })),
  };
}
