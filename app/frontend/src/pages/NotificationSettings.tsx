import { useEffect, useState } from "react";
import { errorMessage, request } from "../api";
import { currentSubscription, disablePush, enablePush, pushSupported } from "../push";

/** Réglages › Notifications: signals, bank access to renew, failed runs, weekly digest (ADR 0025). */
export default function NotificationSettings() {
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [devices, setDevices] = useState(0);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const supported = pushSupported();

  useEffect(() => {
    request<{ devices: number }>("/api/push/subscriptions").then((data) => setDevices(data.devices)).catch(() => setDevices(0));
    currentSubscription().then((subscription) => setEnabled(subscription !== null)).catch(() => setEnabled(false));
  }, []);

  async function toggle() {
    setBusy(true);
    setMessage("");
    try {
      if (enabled) {
        await disablePush();
        setEnabled(false);
        setMessage("Notifications coupées sur cet appareil.");
      } else if (await enablePush()) {
        setEnabled(true);
        const result = await request<{ delivered: number }>("/api/push/test", { method: "POST" });
        setMessage(result.delivered > 0 ? "Notifications activées : une notification de test vient d'être envoyée."
          : "Notifications activées. La notification de test n'a pas pu être remise.");
      } else {
        setMessage("Le navigateur a refusé les notifications. Autorisez-les dans ses réglages pour ce site.");
      }
      const data = await request<{ devices: number }>("/api/push/subscriptions");
      setDevices(data.devices);
    } catch (failure) {
      setMessage(errorMessage(failure, "Les notifications n'ont pas pu être changées."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel" aria-labelledby="notifications-title">
      <div className="panel-heading">
        <h2 id="notifications-title">Notifications</h2>
        <span className="panel-note">{devices} appareil{devices > 1 ? "s" : ""}</span>
      </div>
      <p className="muted-line">
        Soyez prévenu quand une valeur entre en zone d'achat ou de vente, quand l'accès à une banque doit être renouvelé
        et, pour les administrateurs, quand une collecte échoue ou que le résumé de la semaine est prêt. Aucun montant n'est envoyé.
      </p>
      {!supported ? (
        <p className="muted-line">Ce navigateur ne gère pas les notifications. Sur Android, installez l'application depuis Chrome ; sur iPhone, ajoutez-la à l'écran d'accueil.</p>
      ) : (
        <button className="button button-primary" disabled={busy || enabled === null} onClick={() => void toggle()}>
          {enabled ? "Couper sur cet appareil" : "Activer sur cet appareil"}
        </button>
      )}
      {message && <p className="muted-line" role="status">{message}</p>}
    </section>
  );
}
