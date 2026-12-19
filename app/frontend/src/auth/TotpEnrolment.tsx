import QRCode from "qrcode";
import { useEffect, useState, type FormEvent } from "react";

import { errorMessage, request } from "../api";

/** The account name inside an otpauth URI ("Issuer:username"). */
export function usernameFromUri(uri: string): string {
  const label = decodeURIComponent(new URL(uri).pathname.replace(/^\/+totp\//, "").replace(/^\/+/, ""));
  return label.includes(":") ? label.slice(label.indexOf(":") + 1) : label;
}

function secretFromUri(uri: string): string {
  return new URL(uri).searchParams.get("secret") ?? "";
}

type Props = { uri: string; username: string; password: string; onDone: () => void };

/** Scan the QR code (or type the key), confirm a first code, then keep the 10 recovery codes. */
export default function TotpEnrolment({ uri, username, password, onDone }: Props) {
  const [svg, setSvg] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [codes, setCodes] = useState<string[] | null>(null);

  useEffect(() => {
    // Rendered here as SVG: the secret never leaves the browser (no image service, CSP 'self').
    void QRCode.toString(uri, { type: "svg", margin: 1, errorCorrectionLevel: "M" }).then(setSvg);
  }, [uri]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const body = await request<{ recovery_codes: string[] }>("/api/auth/totp/confirm", {
        method: "POST",
        body: JSON.stringify({ username, password, code: code.trim() }),
      });
      setCodes(body.recovery_codes);
    } catch (failure) {
      setError(errorMessage(failure, "Le code n'a pas pu être vérifié."));
      setCode("");
    } finally {
      setBusy(false);
    }
  }

  if (codes) {
    return (
      <div className="auth-step">
        <h2>Codes de secours</h2>
        <p className="muted-line">Chaque code remplace une fois le code de l'application si vous perdez votre téléphone. Notez-les maintenant : ils ne seront plus affichés.</p>
        <ul className="recovery-codes" aria-label="Codes de secours">
          {codes.map((value) => <li key={value}><code>{value}</code></li>)}
        </ul>
        <button className="button button-primary" onClick={onDone}>J'ai noté mes codes</button>
      </div>
    );
  }

  return (
    <form className="auth-step" onSubmit={(event) => void submit(event)}>
      <h2>Double authentification</h2>
      <p className="muted-line">Scannez ce QR code avec votre application d'authentification (Aegis, Google Authenticator, 1Password…), puis saisissez le code qu'elle affiche.</p>
      <div className="totp-qr" role="img" aria-label="QR code à scanner" dangerouslySetInnerHTML={{ __html: svg }} />
      <p className="totp-secret">Ou saisissez la clé : <code>{secretFromUri(uri)}</code></p>
      {error && <div className="alert" role="alert"><span>{error}</span></div>}
      <label>Code à 6 chiffres
        <input inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required
          value={code} onChange={(event) => setCode(event.target.value)} />
      </label>
      <button className="button button-primary" disabled={busy}>{busy ? "Vérification…" : "Valider"}</button>
    </form>
  );
}
