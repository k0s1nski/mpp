import { useState, type FormEvent } from "react";

import { errorMessage, request } from "../api";
import TotpEnrolment, { usernameFromUri } from "../auth/TotpEnrolment";

const MIN_LENGTH = 12;

/** Public page reached from the one-time link an admin sends (valid 48 h). */
export default function InvitationPage({ token, onFinished }: { token: string; onFinished: () => void }) {
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [uri, setUri] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (password.length < MIN_LENGTH) return setError(`Le mot de passe doit faire au moins ${MIN_LENGTH} caractères.`);
    if (password !== confirm) return setError("Les deux mots de passe ne correspondent pas.");
    setBusy(true);
    setError("");
    try {
      const body = await request<{ otpauth_uri: string }>(`/api/auth/invitations/${encodeURIComponent(token)}`, {
        method: "POST",
        body: JSON.stringify({ password }),
      });
      setUri(body.otpauth_uri);
    } catch (failure) {
      setError(errorMessage(failure, "Ce lien d'invitation n'est plus valable. Demandez-en un nouveau."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth-page">
      <section className="auth-card" aria-labelledby="invitation-title">
        <div className="auth-brand"><img src="/favicon.svg" alt="" /><span>Mon Pti’Pécule</span></div>
        <h1 id="invitation-title">Bienvenue</h1>
        {uri ? (
          <TotpEnrolment uri={uri} username={usernameFromUri(uri)} password={password} onDone={() => { window.location.hash = "#/"; onFinished(); }} />
        ) : (
          <form className="auth-form" onSubmit={(event) => void submit(event)}>
            <p className="muted-line">Choisissez votre mot de passe (au moins {MIN_LENGTH} caractères), puis configurez la double authentification.</p>
            {error && <div className="alert" role="alert"><span>{error}</span></div>}
            <label>Nouveau mot de passe
              <input type="password" autoComplete="new-password" required value={password} onChange={(event) => setPassword(event.target.value)} />
            </label>
            <label>Confirmer le mot de passe
              <input type="password" autoComplete="new-password" required value={confirm} onChange={(event) => setConfirm(event.target.value)} />
            </label>
            <button className="button button-primary" disabled={busy}>{busy ? "Enregistrement…" : "Continuer"}</button>
          </form>
        )}
      </section>
    </main>
  );
}
