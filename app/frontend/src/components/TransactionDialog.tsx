import { useEffect, useMemo, useState, type FormEvent } from "react";
import {
  accountKindLabels,
  errorMessage,
  request,
  transactionLabels,
  type Account,
  type AccountKind,
  type Instrument,
  type SymbolMatch,
  type Transaction,
  type TransactionKind,
} from "../api";
import { today } from "../format";

export type DialogTarget =
  | { mode: "create"; accountId?: number; instrumentId?: number; kind?: TransactionKind }
  | { mode: "edit"; transaction: Transaction };

type Props = {
  target: DialogTarget;
  accounts: Account[];
  instruments: Instrument[];
  onClose: () => void;
  onSaved: () => Promise<void> | void;
};

type Choice = { symbol: string; name: string; instrumentId: number | null; kind: string };

type Form = {
  accountId: string;
  kind: TransactionKind;
  date: string;
  unitPrice: string;
  quantity: string;
  amount: string;
  fees: string;
  unlockDate: string;
  note: string;
};

const NEEDS_INSTRUMENT: TransactionKind[] = ["buy", "sell", "dividend"];
// Securities ledgers only; bank accounts come from Enable Banking or the Comptes screen.
const SECURITIES_ACCOUNT_KINDS: AccountKind[] = ["cto", "pea", "employee_savings"];
const TRADES: TransactionKind[] = ["buy", "sell"];

function initialForm(target: DialogTarget, accounts: Account[]): Form {
  if (target.mode === "edit") {
    const tx = target.transaction;
    return {
      accountId: String(tx.account_id), kind: tx.kind, date: tx.date, unitPrice: tx.unit_price ?? "",
      quantity: tx.quantity ?? "", amount: TRADES.includes(tx.kind) ? "" : tx.amount ?? "", fees: tx.fees && tx.fees !== "0" ? tx.fees : "",
      unlockDate: tx.unlock_date ?? "", note: tx.note ?? "",
    };
  }
  return {
    accountId: String(target.accountId ?? accounts[0]?.id ?? ""), kind: target.kind ?? "buy", date: today(),
    unitPrice: "", quantity: "", amount: "", fees: "", unlockDate: "", note: "",
  };
}

function toChoice(instrument: Instrument): Choice {
  return { symbol: instrument.symbol, name: instrument.name, instrumentId: instrument.id, kind: instrument.kind };
}

export default function TransactionDialog({ target, accounts, instruments, onClose, onSaved }: Props) {
  const editing = target.mode === "edit";
  const [knownAccounts, setKnownAccounts] = useState(accounts);
  const [form, setForm] = useState<Form>(() => initialForm(target, accounts));
  const initialInstrument = instruments.find((item) =>
    item.id === (target.mode === "edit" ? target.transaction.instrument_id : target.instrumentId));
  const [choice, setChoice] = useState<Choice | null>(initialInstrument ? toChoice(initialInstrument) : null);
  const [query, setQuery] = useState(initialInstrument?.symbol ?? "");
  const [remote, setRemote] = useState<SymbolMatch[]>([]);
  const [searchError, setSearchError] = useState("");
  const [activeOption, setActiveOption] = useState(-1);
  const [newAccount, setNewAccount] = useState<{ name: string; kind: AccountKind; broker: string } | null>(null);
  const [newFund, setNewFund] = useState<{ name: string; symbol: string; tracks: string } | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");

  const account = knownAccounts.find((item) => String(item.id) === form.accountId);
  const isEmployeeSavings = account?.kind === "employee_savings";
  const isTrade = TRADES.includes(form.kind);
  const showInstrument = form.kind !== "deposit" && form.kind !== "withdrawal";

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  const local = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle || choice?.symbol === query) return [];
    return instruments.filter((item) => item.symbol.toLowerCase().includes(needle) || item.name.toLowerCase().includes(needle)).map(toChoice);
  }, [instruments, query, choice]);

  useEffect(() => {
    const needle = query.trim();
    if (!needle || choice?.symbol === query) { setRemote([]); setSearchError(""); return; }
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      try {
        const results = await request<SymbolMatch[]>(`/api/instruments/search?query=${encodeURIComponent(needle)}`);
        if (!cancelled) { setRemote(results); setSearchError(""); }
      } catch (failure) {
        if (!cancelled) { setRemote([]); setSearchError(errorMessage(failure, "Recherche indisponible.")); }
      }
    }, 300);
    return () => { cancelled = true; window.clearTimeout(timer); };
  }, [query, choice]);

  const options: Choice[] = [
    ...local,
    ...remote.filter((match) => !local.some((item) => item.symbol === match.symbol))
      .map((match) => ({ symbol: match.symbol, name: match.name, instrumentId: null, kind: match.kind })),
  ];

  function choose(option: Choice) {
    setChoice(option);
    setQuery(option.symbol);
    setActiveOption(-1);
  }

  async function createAccount() {
    if (!newAccount) return;
    setError("");
    try {
      const created = await request<Account>("/api/accounts", { method: "POST", body: JSON.stringify(newAccount) });
      setKnownAccounts((items) => [...items, created]);
      setForm((current) => ({ ...current, accountId: String(created.id) }));
      setNewAccount(null);
    } catch (failure) {
      setError(errorMessage(failure, "Le compte n'a pas pu être créé."));
    }
  }

  async function instrumentId(): Promise<number | null> {
    if (!showInstrument) return null;
    if (newFund) {
      const created = await request<Instrument>("/api/instruments", {
        method: "POST",
        body: JSON.stringify({ symbol: newFund.symbol, name: newFund.name, kind: "fund", tracks_symbol: newFund.tracks }),
      });
      return created.id;
    }
    if (!choice) return null;
    if (choice.instrumentId !== null) return choice.instrumentId;
    const created = await request<Instrument>("/api/instruments", {
      method: "POST",
      body: JSON.stringify({ symbol: choice.symbol, name: choice.name, kind: choice.kind === "fund" ? "fund" : "share" }),
    });
    setChoice({ ...choice, instrumentId: created.id });
    return created.id;
  }

  function body(id: number | null): Record<string, unknown> {
    const values: Record<string, unknown> = { account_id: Number(form.accountId), kind: form.kind, date: form.date };
    if (id !== null) values.instrument_id = id;
    if (isTrade) {
      values.unit_price = Number(form.unitPrice);
      if (form.quantity) values.quantity = Number(form.quantity);
      else if (form.kind === "buy" && form.amount) values.amount = Number(form.amount);
      if (form.fees) values.fees = Number(form.fees);
    } else if (form.amount) {
      values.amount = Number(form.amount);
    }
    if (form.kind === "buy" && isEmployeeSavings && form.unlockDate) values.unlock_date = form.unlockDate;
    if (form.note.trim()) values.note = form.note.trim();
    return values;
  }

  async function save(addAnother: boolean) {
    setSaving(true);
    setError("");
    setSaved("");
    try {
      const id = await instrumentId();
      if (NEEDS_INSTRUMENT.includes(form.kind) && id === null) throw new Error("Choisissez une valeur dans la liste.");
      if (target.mode === "edit") {
        await request(`/api/transactions/${target.transaction.id}`, { method: "PATCH", body: JSON.stringify(body(id)) });
      } else {
        await request("/api/transactions", { method: "POST", body: JSON.stringify(body(id)) });
      }
      await onSaved();
      if (addAnother) {
        setForm((current) => ({ ...current, unitPrice: "", quantity: "", amount: "", fees: "", unlockDate: "", note: "" }));
        setChoice(null);
        setQuery("");
        setNewFund(null);
        setSaved("Opération enregistrée.");
      } else {
        onClose();
      }
    } catch (failure) {
      setError(errorMessage(failure, "L'opération n'a pas pu être enregistrée."));
    } finally {
      setSaving(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const submitter = (event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null;
    void save(submitter?.value === "another");
  }

  const set = (field: keyof Form) => (event: { target: { value: string } }) => setForm((current) => ({ ...current, [field]: event.target.value }));

  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section className="position-modal" role="dialog" aria-modal="true" aria-labelledby="transaction-form-title">
        <div className="modal-heading">
          <div>
            <p className="eyebrow">{editing ? "Correction" : "Saisie manuelle"}</p>
            <h2 id="transaction-form-title">{editing ? "Modifier l'opération" : "Nouvelle opération"}</h2>
          </div>
          <button className="icon-button" onClick={onClose} aria-label="Fermer">×</button>
        </div>
        {error && <div className="alert" role="alert"><span>{error}</span></div>}
        {saved && <div className="notice" role="status">{saved}</div>}

        {newAccount ? (
          <div className="inline-form">
            <label>Nom du compte<input value={newAccount.name} maxLength={80} onChange={(event) => setNewAccount({ ...newAccount, name: event.target.value })} /></label>
            <label htmlFor="new-account-kind">Type de compte</label>
            <select id="new-account-kind" value={newAccount.kind} onChange={(event) => setNewAccount({ ...newAccount, kind: event.target.value as AccountKind })}>
              {SECURITIES_ACCOUNT_KINDS.map((value) => <option key={value} value={value}>{accountKindLabels[value]}</option>)}
            </select>
            <label>Courtier<input value={newAccount.broker} maxLength={80} onChange={(event) => setNewAccount({ ...newAccount, broker: event.target.value })} /></label>
            <div className="modal-actions">
              <button type="button" className="button button-quiet" onClick={() => setNewAccount(null)}>Annuler</button>
              <button type="button" className="button button-primary" disabled={!newAccount.name.trim() || !newAccount.broker.trim()} onClick={() => void createAccount()}>Créer le compte</button>
            </div>
          </div>
        ) : null}

        <form onSubmit={submit}>
          <div className="form-row">
            <div className="field">
              <label htmlFor="transaction-account">Compte</label>
              <select id="transaction-account" required value={form.accountId} onChange={set("accountId")}>
                {knownAccounts.length === 0 && <option value="">Aucun compte</option>}
                {knownAccounts.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
              </select>
            </div>
            <div className="field">
              <label htmlFor="transaction-kind">Type</label>
              <select id="transaction-kind" value={form.kind} onChange={set("kind")}>
                {Object.entries(transactionLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </div>
          </div>
          {!newAccount && <button type="button" className="text-button" onClick={() => setNewAccount({ name: "", kind: "cto", broker: "" })}>Nouveau compte</button>}

          {showInstrument && !newFund && (
            <div className="autocomplete-wrap">
              <label htmlFor="instrument-search">Valeur</label>
              <input
                id="instrument-search"
                required={NEEDS_INSTRUMENT.includes(form.kind)}
                maxLength={80}
                placeholder="Nom ou symbole (ex. SOP.PA)"
                value={query}
                autoComplete="off"
                role="combobox"
                aria-autocomplete="list"
                aria-expanded={options.length > 0}
                aria-controls="instrument-results"
                aria-activedescendant={activeOption >= 0 ? `instrument-option-${activeOption}` : undefined}
                onKeyDown={(event) => {
                  if (event.key === "ArrowDown" && options.length) { event.preventDefault(); setActiveOption((activeOption + 1) % options.length); }
                  if (event.key === "ArrowUp" && options.length) { event.preventDefault(); setActiveOption((activeOption - 1 + options.length) % options.length); }
                  if (event.key === "Enter" && activeOption >= 0 && options[activeOption]) { event.preventDefault(); choose(options[activeOption]); }
                }}
                onChange={(event) => { setChoice(null); setQuery(event.target.value); setActiveOption(-1); }}
              />
              {searchError && <small className="search-hint search-error">{searchError}</small>}
              {options.length > 0 && (
                <ul className="autocomplete-list" id="instrument-results" role="listbox" aria-label="Valeurs correspondantes">
                  {options.map((option, index) => (
                    <li key={option.symbol} role="presentation">
                      <button type="button" id={`instrument-option-${index}`} role="option" aria-selected={activeOption === index}
                        className={activeOption === index ? "active" : ""} onMouseDown={(event) => event.preventDefault()} onClick={() => choose(option)}>
                        <strong>{option.symbol}</strong><span>{option.name}</span>
                        <small>{option.instrumentId === null ? "Euronext Paris" : "Déjà suivie"}</small>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
          {showInstrument && isEmployeeSavings && !newFund && (
            <button type="button" className="text-button" onClick={() => setNewFund({ name: "", symbol: "", tracks: "SOP.PA" })}>Nouveau fonds</button>
          )}
          {newFund && (
            <div className="inline-form">
              <label>Nom du fonds<input required value={newFund.name} onChange={(event) => setNewFund({ ...newFund, name: event.target.value })} /></label>
              <div className="form-row">
                <label>Code du fonds<input required maxLength={32} placeholder="ex. FCPE-SOPRA" value={newFund.symbol} onChange={(event) => setNewFund({ ...newFund, symbol: event.target.value.toUpperCase() })} /></label>
                <label>Action suivie<input required maxLength={32} value={newFund.tracks} onChange={(event) => setNewFund({ ...newFund, tracks: event.target.value.toUpperCase() })} /></label>
              </div>
              <button type="button" className="text-button" onClick={() => setNewFund(null)}>Choisir un fonds existant</button>
            </div>
          )}

          <label>Date<input required type="date" max={today()} value={form.date} onChange={set("date")} /></label>
          {isTrade ? (
            <>
              <div className="form-row">
                <label>Prix unitaire<input required type="number" step="any" min="0.000001" value={form.unitPrice} onChange={set("unitPrice")} /></label>
                <label>Frais<input type="number" step="any" min="0" value={form.fees} onChange={set("fees")} placeholder="0" /></label>
              </div>
              <div className="form-row">
                <label>Quantité<input type="number" step="any" min="0.0000000001" value={form.quantity} onChange={(event) => setForm({ ...form, quantity: event.target.value, amount: "" })} /></label>
                {form.kind === "buy" && <label>Ou montant investi<input type="number" step="any" min="0.01" value={form.amount} onChange={(event) => setForm({ ...form, amount: event.target.value, quantity: "" })} /></label>}
              </div>
            </>
          ) : (
            <label>Montant<input required type="number" step="any" min="0.01" value={form.amount} onChange={set("amount")} /></label>
          )}
          {form.kind === "buy" && isEmployeeSavings && (
            <label>Date de déblocage<input type="date" value={form.unlockDate} onChange={set("unlockDate")} /></label>
          )}
          <label>Note <span className="optional-label">facultatif</span><input maxLength={500} value={form.note} onChange={set("note")} /></label>

          <div className="modal-actions">
            <button type="button" className="button button-quiet" onClick={onClose}>Annuler</button>
            {!editing && <button className="button button-quiet" value="another" disabled={saving}>Enregistrer et ajouter un autre</button>}
            <button className="button button-primary" value="close" disabled={saving || (isTrade && !form.quantity && !form.amount)}>{saving ? "Enregistrement…" : "Enregistrer"}</button>
          </div>
        </form>
      </section>
    </div>
  );
}
