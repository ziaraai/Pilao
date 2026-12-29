"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { api, ApiError, errorMessage } from "@/lib/api";
import {
  answersIn,
  answerTo,
  lastSaid,
  news,
  recall,
  remember,
  today,
  type AssistantAnswer,
  type AssistantCard,
  type AssistantHistory,
  type Doing,
  type Turn,
} from "@/lib/assistant";

const LOST = "La réponse n'est pas arrivée.";
const LATE_TRIES = 6;
const LATE_EVERY = 2500; // ms
const DOING_EVERY = 1000; // ms: « Je cherche sur Internet… » while the answer is made
const FOLLOW_EVERY = 4000; // ms: the end of a work started here (an analysis, an e-mail)

const wait = (ms: number) => new Promise((done) => setTimeout(done, ms));
const read = (id: string) =>
  api<AssistantHistory>(`/assistant/conversations/${id}`);

/** Cut on the way: the server may have done the work all the same. */
const cut = (err: unknown) =>
  err instanceof ApiError &&
  (err.status === 0 || (err.status >= 500 && err.code === "unexpected"));

/** The answer to a question that reached the server, waited for a few seconds. */
async function late(
  id: string,
  known: number,
  question: string,
): Promise<{ turn: Turn; pending: boolean } | null> {
  for (let i = 0; i < LATE_TRIES; i++) {
    if (i) await wait(LATE_EVERY);
    try {
      const { entries, pending } = await read(id);
      const found = answerTo(entries, known, question);
      if (found) return { turn: found, pending };
      const last = lastSaid(entries);
      if (last?.kind !== "user" || last.text !== question) return null; // never got there
    } catch (err) {
      if (!cut(err)) return null;
    }
  }
  return null;
}

/**
 * One conversation with the assistant, kept from a page to the other and through a reload of
 * the tab. A question is never sent twice: before « Réessayer » sends it again, the answer is
 * looked for in the journal (it may hold a draft already made). `onTold`: the end of a work
 * started here came by itself (an analysis, an e-mail that waited for its file).
 */
export function useConversation(user: string, onTold: (turns: Turn[]) => void) {
  const [first] = useState(() => recall(user));
  const id = useRef<string | null>(first.conversation);
  const [open, setOpenState] = useState(first.open);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(first.conversation !== null);
  const [failed, setFailed] = useState<string | null>(null);
  const [waiting, setWaiting] = useState(false); // for the end of something started here
  const [doing, setDoing] = useState<Doing | null>(null); // what the answer waits for
  const latest = useRef({ turns, onTold, busy });
  const day = useRef(today()); // of the last words: a new day begins with « Le point du jour »
  const round = useRef(0); // an answer came: what was read before it is out of date
  useEffect(() => {
    latest.current = { turns, onTold, busy };
  });

  useEffect(() => {
    if (!busy) return;
    let left = false;
    let timer: ReturnType<typeof setTimeout>;
    const look = async () => {
      const talk = id.current; // null: the conversation is being created
      const now =
        talk &&
        (await api<{ doing: Doing | null }>(
          `/assistant/conversations/${talk}/doing`,
        ).catch(() => null));
      if (left) return;
      if (now) setDoing(now.doing);
      timer = setTimeout(() => void look(), DOING_EVERY);
    };
    timer = setTimeout(() => void look(), DOING_EVERY);
    return () => {
      left = true;
      clearTimeout(timer);
      setDoing(null);
    };
  }, [busy]);

  useEffect(() => {
    if (!waiting) return;
    let left = false;
    const look = async () => {
      const [talk, before] = [id.current, round.current];
      const state = talk && (await read(talk).catch(() => null));
      if (left || !state || talk !== id.current || before !== round.current)
        return;
      const told = news(state.entries, latest.current.turns);
      if (told.length) {
        setTurns((shown) => [...shown, ...news(state.entries, shown)]);
        latest.current.onTold(told);
      }
      if (!state.pending) setWaiting(false);
    };
    const timer = setInterval(() => void look(), FOLLOW_EVERY);
    return () => {
      left = true;
      clearInterval(timer);
    };
  }, [waiting]);

  useEffect(() => {
    if (!first.conversation) return;
    let left = false;
    read(first.conversation)
      .then(({ entries, pending }) => {
        if (left) return;
        setTurns(entries);
        setWaiting(pending);
        if (lastSaid(entries)?.kind === "user") setFailed(LOST);
      })
      .catch((err: unknown) => {
        if (left) return;
        // erased after 90 days, or nothing to read right now: a new conversation then
        id.current = null;
        if (!(err instanceof ApiError && err.status === 404))
          setFailed(errorMessage(err));
      })
      .finally(() => {
        if (!left) setLoading(false);
      });
    return () => {
      left = true;
    };
  }, [first]);

  const setOpen = useCallback(
    (next: boolean) => {
      if (next && day.current !== today() && !latest.current.busy) {
        // a tab left open overnight: yesterday's conversation is among the earlier ones
        day.current = today();
        id.current = null;
        setTurns([]);
        setWaiting(false);
        setFailed(null);
      }
      setOpenState(next);
      remember(user, { conversation: id.current, open: next });
    },
    [user],
  );

  async function post(
    text: string,
    page: string,
    spoken: boolean,
    files: AssistantCard[],
    about: string | null,
  ): Promise<AssistantAnswer> {
    for (let renewed = false; ; renewed = true) {
      if (id.current === null) {
        const made = await api<{ id: string }>("/assistant/conversations", {
          json: { channel: spoken ? "voice" : "text" },
        });
        id.current = made.id;
        remember(user, { conversation: made.id, open: true });
      }
      try {
        return await api<AssistantAnswer>("/assistant/messages", {
          json: {
            text,
            conversation_id: id.current,
            page,
            ...(about && { about }),
            ...(files.length > 0 && { files: files.map((f) => f.id) }),
          },
        });
      } catch (err) {
        const gone = err instanceof ApiError && err.status === 404;
        if (!gone || renewed) throw err; // twice: a file joined is gone, not the conversation
        id.current = null; // erased since: the question starts a new one
      }
    }
  }

  /** Ask; gives the answer to act on (its screen to open), or null. */
  async function ask(
    text: string,
    page: string,
    spoken = false,
    files: AssistantCard[] = [], // joined to the question
    about: string | null = null, // the passage it speaks of
  ): Promise<AssistantAnswer | null> {
    const question = text.trim();
    if (!question || busy) return null;
    setTurns((before) => [
      ...before,
      { kind: "user", text: question, cards: files, about },
    ]);
    return run(question, page, answersIn(turns), false, files, about, spoken);
  }

  async function retry(page: string): Promise<AssistantAnswer | null> {
    const last = lastSaid(turns);
    if (busy || last?.kind !== "user") return null;
    return run(
      last.text,
      page,
      answersIn(turns),
      true,
      last.cards,
      last.about ?? null,
    );
  }

  async function run(
    question: string,
    page: string,
    known: number,
    again: boolean,
    files: AssistantCard[],
    about: string | null,
    spoken = false,
  ): Promise<AssistantAnswer | null> {
    day.current = today();
    setBusy(true);
    setFailed(null);
    const arrived = (turn: Turn, pending: boolean) => {
      round.current += 1;
      setTurns((before) => [...before, turn]);
      if (pending) setWaiting(true);
    };
    try {
      if (again && id.current) {
        const { entries, pending } = await read(id.current);
        const found = answerTo(entries, known, question);
        if (found) {
          arrived(found, pending);
          return null;
        }
      }
      const answer = await post(question, page, spoken, files, about);
      const { id: said, text, cards, pending } = answer;
      arrived({ id: said, kind: "assistant", text, cards }, pending);
      return answer;
    } catch (err) {
      const found =
        cut(err) && id.current ? await late(id.current, known, question) : null;
      if (found) arrived(found.turn, found.pending);
      else setFailed(errorMessage(err));
      return null;
    } finally {
      setBusy(false);
    }
  }

  /** Said aloud in the live conversation, which Pilao writes down by itself. */
  function heard(text: string) {
    setFailed(null);
    setTurns((before) => [...before, { kind: "user", text, cards: [] }]);
  }

  /** What Pilao wrote down of it. */
  function written(entries: Turn[], problem: string | null, pending: boolean) {
    round.current += 1;
    const told = news(entries, latest.current.turns);
    setTurns(entries);
    setFailed(problem);
    setWaiting(pending);
    if (told.length) onTold(told);
  }

  /** The conversation this one goes on in. */
  function join(conversation: string) {
    id.current = conversation;
    remember(user, { conversation, open: recall(user).open });
  }

  /** The live conversation is over: a question may have been left without its answer. */
  async function settle() {
    if (!id.current) return;
    try {
      const { entries, pending } = await read(id.current);
      const lost = lastSaid(entries)?.kind === "user";
      written(entries, lost ? LOST : null, pending);
    } catch {
      // what is on the screen stays
    }
  }

  /** An earlier conversation, to read it again or go on with it. */
  async function resume(conversation: string) {
    if (busy) return;
    id.current = conversation;
    round.current += 1;
    setTurns([]);
    setWaiting(false);
    setFailed(null);
    setLoading(true);
    remember(user, { conversation, open: true });
    try {
      const { entries, pending } = await read(conversation);
      if (id.current !== conversation) return;
      setTurns(entries);
      setWaiting(pending);
      if (lastSaid(entries)?.kind === "user") setFailed(LOST);
    } catch (err) {
      if (id.current !== conversation) return;
      restart();
      setFailed(errorMessage(err));
    }
    setLoading(false);
  }

  function restart() {
    id.current = null;
    setTurns([]);
    setWaiting(false);
    setFailed(null);
    remember(user, { conversation: null, open: true });
  }

  /** A draft deleted from the conversation: its card says so. */
  function removed(card: AssistantCard) {
    setTurns((before) =>
      before.map((turn) => ({
        ...turn,
        cards: turn.cards.filter((c) => c.id !== card.id),
      })),
    );
  }

  return {
    open,
    setOpen,
    turns,
    busy,
    doing,
    loading,
    failed,
    ask,
    retry,
    conversation: () => id.current,
    join,
    heard,
    written,
    settle,
    resume,
    restart,
    removed,
  };
}
