import { useEffect, useRef, useState } from "react";
import type {
  ChatRequest,
  ChatResponse,
  ReferenceCandidate,
} from "../../api/contracts";
import { gateway, GatewayError } from "../../api/gateway";

type Turn = { request: ChatRequest; message: string };
export type ChatTurn = Turn &
  (
    | { status: "pending" | "cancelled" }
    | { status: "error"; error: GatewayError }
    | { status: "done"; response: ChatResponse }
  );

export function useMovieChat() {
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [useQwenReranking, setUseQwenReranking] = useState(false);
  const active = useRef<AbortController | null>(null);
  const session = turns
    .filter((turn) => turn.status === "done")
    .at(-1)?.response;
  const last = turns.at(-1);
  const pending = last?.status === "pending";
  const awaitingRetry =
    last?.status === "cancelled" ||
    (last?.status === "error" &&
      [0, 409, 500, 504].includes(last.error.status));
  const expired =
    last?.status === "error" && [404, 410].includes(last.error.status);

  useEffect(
    () => () => {
      active.current?.abort();
      active.current = null;
    },
    [],
  );

  function update(turn: ChatTurn, replace: boolean) {
    setTurns((current) =>
      replace ? [...current.slice(0, -1), turn] : [...current, turn],
    );
  }

  async function run(turn: Turn, replace = false) {
    if (active.current) return;
    const controller = new AbortController();
    active.current = controller;
    update({ ...turn, status: "pending" }, replace);
    try {
      const response = await gateway.chat(turn.request, controller.signal);
      if (active.current === controller)
        update({ ...turn, status: "done", response }, true);
    } catch (error) {
      if (active.current === controller)
        update(
          {
            ...turn,
            status: "error",
            error:
              error instanceof GatewayError
                ? error
                : new GatewayError("We couldn’t reach the movie chat."),
          },
          true,
        );
    } finally {
      if (active.current === controller) active.current = null;
    }
  }

  function send(message: string) {
    if (awaitingRetry || expired) return;
    void run({
      request: {
        turn_id: crypto.randomUUID(),
        session_id: session?.session_id,
        action: "refine",
        message,
        use_qwen_reranking: useQwenReranking,
      },
      message,
    });
  }

  function more() {
    if (!session || awaitingRetry || expired) return;
    void run({
      request: {
        turn_id: crypto.randomUUID(),
        session_id: session.session_id,
        action: "next_batch",
        use_qwen_reranking: useQwenReranking,
      },
      message: "Show different movies",
    });
  }

  function retry() {
    if (last?.status === "error" || last?.status === "cancelled") {
      void run({ request: last.request, message: last.message }, true);
    }
  }

  function clarify(candidate: ReferenceCandidate) {
    if (
      last?.status !== "error" ||
      last.request.action !== "refine" ||
      candidate.year === null
    )
      return;
    const clarification = `\nThe reference movie is ${candidate.title} (${candidate.year}).`;
    const remaining = 1000 - Array.from(clarification).length;
    const message = `${Array.from(last.message).slice(0, remaining).join("")}${clarification}`;
    void run(
      {
        request: { ...last.request, turn_id: crypto.randomUUID(), message },
        message,
      },
      true,
    );
  }

  function cancel() {
    if (!last || last.status !== "pending") return;
    active.current?.abort();
    active.current = null;
    update({ ...last, status: "cancelled" }, true);
  }

  function reset() {
    active.current?.abort();
    active.current = null;
    setTurns([]);
    setUseQwenReranking(false);
  }

  return {
    turns,
    session,
    pending,
    awaitingRetry,
    expired,
    useQwenReranking,
    setUseQwenReranking,
    send,
    more,
    retry,
    clarify,
    cancel,
    reset,
  };
}
