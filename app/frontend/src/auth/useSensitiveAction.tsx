import { useCallback, useId, useState, type FormEvent, type ReactNode } from "react";

import { ApiError } from "../api";

type Pending = { run: (code: string) => Promise<void>; error: string };

/**
 * Runs an action that the server may refuse with ``totp_required`` (user management,
 * sharing, revoking a device: ADR 0021). On that refusal it asks for a fresh code,
 * then retries once with it in ``X-TOTP-Code``.
 */
export function useSensitiveAction(onError: (message: string) => void): {
  run: (action: (headers: Record<string, string>) => Promise<void>) => Promise<void>;
  prompt: ReactNode;
} {
  const [pending, setPending] = useState<Pending | null>(null);
  const [code, setCode] = useState("");
  const titleId = useId();

  const run = useCallback(async (action: (headers: Record<string, string>) => Promise<void>) => {
    try {
      await action({});
    } catch (failure) {
      if (failure instanceof ApiError && failure.code === "totp_required") {
        setCode("");
        setPending({ run: (value) => action({ "X-TOTP-Code": value }), error: "" });
        return;
      }
      onError(failure instanceof Error ? failure.message : "L'action a échoué.");
    }
  }, [onError]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!pending) return;
    try {
      await pending.run(code.trim());
      setPending(null);
    } catch (failure) {
      const message = failure instanceof ApiError && failure.code === "totp_required" ? "Code incorrect." : (failure as Error).message;
      setPending({ ...pending, error: message });
      setCode("");
    }
  }

  const prompt = pending && (
    <div className="modal-backdrop" role="presentation">
      <section className="position-modal confirm-modal" role="dialog" aria-modal="true" aria-labelledby={titleId}>
        <div className="modal-heading"><h2 id={titleId}>Confirmer avec votre code</h2></div>
        <p className="muted-line">Cette action est sensible : saisissez le code affiché par votre application d'authentification.</p>
        {pending.error && <div className="alert" role="alert"><span>{pending.error}</span></div>}
        <form onSubmit={(event) => void submit(event)}>
          <label>Code à 6 chiffres
            <input autoFocus inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required
              value={code} onChange={(event) => setCode(event.target.value)} />
          </label>
          <div className="modal-actions">
            <button type="button" className="button button-quiet" onClick={() => setPending(null)}>Annuler</button>
            <button className="button button-primary">Confirmer</button>
          </div>
        </form>
      </section>
    </div>
  );
  return { run, prompt };
}
