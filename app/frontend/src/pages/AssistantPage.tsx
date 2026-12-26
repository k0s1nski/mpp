import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import {
  askAssistant, errorMessage, request,
  type AssistantAction, type AssistantConversation, type AssistantConversationDetail, type AssistantDecision,
  type AssistantMessage, type AssistantStatus,
} from "../api";

const SUGGESTIONS = [
  "Quel est mon patrimoine net ?",
  "Combien ai-je dépensé le mois dernier, par catégorie ?",
  "Quelles valeurs sont en zone d'achat ?",
  "Combien de dividendes puis-je attendre sur 12 mois ?",
];

const dateTime = new Intl.DateTimeFormat("fr-FR", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

const STATUS_LABELS: Record<AssistantAction["status"], string> = {
  proposed: "En attente de votre confirmation",
  confirmed: "Confirmée",
  cancelled: "Annulée",
  failed: "Refusée",
  expired: "Expirée : redemandez-la à l'assistant",
};

type Decide = (action: AssistantAction, decision: "confirm" | "cancel") => void;

function ActionCard({ action, onDecide, busy }: { action: AssistantAction; onDecide: Decide; busy: boolean }) {
  return (
    <div className={`assistant-action status-${action.status}`} role="group" aria-label={`Action proposée : ${action.summary}`}>
      <p className="assistant-action-summary">{action.summary}</p>
      <p className="assistant-action-status">{STATUS_LABELS[action.status]}{action.result ? ` · ${action.result}` : ""}</p>
      {action.status === "proposed" && (
        <div className="panel-actions">
          <button type="button" className="button button-quiet button-small" onClick={() => onDecide(action, "cancel")} disabled={busy}>Annuler</button>
          <button type="button" className="button button-primary button-small" onClick={() => onDecide(action, "confirm")} disabled={busy}>Confirmer</button>
        </div>
      )}
    </div>
  );
}

function MessageBubble({ message, onDecide, busy }: { message: AssistantMessage; onDecide: Decide; busy: boolean }) {
  const mine = message.role === "user";
  return (
    <li className={`assistant-message ${mine ? "from-user" : "from-assistant"}${message.outcome && message.outcome !== "ok" ? " degraded" : ""}`}>
      <span className="sr-only">{mine ? "Vous :" : "Assistant :"}</span>
      <p className="assistant-text">{message.content}</p>
      {(message.actions ?? []).map((action) => <ActionCard key={action.id} action={action} onDecide={onDecide} busy={busy} />)}
      {!mine && message.links.length > 0 && (
        <nav className="assistant-links" aria-label="Écrans consultés">
          {message.links.map((link) => <a key={link.href} className="assistant-link" href={link.href}>{link.label}</a>)}
        </nav>
      )}
      {!mine && message.outcome === "ok" && message.tools.length > 0 && (
        <p className="assistant-meta">Texte généré par IA · chiffres issus de vos données</p>
      )}
    </li>
  );
}

export default function AssistantPage() {
  const [status, setStatus] = useState<AssistantStatus | null>(null);
  const [conversations, setConversations] = useState<AssistantConversation[]>([]);
  const [current, setCurrent] = useState<AssistantConversationDetail | null>(null);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [step, setStep] = useState("");
  const [error, setError] = useState("");
  const listEnd = useRef<HTMLLIElement>(null);
  const pendingId = useRef(0);

  const loadConversations = useCallback(async () => {
    setConversations(await request<AssistantConversation[]>("/api/assistant/conversations"));
  }, []);

  useEffect(() => {
    Promise.all([request<AssistantStatus>("/api/assistant/status"), loadConversations()])
      .then(([loaded]) => setStatus(loaded))
      .catch((failure) => setError(errorMessage(failure, "L'assistant n'a pas pu être chargé.")));
  }, [loadConversations]);

  useEffect(() => {
    listEnd.current?.scrollIntoView?.({ block: "end" });
  }, [current?.messages.length, step]);

  async function open(id: number) {
    setError("");
    try {
      setCurrent(await request<AssistantConversationDetail>(`/api/assistant/conversations/${id}`));
    } catch (failure) {
      setError(errorMessage(failure, "La conversation n'a pas pu être ouverte."));
    }
  }

  async function send(text: string) {
    const asked = text.trim();
    if (!asked || busy) return;
    setBusy(true);
    setError("");
    setQuestion("");
    try {
      let conversation = current;
      if (!conversation) {
        const created = await request<AssistantConversation>("/api/assistant/conversations", { method: "POST", body: JSON.stringify({ question: asked }) });
        conversation = { ...created, messages: [] };
      }
      pendingId.current -= 1;
      const pending: AssistantMessage = { id: pendingId.current, role: "user", content: asked, tools: [], links: [], outcome: null, created_at: new Date().toISOString() };
      const conversationId = conversation.id;
      conversation = { ...conversation, messages: [...conversation.messages, pending] };
      setCurrent(conversation);
      setStep("Je réfléchis…");
      await askAssistant(conversationId, asked, (event) => {
        if (event.type === "step") setStep(`${event.writes ? "Je prépare" : "Je consulte"} ${event.label}…`);
        else if (event.type === "answer") setCurrent((shown) => shown && shown.id === conversationId ? { ...shown, messages: [...shown.messages, event.message] } : shown);
        else setError(event.message);
      });
      await loadConversations();
    } catch (failure) {
      setError(errorMessage(failure, "La question n'a pas pu être envoyée."));
      setQuestion(asked);
    } finally {
      setBusy(false);
      setStep("");
    }
  }

  async function decide(action: AssistantAction, decision: "confirm" | "cancel") {
    if (!current || busy) return;
    const conversationId = current.id;
    setBusy(true);
    setError("");
    try {
      const result = await request<AssistantDecision>(`/api/assistant/actions/${action.id}/${decision}`, { method: "POST" });
      setCurrent((shown) => shown && shown.id === conversationId ? {
        ...shown,
        messages: [...shown.messages.map((message) => ({
          ...message, actions: message.actions?.map((item) => item.id === action.id ? result.action : item),
        })), result.message],
      } : shown);
    } catch (failure) {
      setError(errorMessage(failure, "L'action n'a pas pu être traitée."));
      await open(conversationId);
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!current) return;
    setError("");
    try {
      await request(`/api/assistant/conversations/${current.id}`, { method: "DELETE" });
      setCurrent(null);
      await loadConversations();
    } catch (failure) {
      setError(errorMessage(failure, "La conversation n'a pas pu être supprimée."));
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void send(question);
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void send(question);
    }
  }

  const disabled = status !== null && !status.enabled;

  return (
    <>
      <section className="page-heading">
        <div>
          <h1>Assistant</h1>
          <p className="subtitle">Posez vos questions sur vos comptes, placements, dépenses et revenus, en langage courant.</p>
        </div>
        <div className="panel-actions">
          <button type="button" className="button button-quiet" onClick={() => { setCurrent(null); setError(""); }} disabled={busy}>Nouvelle conversation</button>
        </div>
      </section>

      {error && <div className="alert" role="alert"><span>{error}</span><button onClick={() => setError("")} aria-label="Fermer le message">×</button></div>}

      {disabled ? (
        <section className="panel empty-state"><p>L'assistant est désactivé. Un administrateur peut l'activer dans Réglages › Assistant.</p></section>
      ) : (
        <div className="assistant-layout">
          <section className="panel assistant-history" aria-labelledby="assistant-history-title">
            <div className="panel-heading"><h2 id="assistant-history-title">Conversations</h2></div>
            {conversations.length === 0 ? <p className="muted-line">Aucune conversation pour l'instant.</p> : (
              <ul className="assistant-conversations">
                {conversations.map((item) => (
                  <li key={item.id}>
                    <button type="button" className="assistant-conversation" aria-current={current?.id === item.id ? "true" : undefined} onClick={() => void open(item.id)}>
                      <span className="assistant-conversation-title">{item.title}</span>
                      <span className="assistant-conversation-date">{dateTime.format(new Date(item.updated_at))}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
            {status && <p className="panel-note">Conservées {status.retention_days} jours après le dernier message.</p>}
          </section>

          <section className="panel assistant-chat" aria-labelledby="assistant-chat-title">
            <div className="panel-heading">
              <h2 id="assistant-chat-title">{current ? current.title : "Nouvelle question"}</h2>
              {current && <button type="button" className="text-button" onClick={() => void remove()} disabled={busy}>Supprimer</button>}
            </div>
            {!current || current.messages.length === 0 ? (
              <div className="assistant-suggestions">
                <p className="muted-line">Par exemple :</p>
                <ul>
                  {SUGGESTIONS.map((item) => (
                    <li key={item}><button type="button" className="button button-quiet button-small" onClick={() => void send(item)} disabled={busy}>{item}</button></li>
                  ))}
                </ul>
              </div>
            ) : (
              <ol className="assistant-messages" aria-label="Messages" aria-live="polite">
                {current.messages.map((message) => <MessageBubble key={message.id} message={message} onDecide={(action, decision) => void decide(action, decision)} busy={busy} />)}
                {step && <li className="assistant-step" role="status">{step}</li>}
                <li ref={listEnd} aria-hidden="true" className="assistant-end" />
              </ol>
            )}
            <form className="assistant-form" onSubmit={submit}>
              <label htmlFor="assistant-question" className="sr-only">Votre question</label>
              <textarea id="assistant-question" rows={2} maxLength={2000} value={question} placeholder="Votre question…"
                onChange={(event) => setQuestion(event.target.value)} onKeyDown={onKeyDown} disabled={busy} />
              <button type="submit" className="button button-primary" disabled={busy || !question.trim()}>Envoyer</button>
            </form>
            <p className="panel-note">L'assistant ne modifie rien sans votre confirmation sur une carte et ne reçoit jamais les libellés bancaires. Ses réponses sont une aide, pas un conseil en investissement.</p>
          </section>
        </div>
      )}
    </>
  );
}
