import { useState, type FormEvent } from "react";

import { ApiError, request, type AuthUser } from "../api";
import TotpEnrolment from "../auth/TotpEnrolment";

const MESSAGES: Record<string, string> = {
  invalid: "Identifiant, mot de passe ou code incorrect.",
  locked: "Compte verrouillé, réessayez dans 15 minutes.",
  disabled: "Ce compte est désactivé. Contactez l'administrateur.",
};

type Props = { onSignedIn: (user: AuthUser) => void };

export default function LoginPage({ onSignedIn }: Props) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [enrolUri, setEnrolUri] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const user = await request<AuthUser>("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ username: username.trim(), password, code: code.trim() }),
      });
      if (!window.location.hash || window.location.hash.startsWith("#/invitation")) window.location.hash = "#/";
      onSignedIn(user);
    } catch (failure) {
      const reason = failure instanceof ApiError ? failure.code : null;
      if (reason === "totp_not_enrolled") {
        await startEnrolment();
        return;
      }
      setError((reason && MESSAGES[reason]) || (failure as Error).message);
      setCode("");
    } finally {
      setBusy(false);
    }
  }

  async function startEnrolment() {
    try {
      const body = await request<{ otpauth_uri: string }>("/api/auth/totp/start", {
        method: "POST",
        body: JSON.stringify({ username: username.trim(), password }),
      });
      setEnrolUri(body.otpauth_uri);
    } catch (failure) {
      setError((failure as Error).message);
    }
  }

  return (
    <main className="auth-page">
      <section className="auth-card" aria-labelledby="login-title">
        <div className="auth-brand"><img src="/favicon.svg" alt="" /><span>Mon Pti’Pécule</span></div>
        <h1 id="login-title">Connexion</h1>
        {enrolUri ? (
          <TotpEnrolment uri={enrolUri} username={username.trim()} password={password} onDone={() => { setEnrolUri(null); setCode(""); }} />
        ) : (
          <form className="auth-form" onSubmit={(event) => void submit(event)}>
            {error && <div className="alert" role="alert"><span>{error}</span></div>}
            <label>Identifiant
              <input autoComplete="username" required value={username} onChange={(event) => setUsername(event.target.value)} />
            </label>
            <label>Mot de passe
              <input type="password" autoComplete="current-password" required value={password} onChange={(event) => setPassword(event.target.value)} />
            </label>
            <label>Code à 6 chiffres
              <input inputMode="numeric" autoComplete="one-time-code" required maxLength={16} value={code}
                onChange={(event) => setCode(event.target.value)} />
              <small>Ou un code de secours.</small>
            </label>
            <button className="button button-primary" disabled={busy}>{busy ? "Connexion…" : "Se connecter"}</button>
          </form>
        )}
      </section>
    </main>
  );
}
