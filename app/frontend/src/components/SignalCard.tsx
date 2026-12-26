import { frenchDates } from "../format";
import { statusLabels, type SignalItem } from "../api";

const statusClass = { buy_zone: "fresh", sell_zone: "failed", neutral: "" } as const;

export function effectMark(effect: number): { mark: string; label: string; tone: string } {
  if (effect > 0) return { mark: "▲", label: "pousse à acheter", tone: "positive" };
  if (effect < 0) return { mark: "▼", label: "pousse à vendre", tone: "negative" };
  return { mark: "•", label: "information", tone: "" };
}

export function StatusPill({ status }: { status: SignalItem["status"] }) {
  return <span className={`status-pill ${statusClass[status]}`}>{statusLabels[status]}</span>;
}

/** The signal with every reason that made it (spec §5.4: never a signal without its reasons). */
export default function SignalCard({ signal }: { signal: SignalItem | null }) {
  return (
    <section className="panel signal-card" aria-labelledby="signal-title">
      <div className="panel-heading">
        <h2 id="signal-title">Signal</h2>
        {signal && <StatusPill status={signal.status} />}
      </div>
      {!signal ? <p className="muted-line">Pas de signal : cette valeur n'est pas détenue.</p> : (
        <>
          <p className="signal-score">Score {signal.score > 0 ? `+${signal.score}` : signal.score} <small>(achat à partir de +2, vente à partir de −2)</small></p>
          <ul className="reason-list">
            {signal.reasons.map((reason) => {
              const effect = effectMark(reason.effect);
              return (
                <li key={`${reason.rule}-${reason.text}`} className={effect.tone}>
                  <span className="reason-mark" aria-label={effect.label} role="img">{effect.mark}</span>
                  <span>{frenchDates(reason.text)}</span>
                </li>
              );
            })}
          </ul>
        </>
      )}
    </section>
  );
}
