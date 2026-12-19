import { createContext, useContext } from "react";

import type { AuthUser } from "../api";

export const CurrentUserContext = createContext<AuthUser | null>(null);

export function useCurrentUser(): AuthUser | null {
  return useContext(CurrentUserContext);
}

/** Viewers read only: every create, edit or refresh control is hidden for them. */
export function useCanEdit(): boolean {
  const user = useCurrentUser();
  return user === null || user.role !== "viewer";
}

export function useIsAdmin(): boolean {
  return useCurrentUser()?.role === "admin";
}

export const roleLabels: Record<AuthUser["role"], string> = {
  admin: "Administrateur",
  member: "Membre",
  viewer: "Lecture seule",
};
