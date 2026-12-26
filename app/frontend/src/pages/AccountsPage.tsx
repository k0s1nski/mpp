import { useCallback, useEffect, useState } from "react";
import {
  accountKindLabels,
  ApiError,
  errorMessage,
  request,
  type Account,
  type AccountBalance,
  type AssetGroup,
  type BalanceHistory,
  type BankConnection,
  type HistoryPoint,
} from "../api";
import { useCanEdit } from "../auth/currentUser";
import { useSensitiveAction } from "../auth/useSensitiveAction";
import AccountDetail from "../components/AccountDetail";
import AddAccountDialog from "../components/AddAccountDialog";
import { connectErrors } from "../components/bankErrors";
import ConfirmDialog from "../components/ConfirmDialog";
import HistoryChart from "../components/HistoryChart";
import PeriodPicker, { type Period } from "../components/PeriodPicker";
import Sparkline from "../components/Sparkline";
import { dateTime, money, shortDay, signedMoney, trendClass } from "../format";
import { useBackgroundTask } from "../hooks/useBackgroundTask";

const RETURN_NOTICES: Record<string, { kind: "notice" | "alert"; text: string }> = {
  liee: { kind: "notice", text: "Banque reliée : vos comptes apparaissent ci-dessous. Les mouvements arrivent à la prochaine collecte." },
  refusee: { kind: "alert", text: "L'accès n'a pas été accordé ou le lien a expiré. Recommencez depuis cette page." },
  erreur: { kind: "alert", text: "La banque n'a pas pu être reliée. Réessayez plus tard." },
};

const WARNING_DAYS = 14;

function returnCode(): string | null {
  const query = window.location.hash.split("?")[1] ?? "";
  return new URLSearchParams(query).get("banque");
}

const STATUS_LABELS: Record<BankConnection["status"], string> = {
  active: "Active", expired: "Expirée", revoked: "Déliée", error: "En erreur",
};

/** Change between the first and last known points; null when there is nothing to compare. */
function change(points: HistoryPoint[]): number | null {
  return points.length < 2 ? null : Number(points[points.length - 1].amount) - Number(points[0].amount);
}

function sourceLabel(balance: AccountBalance | undefined): string {
  if (!balance) return "";
  if (balance.source === "reported") return balance.reported_on ? `Banque · ${shortDay(balance.reported_on)}` : "Banque · en attente";
  if (balance.source === "manual") return "Saisi à la main";
  return "Calculé";
}

export default function AccountsPage({ onChanged }: { onChanged: () => Promise<void> }) {
  const canEdit = useCanEdit();
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [balances, setBalances] = useState<Record<number, AccountBalance>>({});
  const [groups, setGroups] = useState<AssetGroup[]>([]);
  const [connections, setConnections] = useState<BankConnection[]>([]);
  const [period, setPeriod] = useState<Period>("90");
  const [history, setHistory] = useState<BalanceHistory | null>(null);
  const [historyFailed, setHistoryFailed] = useState(false);
  const [opened, setOpened] = useState<number | null>(null);
  const [adding, setAdding] = useState(false);
  const [connectError, setConnectError] = useState("");
  const [toUnlink, setToUnlink] = useState<BankConnection | null>(null);
  const [created, setCreated] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [notice] = useState(() => RETURN_NOTICES[returnCode() ?? ""] ?? null);
  // The error shows where the link was started: in the open dialog, else on the page.
  const reportConnect = useCallback((message: string) => { setConnectError(message); setError(message); }, []);
  const sensitive = useSensitiveAction(reportConnect);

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

  const loadHistory = useCallback(async () => {
    try {
      setHistory(await request<BalanceHistory>(`/api/accounts/history${period === "all" ? "" : `?days=${period}`}`));
      setHistoryFailed(false);
    } catch {
      setHistoryFailed(true);
    }
  }, [period]);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => { void loadHistory(); }, [loadHistory]);

  const refresh = useCallback(async () => { await Promise.all([load(), loadHistory(), onChanged()]); }, [load, loadHistory, onChanged]);
  const sync = useBackgroundTask({
    startPath: "/api/collection/banks",
    pollPath: (id) => `/api/collection/run/${encodeURIComponent(id)}`,
    describeSuccess: () => "Synchronisation terminée.",
    onFinished: refresh,
  });
  const closeDialog = useCallback(() => { setAdding(false); setConnectError(""); setError(""); }, []);

  async function unlink(connection: BankConnection) {
    setToUnlink(null);
    try {
      await request(`/api/banking/connections/${connection.id}`, { method: "DELETE" });
      await load();
    } catch (failure) {
      setError(errorMessage(failure, "La banque n'a pas pu être déliée."));
    }
  }

  function connect(target: { institution_id: number } | { aspsp_name: string; country: string }) {
    reportConnect("");
    void sensitive.run(async (headers) => {
      try {
        const { url } = await request<{ url: string }>("/api/banking/connect", {
          method: "POST", headers, body: JSON.stringify(target),
        });
        window.location.assign(url);
      } catch (failure) {
        if (failure instanceof ApiError && failure.code && connectErrors[failure.code]) {
          reportConnect(connectErrors[failure.code]);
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
  const pointsOf = (account: Account) => history?.accounts.find((item) => item.account_id === account.id)?.points ?? [];
  const netWorthChange = change(history?.net_worth ?? []);
  const linked = connections.filter((connection) => connection.status !== "revoked");
  const attention = connections.filter((c) => c.status === "expired" || (c.status === "active" && c.days_left !== null && c.days_left <= WARNING_DAYS));

  return (
    <>
      <section className="page-heading">
        <div>
          <h1>Comptes</h1>
          <p className="subtitle">Banques reliées, comptes-titres et épargne, regroupés comme dans vos réglages.</p>
        </div>
        {canEdit && <button type="button" className="button button-primary" onClick={() => { closeDialog(); setCreated(""); setAdding(true); }}>Ajouter un compte</button>}
      </section>

      {notice && <div className={notice.kind} role={notice.kind === "alert" ? "alert" : "status"}><span>{notice.text}</span></div>}
      {created && <div className="notice" role="status"><span>« {created} » est ajouté.</span></div>}
      {error && !adding && <div className="alert" role="alert"><span>{error}</span><button onClick={() => setError("")} aria-label="Fermer le message">×</button></div>}

      {attention.map((connection) => (
        <div key={connection.id} className="alert consent-banner" role="alert">
          <span>
            {connection.status === "expired"
              ? `L'accès à ${connection.institution} a expiré : les soldes et mouvements ne sont plus mis à jour.`
              : `L'accès à ${connection.institution} expire dans ${connection.days_left} jour${connection.days_left === 1 ? "" : "s"}.`}
          </span>
          {canEdit && <button type="button" className="button button-primary button-small" onClick={() => connect({ institution_id: connection.institution_id })}>Renouveler l'accès</button>}
        </div>
      ))}

      <section className="panel net-worth-panel" aria-labelledby="net-worth-title">
        <div className="panel-heading net-worth-heading">
          <div>
            <h2 id="net-worth-title">Patrimoine net</h2>
            <strong className="net-worth-amount">{loading ? "…" : money(netWorth)}</strong>
            {netWorthChange !== null && (
              <span className="net-worth-change">
                <strong className={trendClass(netWorthChange)}>{signedMoney(netWorthChange)}</strong> depuis le {shortDay(history!.net_worth[0].date)}
              </span>
            )}
          </div>
          <PeriodPicker value={period} onChange={setPeriod} />
        </div>
        {incomplete && <p className="muted-line">Certains soldes sont inconnus : le total est partiel.</p>}
        {historyFailed ? <p className="muted-line">L'évolution n'a pas pu être chargée.</p>
          : history === null ? <div className="chart-empty">Chargement…</div>
          : <HistoryChart points={history.net_worth} label="Évolution du patrimoine net" />}
      </section>

      <section className="panel" aria-labelledby="accounts-title">
        <div className="panel-heading"><h2 id="accounts-title">Vos comptes</h2></div>
        {shownGroups.map(({ group, members }) => (
          <section key={group.id} className="account-group" aria-label={group.name}>
            <div className="account-group-heading">
              <h3>{group.name}{!group.in_net_worth && <small className="cell-sub">hors patrimoine</small>}</h3>
              <span>{money(groupTotal(members))}</span>
            </div>
            <ul className="account-list">
              {members.map((account) => {
                const points = pointsOf(account);
                const delta = change(points);
                const isOpen = opened === account.id;
                return (
                  <li key={account.id} className="account-item">
                    <button type="button" className="account-row" aria-expanded={isOpen} onClick={() => setOpened(isOpen ? null : account.id)}>
                      <span className="account-name">
                        <strong>{account.name}</strong>
                        <small className="cell-sub">
                          {account.parent_account_id ? "Poche" : accountKindLabels[account.kind]} · {account.broker}
                          {account.iban_masked && <> · {account.iban_masked}</>}
                        </small>
                      </span>
                      <Sparkline values={points.map((point) => Number(point.amount))} />
                      <span className="account-amount">
                        <strong>{balances[account.id]?.amount == null ? "—" : money(balances[account.id].amount)}</strong>
                        {delta !== null && <small className={`cell-sub ${trendClass(delta)}`}>{signedMoney(delta)}</small>}
                        <small className="cell-sub">{sourceLabel(balances[account.id])}</small>
                      </span>
                    </button>
                    {isOpen && <AccountDetail account={account} groups={groups} points={points} onSaved={refresh} />}
                  </li>
                );
              })}
            </ul>
          </section>
        ))}
        {ungrouped.length > 0 && <p className="muted-line">{ungrouped.length} compte(s) sans regroupement : choisissez-le dans Réglages › Regroupements.</p>}
        {!loading && visible.length === 0 && <p className="muted-line">Aucun compte pour l'instant.</p>}
      </section>

      <section className="panel" aria-labelledby="banks-title">
        <div className="panel-heading">
          <h2 id="banks-title">Banques reliées</h2>
          {canEdit && linked.some((connection) => connection.status === "active") && (
            <button type="button" className="button button-quiet button-small" disabled={sync.running} onClick={() => void sync.start()}>
              {sync.running ? "Synchronisation…" : "Synchroniser"}
            </button>
          )}
        </div>
        {!sync.running && sync.outcome && <p className={`job-feedback ${sync.outcome.kind}`} role="status">{sync.outcome.message}</p>}
        {linked.length === 0 ? <p className="muted-line">Aucune banque reliée.</p> : (
          <ul className="account-list">
            {linked.map((connection) => (
              <li key={connection.id}>
                <div>
                  <strong>{connection.institution}</strong>
                  <small className="cell-sub">{connection.accounts.map((account) => account.name).join(", ") || "Aucun compte"}</small>
                  <small className="cell-sub">
                    {connection.last_success_at ? `Synchronisée le ${dateTime(connection.last_success_at)}` : "Pas encore synchronisée"}
                    {connection.last_error_code && " · la dernière tentative a échoué"}
                  </small>
                </div>
                <div className="account-amount">
                  <span>{STATUS_LABELS[connection.status]}</span>
                  <small className="cell-sub">
                    {connection.status === "active" && connection.valid_until ? `jusqu'au ${shortDay(connection.valid_until)}` : ""}
                  </small>
                  {canEdit && <button type="button" className="text-button danger" aria-label={`Délier ${connection.institution}`} onClick={() => setToUnlink(connection)}>Délier</button>}
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
      {adding && (
        <AddAccountDialog connectError={connectError} onConnect={connect} onClose={closeDialog}
          onCreated={(name) => { closeDialog(); setCreated(name); void refresh(); }} />
      )}
      {toUnlink && (
        <ConfirmDialog title={`Délier ${toUnlink.institution} ?`} confirmLabel="Délier" danger
          onConfirm={() => void unlink(toUnlink)} onClose={() => setToUnlink(null)}>
          <p>Les soldes et mouvements ne seront plus mis à jour. Les comptes et leur historique restent, et vous pourrez relier la banque à nouveau.</p>
        </ConfirmDialog>
      )}
      {sensitive.prompt}
    </>
  );
}
