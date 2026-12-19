import { useEffect, useRef, useState } from "react";
import { request, type Todo } from "../api";
import { dateTime } from "../format";

const SEVERITY_LABELS = { alert: "Urgent", warn: "Bientôt", info: "À voir" } as const;
const SEVERITY_PILLS = { alert: "failed", warn: "warn", info: "running" } as const;
/** While a background run works (after an import, a new transaction…), check again this often. */
const RUNNING_POLL_MS = 10_000;

/**
 * Home page: what needs the owner now, and how fresh the data is (ADR 0025).
 * When a background run ends, ``onRefreshed`` reloads the figures it changed.
 */
export default function TodoPanel({ version, onRefreshed }: { version: number; onRefreshed: () => unknown }) {
  const [todo, setTodo] = useState<Todo | null>(null);
  const wasRunning = useRef(false);

  useEffect(() => {
    let timer: number | undefined;
    let cancelled = false;
    const load = () => request<Todo>("/api/todo").then((data) => {
      if (cancelled) return;
      setTodo(data);
      if (data.freshness.running) {
        wasRunning.current = true;
        timer = window.setTimeout(load, RUNNING_POLL_MS);
      } else if (wasRunning.current) {
        wasRunning.current = false;
        onRefreshed();
      }
    }).catch(() => { if (!cancelled) setTodo(null); });
    void load();
    return () => { cancelled = true; window.clearTimeout(timer); };
  }, [version, onRefreshed]);

  if (!todo) return null;
  const { freshness, items } = todo;
  return (
    <section className="panel todo-panel" aria-labelledby="todo-title">
      <div className="panel-heading">
        <h2 id="todo-title">À faire</h2>
        <span className="panel-note">
          {freshness.running ? <span className="status-pill running">Mise à jour en cours…</span>
            : freshness.collected_at ? (
              <>Données du {dateTime(freshness.collected_at)}{freshness.stale && <> <span className="status-pill stale">En retard</span></>}</>
            ) : "Première collecte à venir"}
        </span>
      </div>
      {items.length === 0 ? (
        <p className="muted-line">Rien à faire : tout se met à jour tout seul.</p>
      ) : (
        <ul className="todo-list">
          {items.map((item, index) => (
            <li key={`${item.code}-${index}`} className={`todo-item ${item.severity}`}>
              <span className={`status-pill ${SEVERITY_PILLS[item.severity]}`}>{SEVERITY_LABELS[item.severity]}</span>
              <div className="todo-text">
                <strong>{item.title}</strong>
                <small>{item.detail}</small>
              </div>
              <a className="button button-quiet button-small" href={item.href}>{item.action}</a>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
