import { useEffect, useState } from "react";
import { errorMessage, failedTaskStatuses, isTaskFinished, request, successfulTaskStatuses, type BackgroundTask } from "../api";

export type TaskOutcome = { kind: "success" | "error"; message: string } | null;

const POLL_MS = 1800;

/**
 * Start a server-side background task and poll it until it finishes.
 * `pollPath` builds the status URL from a task ID.
 */
export function useBackgroundTask(options: {
  startPath: string;
  pollPath: (taskId: string) => string;
  /** A string reports success; return an outcome to report a finished task that did not do its job. */
  describeSuccess: (task: BackgroundTask) => string | NonNullable<TaskOutcome>;
  onFinished?: () => Promise<void> | void;
}) {
  const { startPath, pollPath, describeSuccess, onFinished } = options;
  const [task, setTask] = useState<BackgroundTask | null>(null);
  const [outcome, setOutcome] = useState<TaskOutcome>(null);
  const [startedAt, setStartedAt] = useState<number | null>(null);

  function finish(finished: BackgroundTask) {
    setTask(finished);
    const status = finished.status.toLowerCase();
    if (successfulTaskStatuses.includes(status)) {
      const described = describeSuccess(finished);
      setOutcome(typeof described === "string" ? { kind: "success", message: described } : described);
      void onFinished?.();
    } else if (failedTaskStatuses.includes(status)) {
      setOutcome({ kind: "error", message: finished.error || "L'exécution a échoué. Consultez les journaux du serveur." });
    }
  }

  async function start(body?: unknown) {
    setOutcome(null);
    setTask(null);
    try {
      const started = await request<BackgroundTask>(startPath, { method: "POST", body: JSON.stringify(body ?? {}) });
      if (!started.task_id) throw new Error("Le serveur n'a pas renvoyé d'identifiant de tâche.");
      setStartedAt(Date.now());
      if (isTaskFinished(started)) finish(started);
      else setTask({ ...started, status: started.status?.toLowerCase() || "queued" });
    } catch (failure) {
      setOutcome({ kind: "error", message: errorMessage(failure, "L'exécution n'a pas pu démarrer.") });
    }
  }

  useEffect(() => {
    if (!task?.task_id || isTaskFinished(task)) return;
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      try {
        const latest = { ...(await request<BackgroundTask>(pollPath(task.task_id))), task_id: task.task_id };
        if (cancelled) return;
        if (isTaskFinished(latest)) finish(latest);
        else setTask(latest);
      } catch (failure) {
        if (!cancelled) {
          setTask(null);
          setOutcome({ kind: "error", message: errorMessage(failure, "L'état de l'exécution n'a pas pu être vérifié.") });
        }
      }
    }, POLL_MS);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
    // finish/pollPath are stable for a given page; re-run only when the task changes.
  }, [task]);

  const running = Boolean(task?.task_id) && !isTaskFinished(task);
  return { task, outcome, running, startedAt, start };
}
