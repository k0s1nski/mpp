import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { accountKindLabels, errorMessage, request, SECURITIES_ACCOUNT_KINDS, type AccountKind, type BankList } from "../api";
import { parseAmount } from "../format";
import { routeHref } from "../router";
import { connectErrors } from "./bankErrors";

const COUNTRY_NAMES: Record<string, string> = {
  FR: "France", BE: "Belgique", DE: "Allemagne", ES: "Espagne", IE: "Irlande", IT: "Italie", LT: "Lituanie",
  LU: "Luxembourg", NL: "Pays-Bas", PT: "Portugal",
};
const KINDS: AccountKind[] = ["current", "savings", "cto", "pea", "employee_savings"];
const PLANS = [{ value: "pee", label: "PEE" }, { value: "peg", label: "PEG" }, { value: "pereco", label: "PERECO" }];

type Props = {
  /** Error of the bank link, which goes through the page's code prompt. */
  connectError: string;
  onConnect: (bank: { aspsp_name: string; country: string }) => void;
  onCreated: (name: string) => void;
  onClose: () => void;
};

/** Comptes › Ajouter un compte: link a bank, create an account by hand, or import a statement. */
export default function AddAccountDialog({ connectError, onConnect, onCreated, onClose }: Props) {
  const titleId = useId();
  const dialogRef = useRef<HTMLElement>(null);
  const [step, setStep] = useState<"choice" | "bank" | "manual">("choice");

  // Each step starts on its first choice or field.
  useEffect(() => {
    dialogRef.current?.querySelector<HTMLElement>(".choice-list button, form select, form input")?.focus();
  }, [step]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const title = step === "bank" ? "Relier une banque" : step === "manual" ? "Créer un compte à la main" : "Ajouter un compte";
  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section ref={dialogRef} className="position-modal" role="dialog" aria-modal="true" aria-labelledby={titleId}>
        <div className="modal-heading">
          <h2 id={titleId}>{title}</h2>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Fermer">×</button>
        </div>
        {step === "choice" && (
          <div className="choice-list">
            <button type="button" onClick={() => setStep("bank")}>
              <strong>Relier une banque</strong><small>Les soldes et les mouvements se mettent à jour tout seuls.</small>
            </button>
            <button type="button" onClick={() => setStep("manual")}>
              <strong>Créer un compte à la main</strong><small>Livret, compte courant, compte-titres, PEA ou épargne salariale.</small>
            </button>
            <a href={routeHref({ page: "import" })}>
              <strong>Importer un relevé</strong><small>Fichiers Trade Republic et Amundi ; le compte est créé au passage.</small>
            </a>
          </div>
        )}
        {step === "bank" && <BankForm error={connectError} onConnect={onConnect} onBack={() => setStep("choice")} />}
        {step === "manual" && <ManualForm onCreated={onCreated} onBack={() => setStep("choice")} />}
      </section>
    </div>
  );
}

function BankForm({ error, onConnect, onBack }: { error: string; onConnect: Props["onConnect"]; onBack: () => void }) {
  const [country, setCountry] = useState("FR");
  const [banks, setBanks] = useState<BankList | null>(null);
  const [bank, setBank] = useState("");
  const [loadError, setLoadError] = useState("");

  useEffect(() => {
    let cancelled = false;
    setBanks(null);
    setLoadError("");
    request<BankList>(`/api/banking/institutions?country=${country}`)
      .then((data) => {
        if (cancelled) return;
        setBanks(data);
        setBank(data.banks[0]?.name ?? "");
      })
      .catch((failure) => { if (!cancelled) setLoadError(errorMessage(failure, "La liste des banques n'a pas pu être chargée.")); });
    return () => { cancelled = true; };
  }, [country]);

  function submit(event: FormEvent) {
    event.preventDefault();
    onConnect({ aspsp_name: bank, country });
  }

  const shown = error || loadError;
  return (
    <form onSubmit={submit}>
      {shown && <div className="alert" role="alert"><span>{shown}</span></div>}
      <div className="field">
        <label htmlFor="bank-country">Pays de la banque</label>
        <select id="bank-country" value={country} onChange={(event) => { setBank(""); setCountry(event.target.value); }}>
          {(banks?.countries ?? [country]).map((code) => <option key={code} value={code}>{COUNTRY_NAMES[code] ?? code}</option>)}
        </select>
      </div>
      <div className="field">
        <label htmlFor="bank-choice">Banque</label>
        <select id="bank-choice" value={bank} onChange={(event) => setBank(event.target.value)} disabled={!banks || banks.banks.length === 0}>
          {(banks?.banks ?? []).map((item) => <option key={item.name} value={item.name}>{item.name}</option>)}
        </select>
      </div>
      {banks?.source === "known" && (
        <p className="muted-line">{connectErrors[banks.error_code ?? ""] ?? "La liste complète des banques d'Enable Banking n'a pas pu être chargée."} Seules les banques déjà connues sont proposées.</p>
      )}
      <p className="muted-line">L'accord donné à la banque dure 90 jours. Vos identifiants bancaires ne passent jamais par l'application.</p>
      <div className="modal-actions">
        <button type="button" className="button button-quiet" onClick={onBack}>Retour</button>
        <button type="submit" className="button button-primary" disabled={!bank}>Continuer vers la banque</button>
      </div>
    </form>
  );
}

function ManualForm({ onCreated, onBack }: { onCreated: Props["onCreated"]; onBack: () => void }) {
  const [name, setName] = useState("");
  const [kind, setKind] = useState<AccountKind>("savings");
  const [plan, setPlan] = useState("pee");
  const [broker, setBroker] = useState("");
  const [balance, setBalance] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const securities = SECURITIES_ACCOUNT_KINDS.includes(kind);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const amount = securities ? null : parseAmount(balance);
    if (!securities && amount === null) {
      setError("Saisissez le solde actuel, par exemple 1500 ou 1500,50.");
      return;
    }
    setSaving(true);
    setError("");
    try {
      await request("/api/accounts", { method: "POST", body: JSON.stringify({
        name: name.trim(), kind, broker: broker.trim(),
        ...(kind === "employee_savings" ? { plan } : {}), ...(amount === null ? {} : { manual_balance: amount }),
      }) });
      onCreated(name.trim());
    } catch (failure) {
      setError(errorMessage(failure, "Le compte n'a pas pu être créé."));
      setSaving(false);
    }
  }

  return (
    <form onSubmit={(event) => void submit(event)}>
      {error && <div className="alert" role="alert"><span>{error}</span></div>}
      <label>Nom du compte<input required maxLength={80} value={name} onChange={(event) => setName(event.target.value)} /></label>
      <div className="field">
        <label htmlFor="manual-kind">Type de compte</label>
        <select id="manual-kind" value={kind} onChange={(event) => setKind(event.target.value as AccountKind)}>
          {KINDS.map((value) => <option key={value} value={value}>{accountKindLabels[value]}</option>)}
        </select>
      </div>
      {kind === "employee_savings" && (
        <div className="field">
          <label htmlFor="manual-plan">Dispositif</label>
          <select id="manual-plan" value={plan} onChange={(event) => setPlan(event.target.value)}>
            {PLANS.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
          </select>
        </div>
      )}
      <label>Établissement<input required maxLength={80} value={broker} onChange={(event) => setBroker(event.target.value)} /></label>
      {securities
        ? <p className="muted-line">La valeur se calculera à partir des opérations que vous saisirez ou importerez.</p>
        : <label>Solde actuel (€)<input required inputMode="decimal" value={balance} onChange={(event) => setBalance(event.target.value)} /></label>}
      <div className="modal-actions">
        <button type="button" className="button button-quiet" onClick={onBack}>Retour</button>
        <button type="submit" className="button button-primary" disabled={saving || !name.trim() || !broker.trim()}>{saving ? "Création…" : "Créer le compte"}</button>
      </div>
    </form>
  );
}
