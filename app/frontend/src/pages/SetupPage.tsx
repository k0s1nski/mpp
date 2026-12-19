import { useState, type FormEvent } from "react";

import { errorMessage, request } from "../api";
import TotpEnrolment from "../auth/TotpEnrolment";

const MIN_LENGTH = 12;

/**
 * First start (no account yet): create the owner account, then link the authenticator app
 * with the QR code and keep the recovery codes (ADR 0021). Closed once any account exists.
 */
export default function SetupPage({ onFinished }: { onFinished: () => void }) {
  const [form, setForm] = useState({ username: "", display_name: "", password: "", confirm: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [uri, setUri] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!/^[A-Za-z0-9._-]+$/.test(form.username)) return setError("L'identifiant ne peut contenir que des lettres sans accent, des chiffres, des points, des tirets et des soulignés.");
    if (form.password.length < MIN_LENGTH) return setError(`Le mot de passe doit faire au moins ${MIN_LENGTH} caractères.`);
    if (form.password !== form.confirm) return setError("Les deux mots de passe ne correspondent pas.");
    setBusy(true);
    setError("");
    try {
      const body = await request<{ otpauth_uri: string }>("/api/auth/setup", {
        method: "POST",
        body: JSON.stringify({ username: form.username, display_name: form.display_name.trim(), password: form.password }),
      });
      setUri(body.otpauth_uri);
    } catch (failure) {
      setError(errorMessage(failure, "Le compte n'a pas pu être créé."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth-page">
      <section className="auth-card" aria-labelledby="setup-title">
        <div className="auth-brand"><img src="/favicon.svg" alt="" /><span>Mon Pti’Pécule</span></div>
        <h1 id="setup-title">Premier lancement</h1>
        {uri ? (
          <TotpEnrolment uri={uri} username={form.username} password={form.password} onDone={onFinished} />
        ) : (
          <form className="auth-form" onSubmit={(event) => void submit(event)}>
            <p className="muted-line">Créez le compte propriétaire de l'application. Il est administrateur : il invite ensuite les autres personnes. La double authentification se configure à l'étape suivante.</p>
            {error && <div className="alert" role="alert"><span>{error}</span></div>}
            <label>Identifiant
              <input autoComplete="username" required maxLength={64} value={form.username} onChange={(event) => setForm({ ...form, username: event.target.value })} />
            </label>
            <label>Nom affiché
              <input autoComplete="name" required maxLength={128} value={form.display_name} onChange={(event) => setForm({ ...form, display_name: event.target.value })} />
            </label>
            <label>Mot de passe (au moins {MIN_LENGTH} caractères)
              <input type="password" autoComplete="new-password" required value={form.password} onChange={(event) => setForm({ ...form, password: event.target.value })} />
            </label>
            <label>Confirmer le mot de passe
              <input type="password" autoComplete="new-password" required value={form.confirm} onChange={(event) => setForm({ ...form, confirm: event.target.value })} />
            </label>
            <button className="button button-primary" disabled={busy}>{busy ? "Création…" : "Créer le compte"}</button>
          </form>
        )}
      </section>
    </main>
  );
}
