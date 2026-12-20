import { useCallback, useEffect, useState, type FormEvent, useRef } from "react";

import {
  accountKindLabels,
  errorMessage,
  groupRoleLabels,
  request,
  SECURITIES_ACCOUNT_KINDS,
  type Account,
  type AssetGroup,
  type GroupRole,
} from "../api";
import ConfirmDialog from "../components/ConfirmDialog";

const ROLES = Object.keys(groupRoleLabels) as GroupRole[];
const amountFormat = new Intl.NumberFormat("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

/** "1 234,50" or "1234.5" typed by the owner, sent as "1234.50". */
function parseAmount(text: string): string | null {
  const cleaned = text.replace(/[\s\u202f€]/g, "").replace(",", ".");
  return /^-?\d+(\.\d{1,2})?$/.test(cleaned) ? cleaned : null;
}

function showTarget(value: string | null | undefined): string {
  return value == null ? "" : String(Number(value)).replace(".", ",");
}

function showAmount(value: string | null | undefined): string {
  return value == null ? "" : amountFormat.format(Number(value));
}

/**
 * Réglages › Regroupements (admins): the owner decides what counts as cash, savings…
 * Each account and pocket belongs to one group; pockets carve an amount out of their parent.
 */
export default function GroupsSettings({ onChanged }: { onChanged?: () => void }) {
  const [groups, setGroups] = useState<AssetGroup[]>([]);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [error, setError] = useState("");
  const [adding, setAdding] = useState(false);
  const [newGroup, setNewGroup] = useState({ name: "", role: "other" as GroupRole });
  const [names, setNames] = useState<Record<number, string>>({});
  const [targets, setTargets] = useState<Record<number, string>>({});
  const receivedTargets = useRef<Record<number, string>>({});
  const [pocket, setPocket] = useState<{ parent: string; name: string; balance: string; group: string } | null>(null);
  const [toDelete, setToDelete] = useState<AssetGroup | null>(null);

  const load = useCallback(async () => {
    try {
      const [groupData, accountData] = await Promise.all([
        request<AssetGroup[]>("/api/groups"),
        request<Account[]>("/api/accounts"),
      ]);
      setGroups(groupData);
      setNames(Object.fromEntries(groupData.map((group) => [group.id, group.name])));
      // A target being typed in another row survives the reload that follows a save.
      setTargets((current) => Object.fromEntries(groupData.map((group) => {
        const typed = current[group.id];
        const editing = typed !== undefined && group.id in receivedTargets.current && typed !== receivedTargets.current[group.id];
        return [group.id, editing ? typed : showTarget(group.target_pct)];
      })));
      receivedTargets.current = Object.fromEntries(groupData.map((group) => [group.id, showTarget(group.target_pct)]));
      setAccounts(accountData);
    } catch (failure) {
      setError(errorMessage(failure, "Les regroupements n'ont pas pu être chargés."));
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  async function act(action: () => Promise<unknown>) {
    setError("");
    try {
      await action();
      await load();
      onChanged?.();
    } catch (failure) {
      setError(errorMessage(failure, "La modification n'a pas pu être enregistrée."));
      await load();
    }
  }

  const patchGroup = (group: AssetGroup, body: Partial<AssetGroup>) => act(() =>
    request(`/api/groups/${group.id}`, { method: "PATCH", body: JSON.stringify(body) }));
  const patchAccount = (account: Account, body: Partial<Account>) => act(() =>
    request(`/api/accounts/${account.id}`, { method: "PATCH", body: JSON.stringify(body) }));

  function rename(group: AssetGroup) {
    const name = (names[group.id] ?? "").trim();
    if (!name || name === group.name) {
      setNames((current) => ({ ...current, [group.id]: group.name }));
      return;
    }
    void patchGroup(group, { name });
  }

  /** Target share of net worth (ADR 0027): blank clears it; the API refuses a total above 100 %. */
  function saveTarget(group: AssetGroup) {
    const text = (targets[group.id] ?? "").trim();
    if (text === showTarget(group.target_pct)) return;
    const cleaned = text.replace(/[\s%]/g, "").replace(",", ".");
    if (text !== "" && !(/^\d{1,3}(\.\d{1,2})?$/.test(cleaned) && Number(cleaned) <= 100)) {
      setError(`Cible invalide pour « ${group.name} » : un pourcentage entre 0 et 100.`);
      setTargets((current) => ({ ...current, [group.id]: showTarget(group.target_pct) }));
      return;
    }
    void patchGroup(group, { target_pct: text === "" ? null : cleaned });
  }

  function addGroup(event: FormEvent) {
    event.preventDefault();
    void act(async () => {
      await request("/api/groups", { method: "POST", body: JSON.stringify({ ...newGroup, name: newGroup.name.trim() }) });
      setAdding(false);
      setNewGroup({ name: "", role: "other" });
    });
  }

  function addPocket(event: FormEvent) {
    event.preventDefault();
    if (!pocket) return;
    const balance = parseAmount(pocket.balance);
    if (balance === null) {
      setError("Saisissez le montant de la poche, par exemple 300 ou 300,50.");
      return;
    }
    const parent = accounts.find((account) => String(account.id) === pocket.parent);
    void act(async () => {
      await request("/api/accounts", { method: "POST", body: JSON.stringify({
        name: pocket.name.trim(), kind: "pocket", broker: parent?.broker ?? "Manuel", parent_account_id: Number(pocket.parent),
        manual_balance: balance, ...(pocket.group ? { asset_group_id: Number(pocket.group) } : {}),
      }) });
      setPocket(null);
    });
  }

  function saveBalance(account: Account, text: string) {
    if (text.trim() === showAmount(account.manual_balance)) return;
    const balance = text.trim() === "" ? null : parseAmount(text);
    if (text.trim() !== "" && balance === null) {
      setError(`Montant invalide pour « ${account.name} ».`);
      return;
    }
    void patchAccount(account, { manual_balance: balance });
  }

  const byId = new Map(accounts.map((account) => [account.id, account]));
  const parents = accounts.filter((account) => account.kind === "current" || account.kind === "savings");

  return (
    <section className="panel settings-group" aria-labelledby="group-groups">
      <div className="panel-heading">
        <div>
          <h2 id="group-groups">Regroupements</h2>
          <p className="panel-note">Vous décidez de ce qui compte comme liquidités, épargne ou placements. Les totaux de l'accueil suivent ces regroupements ; une poche est retirée du solde de son compte, jamais comptée deux fois.</p>
        </div>
        {!adding && <button className="button button-quiet button-small" onClick={() => setAdding(true)}>Nouveau regroupement</button>}
      </div>
      {error && <div className="alert" role="alert"><span>{error}</span><button onClick={() => setError("")} aria-label="Fermer le message">×</button></div>}

      {adding && (
        <form className="invite-form" onSubmit={addGroup}>
          <label htmlFor="new-group-name">Nom du regroupement</label>
          <input id="new-group-name" required maxLength={60} value={newGroup.name} onChange={(event) => setNewGroup({ ...newGroup, name: event.target.value })} />
          <label htmlFor="new-group-role">Nature</label>
          <select id="new-group-role" value={newGroup.role} onChange={(event) => setNewGroup({ ...newGroup, role: event.target.value as GroupRole })}>
            {ROLES.map((role) => <option key={role} value={role}>{groupRoleLabels[role]}</option>)}
          </select>
          <div className="modal-actions">
            <button type="button" className="button button-quiet" onClick={() => setAdding(false)}>Annuler</button>
            <button className="button button-primary">Créer</button>
          </div>
        </form>
      )}

      <div className="table-scroll flat">
        <table className="users-table">
          <thead><tr><th>Regroupement</th><th>Nature</th><th>Dans le patrimoine</th><th>Cible</th><th><span className="sr-only">Actions</span></th></tr></thead>
          <tbody>
            {groups.map((group) => (
              <tr key={group.id}>
                <td>
                  <input aria-label={`Nom du regroupement ${group.name}`} maxLength={60} value={names[group.id] ?? group.name}
                    onChange={(event) => setNames((current) => ({ ...current, [group.id]: event.target.value }))}
                    onBlur={() => rename(group)}
                    onKeyDown={(event) => { if (event.key === "Enter") (event.target as HTMLInputElement).blur(); }} />
                </td>
                <td>
                  <select aria-label={`Nature de ${group.name}`} value={group.role} onChange={(event) => void patchGroup(group, { role: event.target.value as GroupRole })}>
                    {ROLES.map((role) => <option key={role} value={role}>{groupRoleLabels[role]}</option>)}
                  </select>
                </td>
                <td>
                  <label className="check-label">
                    <input type="checkbox" checked={group.in_net_worth} onChange={(event) => void patchGroup(group, { in_net_worth: event.target.checked })} />
                    <span className="sr-only">Compter {group.name} dans le patrimoine</span>
                    <span aria-hidden="true">{group.in_net_worth ? "Oui" : "Non"}</span>
                  </label>
                </td>
                <td>
                  <input className="rate-input" inputMode="decimal" aria-label={`Cible de ${group.name} en pourcentage du patrimoine`}
                    placeholder="—" disabled={!group.in_net_worth} value={targets[group.id] ?? ""}
                    onChange={(event) => setTargets((current) => ({ ...current, [group.id]: event.target.value }))}
                    onBlur={() => saveTarget(group)}
                    onKeyDown={(event) => { if (event.key === "Enter") (event.target as HTMLInputElement).blur(); }} />
                  <span aria-hidden="true"> %</span>
                </td>
                <td className="row-actions">
                  <button className="text-button danger" onClick={() => setToDelete(group)}>Supprimer</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="panel-heading subheading">
        <div><h3>Comptes et poches</h3></div>
        {!pocket && parents.length > 0 && (
          <button className="button button-quiet button-small" onClick={() => setPocket({ parent: String(parents[0].id), name: "", balance: "", group: "" })}>Ajouter une poche</button>
        )}
      </div>

      {pocket && (
        <form className="invite-form" onSubmit={addPocket}>
          <label htmlFor="pocket-parent">Compte parent</label>
          <select id="pocket-parent" value={pocket.parent} onChange={(event) => setPocket({ ...pocket, parent: event.target.value })}>
            {parents.map((account) => <option key={account.id} value={account.id}>{account.name}</option>)}
          </select>
          <label htmlFor="pocket-name">Nom de la poche</label>
          <input id="pocket-name" required maxLength={80} value={pocket.name} onChange={(event) => setPocket({ ...pocket, name: event.target.value })} />
          <label htmlFor="pocket-balance">Montant (€)</label>
          <input id="pocket-balance" required inputMode="decimal" value={pocket.balance} onChange={(event) => setPocket({ ...pocket, balance: event.target.value })} />
          <label htmlFor="pocket-group">Regroupement</label>
          <select id="pocket-group" value={pocket.group} onChange={(event) => setPocket({ ...pocket, group: event.target.value })}>
            <option value="">Comme le compte parent</option>
            {groups.map((group) => <option key={group.id} value={group.id}>{group.name}</option>)}
          </select>
          <div className="modal-actions">
            <button type="button" className="button button-quiet" onClick={() => setPocket(null)}>Annuler</button>
            <button className="button button-primary">Ajouter la poche</button>
          </div>
        </form>
      )}

      <div className="table-scroll flat">
        <table className="users-table">
          <thead><tr><th>Compte</th><th>Regroupement</th><th>Solde saisi</th></tr></thead>
          <tbody>
            {accounts.map((account) => {
              const parent = account.parent_account_id ? byId.get(account.parent_account_id) : undefined;
              const manual = !SECURITIES_ACCOUNT_KINDS.includes(account.kind);
              return (
                <tr key={account.id}>
                  <td>
                    <strong>{account.name}</strong>
                    <span className="cell-sub">{parent ? `Poche de ${parent.name}` : accountKindLabels[account.kind]}</span>
                  </td>
                  <td>
                    <select aria-label={`Regroupement de ${account.name}`} value={account.asset_group_id ?? ""}
                      onChange={(event) => void patchAccount(account, { asset_group_id: Number(event.target.value) })}>
                      {account.asset_group_id == null && <option value="">—</option>}
                      {groups.map((group) => <option key={group.id} value={group.id}>{group.name}</option>)}
                    </select>
                  </td>
                  <td>
                    {manual ? (
                      <input aria-label={`Solde de ${account.name}`} inputMode="decimal" key={`${account.id}-${account.manual_balance}`}
                        defaultValue={showAmount(account.manual_balance)} placeholder="—"
                        onBlur={(event) => saveBalance(account, event.target.value)}
                        onKeyDown={(event) => { if (event.key === "Enter") (event.target as HTMLInputElement).blur(); }} />
                    ) : <span className="muted-line">Calculé</span>}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {toDelete && (
        <ConfirmDialog title={`Supprimer le regroupement ${toDelete.name} ?`} confirmLabel="Supprimer" danger
          onConfirm={() => { const group = toDelete; setToDelete(null); void act(() => request(`/api/groups/${group.id}`, { method: "DELETE" })); }}
          onClose={() => setToDelete(null)}>
          <p className="muted-line">Un regroupement qui contient encore des comptes ne peut pas être supprimé : déplacez-les d'abord.</p>
        </ConfirmDialog>
      )}
    </section>
  );
}
