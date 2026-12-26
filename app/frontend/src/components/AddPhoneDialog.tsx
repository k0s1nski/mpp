import QRCode from "qrcode";
import { useEffect, useId, useState, type FormEvent } from "react";

import { errorMessage, request } from "../api";

type Pairing = {
  id: string; state: "open" | "enrolled" | "accepted" | "refused" | "closed"; expires_at: string;
  device_name: string | null; address: string | null; code: string | null;
};
type Props = { onClose: () => void; onAdded: () => void };

const POLL_MS = 2000;

/** Link a phone (ADR 0031): code, QR code to scan, then the owner compares a number and accepts with a new code. */
export default function AddPhoneDialog({ onClose, onAdded }: Props) {
  const titleId = useId();
  const [pairing, setPairing] = useState<Pairing | null>(null);
  const [svg, setSvg] = useState("");
  const [totp, setTotp] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const id = pairing?.id;
  const waiting = pairing?.state === "open";

  useEffect(() => {
    if (!id || !waiting) return;
    const timer = window.setInterval(() => {
      request<Pairing>(`/api/pairing/${id}`).then(setPairing)
        .catch((failure: unknown) => setError(errorMessage(failure, "L'appairage n'a pas pu être suivi.")));
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [id, waiting]);

  async function send(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (failure) {
      setError(errorMessage(failure, "L'action a échoué."));
    } finally {
      setTotp("");
      setBusy(false);
    }
  }

  const headers = { "X-TOTP-Code": totp.trim() };

  function open(event: FormEvent) {
    event.preventDefault();
    void send(async () => {
      const { qr, ...opened } = await request<Pairing & { qr: string }>("/api/pairing", { method: "POST", headers });
      // Drawn here: the secret never leaves this page.
      setSvg(await QRCode.toString(qr, { type: "svg", margin: 1, errorCorrectionLevel: "M" }));
      setPairing(opened);
    });
  }

  function accept(event: FormEvent) {
    event.preventDefault();
    if (!pairing) return;
    void send(async () => {
      await request(`/api/pairing/${pairing.id}/accept`, { method: "POST", headers, body: JSON.stringify({ code: pairing.code }) });
      setPairing({ ...pairing, state: "accepted" });
      onAdded();
    });
  }

  /** Leaving before the end refuses the phone, so no QR code stays usable behind a closed window. */
  function leave() {
    if (pairing && (pairing.state === "open" || pairing.state === "enrolled")) {
      request(`/api/pairing/${pairing.id}/refuse`, { method: "POST" }).catch(() => undefined);
    }
    onClose();
  }

  const codeField = (
    <label>Code de votre application d'authentification
      <input inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required
        value={totp} onChange={(event) => setTotp(event.target.value)} />
    </label>
  );

  return (
    <div className="modal-backdrop" role="presentation">
      <section className="position-modal confirm-modal" role="dialog" aria-modal="true" aria-labelledby={titleId}>
        <div className="modal-heading"><h2 id={titleId}>Ajouter un téléphone</h2></div>
        {error && <div className="alert" role="alert"><span>{error}</span></div>}
        {!pairing && (
          <form onSubmit={open}>
            <p className="muted-line">Le téléphone doit être connecté au Wi-Fi de la maison. Le QR code servira une seule fois, pendant dix minutes.</p>
            {codeField}
            <div className="modal-actions">
              <button type="button" className="button button-quiet" onClick={leave}>Annuler</button>
              <button type="submit" className="button button-primary" disabled={busy}>Afficher le QR code</button>
            </div>
          </form>
        )}
        {pairing?.state === "open" && (
          <div className="auth-step">
            <p className="muted-line">Ouvrez l'application sur le téléphone et scannez ce QR code. Ne le montrez à personne.</p>
            <div className="totp-qr" role="img" aria-label="QR code à scanner avec l'application" dangerouslySetInnerHTML={{ __html: svg }} />
            <p className="muted-line" role="status">En attente du téléphone…</p>
            <div className="modal-actions"><button type="button" className="button button-quiet" onClick={leave}>Annuler</button></div>
          </div>
        )}
        {pairing?.state === "enrolled" && (
          <form onSubmit={accept}>
            <p><strong>{pairing.device_name}</strong> demande l'accès depuis {pairing.address}.</p>
            <p className="pairing-code" aria-label="Numéro à comparer">{pairing.code?.slice(0, 3)} {pairing.code?.slice(3)}</p>
            <p className="muted-line">Le téléphone doit afficher exactement ce numéro. Sinon, refusez. Attendez ensuite un nouveau code : celui de la première étape a déjà servi.</p>
            {codeField}
            <div className="modal-actions">
              <button type="button" className="button button-danger" onClick={leave}>Refuser</button>
              <button type="submit" className="button button-primary" disabled={busy}>Accepter ce téléphone</button>
            </div>
          </form>
        )}
        {pairing && !["open", "enrolled"].includes(pairing.state) && (
          <div className="auth-step">
            <p role="status">{pairing.state === "accepted"
              ? `${pairing.device_name} est accepté. Terminez sur le téléphone avec votre empreinte ou votre visage.`
              : "Cet appairage est terminé ou expiré : recommencez."}</p>
            <div className="modal-actions"><button type="button" className="button button-primary" onClick={onClose}>Fermer</button></div>
          </div>
        )}
      </section>
    </div>
  );
}
