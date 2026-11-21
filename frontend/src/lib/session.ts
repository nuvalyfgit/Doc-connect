"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { api, ApiError, post } from "./api";
import type { Portal, User } from "./types";

export function useMe(portal: Portal, opts: { required?: boolean } = {}) {
  const router = useRouter();
  const q = useQuery({
    queryKey: ["me", portal],
    queryFn: async () => {
      try {
        return (await api<{ user: User }>(`/api/auth/${portal}/me`)).user;
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) {
          if (opts.required) {
            const login = portal === "patient" ? "/login" : `/${portal}/login`;
            router.replace(`${login}?next=${encodeURIComponent(location.pathname)}`);
          }
          return null;
        }
        throw e;
      }
    },
    staleTime: 60_000,
  });
  return q;
}

export function useLogout(portal: Portal) {
  const qc = useQueryClient();
  const router = useRouter();
  return async () => {
    await post(`/api/auth/${portal}/logout`);
    qc.clear();
    router.replace(portal === "patient" ? "/" : `/${portal}/login`);
  };
}
