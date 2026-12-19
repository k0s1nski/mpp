import { useCallback, useEffect, useState, type ReactNode } from "react";

import { request, UNAUTHENTICATED_EVENT, type AuthUser } from "../api";
import InvitationPage from "../pages/InvitationPage";
import LoginPage from "../pages/LoginPage";
import SetupPage from "../pages/SetupPage";
import { adoptAccountTheme } from "../theme/useTheme";
import { CurrentUserContext } from "./currentUser";

function invitationToken(hash: string): string | null {
  const match = /^#\/invitation\/([^/?#]+)$/.exec(hash);
  return match ? decodeURIComponent(match[1]) : null;
}

/** Shows the invitation page, the login page, or the app for the signed-in user (ADR 0021). */
export default function AuthGate({ children }: { children: (logout: () => Promise<void>) => ReactNode }) {
  const [user, setUser] = useState<AuthUser | null | undefined>(undefined);
  const [invitation, setInvitation] = useState(() => invitationToken(window.location.hash));
  // First start: no account exists yet, so the owner creates one here.
  const [setupNeeded, setSetupNeeded] = useState(false);

  const signIn = useCallback((value: AuthUser) => {
    adoptAccountTheme(value.theme);
    setUser(value);
  }, []);

  const check = useCallback(async () => {
    try {
      signIn(await request<AuthUser>("/api/auth/me"));
    } catch {
      const setup = await request<{ needed: boolean }>("/api/auth/setup").catch(() => ({ needed: false }));
      setSetupNeeded(setup.needed);
      setUser(null);
    }
  }, [signIn]);

  useEffect(() => {
    void check();
    const signedOut = () => setUser(null);
    const onHash = () => setInvitation(invitationToken(window.location.hash));
    window.addEventListener(UNAUTHENTICATED_EVENT, signedOut);
    window.addEventListener("hashchange", onHash);
    return () => {
      window.removeEventListener(UNAUTHENTICATED_EVENT, signedOut);
      window.removeEventListener("hashchange", onHash);
    };
  }, [check]);

  const logout = useCallback(async () => {
    await request("/api/auth/logout", { method: "POST" }).catch(() => undefined);
    setUser(null);
  }, []);

  if (invitation) return <InvitationPage token={invitation} onFinished={() => { setInvitation(null); void check(); }} />;
  if (user === undefined) return <main className="auth-page" aria-busy="true" />;
  if (user === null && setupNeeded) return <SetupPage onFinished={() => { setSetupNeeded(false); window.location.hash = "#/"; }} />;
  if (user === null) return <LoginPage onSignedIn={signIn} />;
  return <CurrentUserContext.Provider value={user}>{children(logout)}</CurrentUserContext.Provider>;
}
