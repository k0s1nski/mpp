import { useEffect, useState, type FormEvent } from "react";
import { errorMessage, request, type Lot, type StockMatch } from "../api";
import { today } from "../format";

export type DialogTarget = { mode: "create"; ticker?: string } | { mode: "edit"; lot: Lot; ticker: string; currency: string };

type PositionForm = {
  ticker: string;
  buying_date: string;
  buying_price_per_share: string;
  exchange: string;
  quantity: string;
  invested_amount: string;
  currency: string;
};

function initialForm(target: DialogTarget): PositionForm {
  if (target.mode === "edit") {
    return {
      ticker: target.ticker,
      buying_date: target.lot.purchase_date,
      buying_price_per_share: String(target.lot.purchase_price),
      exchange: "",
      quantity: String(target.lot.quantity),
      invested_amount: "",
      currency: target.currency,
    };
  }
  return { ticker: target.ticker ?? "", buying_date: today(), buying_price_per_share: "", exchange: "", quantity: "", invested_amount: "", currency: "EUR" };
}

/** `ticker` is the saved holding; `datesChanged` is true when the backend refetches its prices. */
type Props = { target: DialogTarget; onClose: () => void; onSaved: (ticker: string, datesChanged: boolean) => Promise<void> | void };

export default function PositionDialog({ target, onClose, onSaved }: Props) {
  const editing = target.mode === "edit";
  const [form, setForm] = useState<PositionForm>(() => initialForm(target));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [matches, setMatches] = useState<StockMatch[]>([]);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState("");
  const [activeOption, setActiveOption] = useState(-1);
  const [chosenTicker, setChosenTicker] = useState(target.mode === "create" ? target.ticker ?? "" : "");
  // Company name of the picked suggestion; only sent while the ticker is unchanged.
  const [chosenName, setChosenName] = useState("");

  // Escape closes the dialog wherever focus is (e.g. after the submit button was disabled).
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  useEffect(() => {
    const query = form.ticker.trim();
    if (editing || !query || query === chosenTicker) {
      setMatches([]);
      setSearching(false);
      setSearchError("");
      return;
    }
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      setSearching(true);
      setSearchError("");
      try {
        const results = await request<StockMatch[]>(`/api/stocks/search?query=${encodeURIComponent(query)}`);
        if (!cancelled) setMatches(results);
      } catch (failure) {
        if (!cancelled) {
          setMatches([]);
          setSearchError(errorMessage(failure, "Symbol search is unavailable. Enter the ticker manually."));
        }
      } finally {
        if (!cancelled) setSearching(false);
      }
    }, 250);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [form.ticker, editing, chosenTicker]);

  function choose(match: StockMatch) {
    setChosenTicker(match.symbol);
    setChosenName(match.name);
    setForm((current) => ({ ...current, ticker: match.symbol, exchange: match.exchange || current.exchange, currency: match.currency || current.currency }));
    setMatches([]);
    setActiveOption(-1);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setError("");
    const amount = form.quantity ? { quantity: Number(form.quantity) } : { invested_amount: Number(form.invested_amount) };
    try {
      if (target.mode === "edit") {
        await request(`/api/positions/${target.lot.id}`, {
          method: "PATCH",
          body: JSON.stringify({ buying_date: form.buying_date, buying_price_per_share: Number(form.buying_price_per_share), ...amount }),
        });
      } else {
        await request("/api/positions", {
          method: "POST",
          body: JSON.stringify({
            ticker: form.ticker,
            buying_date: form.buying_date,
            buying_price_per_share: Number(form.buying_price_per_share),
            ...(form.exchange ? { exchange: form.exchange } : {}),
            ...(chosenName && form.ticker === chosenTicker ? { company_name: chosenName } : {}),
            ...amount,
            currency: form.currency,
          }),
        });
      }
      const datesChanged = target.mode === "create" || form.buying_date !== target.lot.purchase_date;
      await onSaved(form.ticker.trim().toUpperCase(), datesChanged);
      onClose();
    } catch (failure) {
      setError(errorMessage(failure, "The purchase could not be saved."));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section className="position-modal" role="dialog" aria-modal="true" aria-labelledby="position-form-title">
        <div className="modal-heading">
          <div>
            <p className="eyebrow">{editing ? "Update a purchase" : "New purchase"}</p>
            <h2 id="position-form-title">{editing ? `Edit ${target.ticker} purchase` : "Add a purchase"}</h2>
          </div>
          <button className="icon-button" onClick={onClose} aria-label="Close dialog">×</button>
        </div>
        {error && <div className="alert" role="alert"><span>{error}</span></div>}
        <form onSubmit={(event) => void submit(event)}>
          {!editing && (
            <div className="autocomplete-wrap">
              <label htmlFor="ticker-search">Ticker or company</label>
              <input
                id="ticker-search"
                autoFocus
                required
                maxLength={32}
                placeholder="Search a company or symbol"
                value={form.ticker}
                autoComplete="off"
                role="combobox"
                aria-autocomplete="list"
                aria-expanded={matches.length > 0}
                aria-controls="stock-search-results"
                aria-activedescendant={activeOption >= 0 ? `stock-option-${activeOption}` : undefined}
                onKeyDown={(event) => {
                  if (event.key === "ArrowDown" && matches.length) { event.preventDefault(); setActiveOption((activeOption + 1) % matches.length); }
                  if (event.key === "ArrowUp" && matches.length) { event.preventDefault(); setActiveOption((activeOption - 1 + matches.length) % matches.length); }
                  if (event.key === "Enter" && activeOption >= 0 && matches[activeOption]) { event.preventDefault(); choose(matches[activeOption]); }
                  if (event.key === "Escape" && matches.length) { event.stopPropagation(); setMatches([]); setActiveOption(-1); }
                }}
                onChange={(event) => { setChosenTicker(""); setChosenName(""); setForm({ ...form, ticker: event.target.value.toUpperCase() }); setActiveOption(-1); }}
              />
              {searching && <small className="search-hint" role="status">Searching…</small>}
              {searchError && <small className="search-hint search-error" role="status">{searchError}</small>}
              {!searching && !searchError && form.ticker.trim() && form.ticker !== chosenTicker && matches.length === 0 && <small className="search-hint">No match. You can still enter the symbol manually.</small>}
              {matches.length > 0 && (
                <ul className="autocomplete-list" id="stock-search-results" role="listbox" aria-label="Matching symbols">
                  {matches.map((match, index) => (
                    <li key={`${match.symbol}-${match.exchange}`} role="presentation">
                      <button type="button" id={`stock-option-${index}`} role="option" aria-selected={activeOption === index} className={activeOption === index ? "active" : ""} onMouseDown={(event) => event.preventDefault()} onClick={() => choose(match)}>
                        <strong>{match.symbol}</strong><span>{match.name}</span><small>{[match.exchange, match.region, match.currency].filter(Boolean).join(", ")}</small>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
          {!editing && <label>Exchange <span className="optional-label">optional</span><input maxLength={32} placeholder="e.g. NASDAQ" value={form.exchange} onChange={(event) => setForm({ ...form, exchange: event.target.value.toUpperCase() })} /></label>}
          <div className="form-row">
            <label>Purchase date<input autoFocus={editing} required type="date" value={form.buying_date} onChange={(event) => setForm({ ...form, buying_date: event.target.value })} /></label>
            <label>Price per share<input required type="number" step="any" min="0.000001" value={form.buying_price_per_share} onChange={(event) => setForm({ ...form, buying_price_per_share: event.target.value })} /></label>
          </div>
          <div className="form-row">
            <label>Shares<input type="number" step="any" min="0.0000000001" value={form.quantity} onChange={(event) => setForm({ ...form, quantity: event.target.value, invested_amount: "" })} placeholder="e.g. 2.5" /></label>
            <label>Or amount invested<input type="number" step="any" min="0.01" value={form.invested_amount} onChange={(event) => setForm({ ...form, invested_amount: event.target.value, quantity: "" })} placeholder="e.g. 500" /></label>
          </div>
          {!editing && <label>Purchase currency<input required minLength={3} maxLength={3} value={form.currency} onChange={(event) => setForm({ ...form, currency: event.target.value.toUpperCase() })} /><small>Use the currency of the purchase price. Conversion to EUR is not available yet.</small></label>}
          <div className="modal-actions">
            <button type="button" className="button button-quiet" onClick={onClose}>Cancel</button>
            <button className="button button-primary" disabled={saving || (!form.quantity && !form.invested_amount)}>{saving ? "Saving…" : editing ? "Save changes" : "Add purchase"}</button>
          </div>
        </form>
      </section>
    </div>
  );
}
