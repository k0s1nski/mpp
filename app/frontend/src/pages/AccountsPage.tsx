import { useCallback, useEffect, useState } from "react";
import {
  accountKindLabels,
  ApiError,
  errorMessage,
  request,
  type Account,
  type AccountBalance,
  type AssetGroup,
  type BankConnection,
  type BankList,
} from "../api";
import { useCanEdit } from "../auth/currentUser";
import { useSensitiveAction } from "../auth/useSensitiveAction";
import { money } from "../format";

const RETURN_NOTICES: Record<string, { kind: "notice" | "alert"; text: string }> = {
  liee: { kind: "notice", text: "Banque reliée : vos comptes apparaissent ci-dessous. Les mouvements arrivent à la prochaine collecte." },
  refusee: { kind: "alert", text: "L'accès n'a pas été accordé ou le lien a expiré. Recommencez depuis cette page." },
  erreur: { kind: "alert", text: "La banque n'a pas pu être reliée. Réessayez plus tard." },
};

const CONNECT_ERRORS: Record<string, string> = {
  not_configured: "Renseignez d'abord l'identifiant et la clé Enable Banking dans Réglages › Banques.",
  public_url_missing: "Renseignez d'abord l'adresse publique (https) dans Réglages › Banques.",
  invalid_private_key: "La clé privée enregistrée dans Réglages › Banques n'est pas lisible.",
  access_refused: "Enable Banking refuse l'application. Vérifiez dans son panneau que l'application est activée (en mode restreint : « Activate by linking accounts », en reliant vos comptes), et que l'identifiant et la clé de Réglages › Banques sont bien les siens.",
  rejected: "Enable Banking a refusé la demande pour cette banque. Essayez un autre pays ou une autre banque.",
};

const COUNTRY_NAMES: Record<string, string> = {
  FR: "France", BE: "Belgique", DE: "Allemagne", ES: "Espagne", IE: "Irlande", IT: "Italie", LT: "Lituanie",
  LU: "Luxembourg", NL: "Pays-Bas", PT: "Portugal",
};

const WARNING_DAYS = 14;

function returnCode(): string | null {
  const query = window.location.hash.split("?")[1] ?? "";
  return new URLSearchParams(query).get("banque");
}

function dayMonth(value: string | null): string {
  if (!value) return "";
  const [year, month, day] = value.slice(0, 10).split("-");
  return `${day}/${month}/${year}`;
}

function sourceLabel(balance: AccountBalance | undefined): string {
  if (!balance) return "";
  if (balance.source === "reported") return balance.reported_on ? `Banque · ${dayMonth(balance.reported_on)}` : "Banque · en attente";
  if (balance.source === "manual") return "Saisi à la main";
  return "Calculé";
}

export default function AccountsPage() {
  const canEdit = useCanEdit();
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [balances, setBalances] = useState<Record<number, AccountBalance>>({});
  const [groups, setGroups] = useState<AssetGroup[]>([]);
  const [connections, setConnections] = useState<BankConnection[]>([]);
  const [country, setCountry] = useState("FR");
  const [bankList, setBankList] = useState<BankList | null>(null);
  const [bank, setBank] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [notice] = useState(() => RETURN_NOTICES[returnCode() ?? ""] ?? null);
  const sensitive = useSensitiveAction(setError);

  const load = useCallback(async () => {
    try {
      const [accountData, balanceData, groupData, connectionData] = await Promise.all([
        request<Account[]>("/api/accounts"),
        request<AccountBalance[]>("/api/accounts/balances"),
        request<AssetGroup[]>("/api/groups"),
        request<BankConnection[]>("/api/banking/connections"),
      ]);
      setAccounts(accountData);
      setBalances(Object.fromEntries(balanceData.map((item) => [item.account_id, item])));
      setGroups(groupData);
      setConnections(connectionData);
    } catch (failure) {
      setError(errorMessage(failure, "Les comptes n'ont pas pu être chargés."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  useEffect(() => {
    if (!canEdit) return;
    setBankList(null);
    request<BankList>(`/api/banking/institutions?country=${country}`)
      .then((data) => {
        setBankList(data);
        setBank((current) => (data.banks.some((item) => item.name === current) ? current : data.banks[0]?.name ?? ""));
      })
      .catch((failure) => setError(errorMessage(failure, "La liste des banques n'a pas pu être chargée.")));
  }, [canEdit, country]);

  function connect(target: { institution_id: number } | { aspsp_name: string; country: string }) {
    setError("");
    void sensitive.run(async (headers) => {
      try {
        const { url } = await request<{ url: string }>("/api/banking/connect", {
          method: "POST", headers, body: JSON.stringify(target),
        });
        window.location.assign(url);
      } catch (failure) {
        if (failure instanceof ApiError && failure.code && CONNECT_ERRORS[failure.code]) {
          setError(CONNECT_ERRORS[failure.code]);
          return;
        }
        throw failure;
      }
    });
  }

  const visible = accounts.filter((account) => !account.parent_account_id || balances[account.id]);
  const shownGroups = groups
    .map((group) => ({ group, members: visible.filter((account) => account.asset_group_id === group.id) }))
    .filter((entry) => entry.members.length > 0);
  const ungrouped = visible.filter((account) => !groups.some((group) => group.id === account.asset_group_id));
  const amount = (account: Account) => Number(balances[account.id]?.amount ?? 0);
  const groupTotal = (members: Account[]) => members.reduce((sum, account) => sum + amount(account), 0);
  const netWorth = shownGroups.filter((entry) => entry.group.in_net_worth).reduce((sum, entry) => sum + groupTotal(entry.members), 0);
  const incomplete = visible.some((account) => balances[account.id] && balances[account.id].amount === null);
  const attention = connections.filter((c) => c.status === "expired" || (c.status === "active" && c.days_left !== null && c.days_left <= WARNING_DAYS));

  return (
    <>
      <section className="page-heading">
        <div>
          <h1>Comptes</h1>
          <p className="subtitle">Banques reliées, comptes-titres et épargne, regroupés comme dans vos réglages.</p>
        </div>
      </section>

      {notice && <div className={notice.kind} role={notice.kind === "alert" ? "alert" : "status"}><span>{notice.text}</span></div>}
      {error && <div className="alert" role="alert"><span>{error}</span><button onClick={() => setError("")} aria-label="Fermer le message">×</button></div>}

      {attention.map((connection) => (
        <div key={connection.id} className="alert consent-banner" role="alert">
          <span>
            {connection.status === "expired"
              ? `L'accès à ${connection.institution} a expiré : les soldes et mouvements ne sont plus mis à jour.`
              : `L'accès à ${connection.institution} expire dans ${connection.days_left} jour${connection.days_left === 1 ? "" : "s"}.`}
          </span>
          {canEdit && <button className="button button-primary button-small" onClick={() => connect({ institution_id: connection.institution_id })}>Renouveler l'accès</button>}
        </div>
      ))}

      <section className="panel" aria-labelledby="net-worth-title">
        <div className="panel-heading net-worth-heading">
          <h2 id="net-worth-title">Patrimoine net</h2>
          <strong className="net-worth-amount">{loading ? "…" : money(netWorth)}</strong>
        </div>
        {incomplete && <p className="muted-line">Certains soldes sont inconnus : le total est partiel.</p>}
        {shownGroups.map(({ group, members }) => (
          <section key={group.id} className="account-group" aria-label={group.name}>
            <div className="account-group-heading">
              <h3>{group.name}{!group.in_net_worth && <small className="cell-sub">hors patrimoine</small>}</h3>
              <span>{money(groupTotal(members))}</span>
            </div>
            <ul className="account-list">
              {members.map((account) => (
                <li key={account.id}>
                  <div>
                    <strong>{account.name}</strong>
                    <small className="cell-sub">
                      {account.parent_account_id ? "Poche" : accountKindLabels[account.kind]} · {account.broker}
                      {account.iban_masked && <> · {account.iban_masked}</>}
                    </small>
                  </div>
                  <div className="account-amount">
                    <span>{balances[account.id]?.amount == null ? "—" : money(balances[account.id].amount)}</span>
                    <small className="cell-sub">{sourceLabel(balances[account.id])}</small>
                  </div>
                </li>
              ))}
            </ul>
          </section>
        ))}
        {ungrouped.length > 0 && <p className="muted-line">{ungrouped.length} compte(s) sans regroupement : choisissez-le dans Réglages › Regroupements.</p>}
        {!loading && visible.length === 0 && <p className="muted-line">Aucun compte pour l'instant.</p>}
      </section>

      <section className="panel" aria-labelledby="banks-title">
        <div className="panel-heading"><h2 id="banks-title">Banques reliées</h2></div>
        {connections.length === 0 ? <p className="muted-line">Aucune banque reliée.</p> : (
          <ul className="account-list">
            {connections.map((connection) => (
              <li key={connection.id}>
                <div>
                  <strong>{connection.institution}</strong>
                  <small className="cell-sub">
                    {connection.accounts.map((account) => account.name).join(", ") || "Aucun compte"}
                  </small>
                </div>
                <div className="account-amount">
                  <span>{connection.status === "active" ? "Active" : connection.status === "expired" ? "Expirée" : connection.status === "revoked" ? "Déliée" : "En erreur"}</span>
                  <small className="cell-sub">
                    {connection.status === "active" && connection.valid_until ? `jusqu'au ${dayMonth(connection.valid_until)}` : ""}
                  </small>
                </div>
              </li>
            ))}
          </ul>
        )}
        {canEdit && (
          <div className="form-row bank-connect">
            <div className="field">
              <label htmlFor="bank-country">Pays de la banque</label>
              <select id="bank-country" value={country} onChange={(event) => setCountry(event.target.value)}>
                {(bankList?.countries ?? ["FR"]).map((code) => <option key={code} value={code}>{COUNTRY_NAMES[code] ?? code}</option>)}
              </select>
            </div>
            <div className="field">
              <label htmlFor="bank-choice">Banque</label>
              <select id="bank-choice" value={bank} onChange={(event) => setBank(event.target.value)} disabled={!bankList || bankList.banks.length === 0}>
                {(bankList?.banks ?? []).map((item) => <option key={item.name} value={item.name}>{item.name}</option>)}
              </select>
            </div>
            <button className="button button-primary" disabled={!bank} onClick={() => connect({ aspsp_name: bank, country })}>Relier une banque</button>
          </div>
        )}
        {canEdit && bankList?.source === "known" && (
          <p className="muted-line">{CONNECT_ERRORS[bankList.error_code ?? ""] ?? "La liste complète des banques d'Enable Banking n'a pas pu être chargée."} Seules les banques déjà connues sont proposées.</p>
        )}
        <p className="muted-line">L'accord donné à la banque dure 90 jours. Vos identifiants bancaires ne passent jamais par l'application.</p>
      </section>
      {sensitive.prompt}
    </>
  );
}
