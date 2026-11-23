"use client";

import { useMemo } from "react";
import { toast } from "sonner";

import { LoadError, LoadingBlock, PageHeader } from "@/components/common/load-states";
import { useLoadOnce } from "@/hooks/use-load-once";
import { useAuthStore } from "@/stores/auth-store-provider";

import { type ProfileApi, type ProfileUpdate, createProfileApi } from "../api";
import { ProfileForm } from "./profile-form";

export function ProfileScreen({ api: injected }: { api?: ProfileApi }) {
  const api = useMemo(() => injected ?? createProfileApi(), [injected]);
  const state = useLoadOnce(() => api.get());
  const setProfile = useAuthStore((s) => s.setProfile);

  async function save(payload: ProfileUpdate) {
    const saved = await api.update(payload);
    setProfile({ id: saved.id, username: saved.username, full_name: saved.full_name });
    toast.success("Profile saved");
    return saved;
  }

  return (
    <div className="grid gap-6">
      <PageHeader
        title="Profile"
        description="Answers are grounded in what you write here, and nothing beyond it."
      />
      {state.status === "loading" && <LoadingBlock />}
      {state.status === "error" && <LoadError message={state.error} onRetry={state.reload} />}
      {state.status === "ready" && <ProfileForm initial={state.data} onSave={save} />}
    </div>
  );
}
