import { useCallback, useEffect, useState } from "react";

import { errorMessage, request } from "../api";
import { useSensitiveAction } from "../auth/useSensitiveAction";
import CardTable from "../components/CardTable";

type Attempt = { id: number; address: string; label: string; zone: string; count: number; first_at: string; last_at: string };
type Ban = { address: string; until: string; times: number };
type Intrusions = { items: Attempt[]; bans: Ban[] };

const ZONES: Record<string, string> = { lan: "Réseau de la maison", edge: "Internet", console: "Adresse interne", web: "Site web" };
const when = (value: string) => new Date(value).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });

/** Réglages › Tentatives d'accès (admins, ADR 0031): what was refused in the last 30 days, and the bans. */
export default function IntrusionSettings() {
  const [data, setData] = useState<Intrusions | null>(null);
  const [error, setError] = useState("");
  const sensitive = useSensitiveAction(setError);

  const load = useCallback(async () => {
    try {
      setData(await request<Intrusions>("/api/security/intrusions"));
    } catch (failure) {
      setError(errorMessage(failure, "Les tentatives n'ont pas pu être chargées."));
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const lift = (address: string) => sensitive.run(async (headers) => {
    await request("/api/security/bans/lift", { method: "POST", headers, body: JSON.stringify({ address }) });
    await load();
  });

  return (
    <section className="panel settings-group" aria-labelledby="group-intrusions">
      <div className="panel-heading">
        <div>
          <h2 id="group-intrusions">Tentatives d'accès</h2>
          <p className="panel-note">Trois tentatives en dix minutes bannissent une adresse une heure, puis un jour, puis trente jours. Votre réseau et votre proxy ne sont jamais bannis, et un téléphone accepté passe toujours.</p>
        </div>
      </div>
      {error && <div className="alert" role="alert"><span>{error}</span></div>}
      {data && data.bans.length > 0 && (
        <div className="table-scroll flat">
          <CardTable className="sessions-table">
            <thead><tr><th>Adresse bannie</th><th>Jusqu'au</th><th><span className="sr-only">Actions</span></th></tr></thead>
            <tbody>
              {data.bans.map((ban) => (
                <tr key={ban.address}>
                  <td><strong>{ban.address}</strong><span className="cell-sub">Bannie {ban.times} fois</span></td>
                  <td>{when(ban.until)}</td>
                  <td className="row-actions"><button className="text-button" onClick={() => void lift(ban.address)}>Lever</button></td>
                </tr>
              ))}
            </tbody>
          </CardTable>
        </div>
      )}
      {data && data.items.length === 0 && <p className="muted-line">Aucune tentative refusée ces 30 derniers jours.</p>}
      {data && data.items.length > 0 && (
        <div className="table-scroll flat">
          <CardTable className="sessions-table">
            <thead><tr><th>Tentative</th><th>Par</th><th>Nombre</th><th>Dernière</th></tr></thead>
            <tbody>
              {data.items.map((item) => (
                <tr key={item.id}>
                  <td><strong>{item.label}</strong><span className="cell-sub">{item.address}</span></td>
                  <td>{ZONES[item.zone] ?? item.zone}</td>
                  <td>{item.count}</td>
                  <td>{when(item.last_at)}</td>
                </tr>
              ))}
            </tbody>
          </CardTable>
        </div>
      )}
      {sensitive.prompt}
    </section>
  );
}
