"use client";
import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import { followAfterScroll, showLatestButton } from "./stickToBottom";

/**
 * Keeps a scroll container at its bottom while content grows, until the person scrolls away
 * (wheel, touch or keys); then it shows a "latest" button instead. `deps` change when content does.
 */
export function useStickToBottom(ref: RefObject<HTMLElement | null>, deps: unknown[]): { showLatest: boolean; toLatest: () => void } {
  const following = useRef(true);
  const byPerson = useRef(false);
  const [showLatest, setShowLatest] = useState(false);

  const toLatest = useCallback(() => {
    const el = ref.current;
    if (el === null) return;
    following.current = true;
    el.scrollTo({ top: el.scrollHeight, behavior: window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }, [ref]);

  useEffect(() => {
    const el = ref.current;
    if (el === null) return;
    const mark = () => { byPerson.current = true; };
    const onScroll = () => {
      following.current = followAfterScroll(el, following.current, byPerson.current);
      byPerson.current = false;
      setShowLatest((was) => showLatestButton(el, was));
    };
    el.addEventListener("wheel", mark, { passive: true });
    el.addEventListener("touchmove", mark, { passive: true });
    el.addEventListener("keydown", mark);
    el.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      el.removeEventListener("wheel", mark);
      el.removeEventListener("touchmove", mark);
      el.removeEventListener("keydown", mark);
      el.removeEventListener("scroll", onScroll);
    };
  }, [ref]);

  useEffect(() => {
    const el = ref.current;
    if (el === null) return;
    if (following.current) el.scrollTop = el.scrollHeight;
    else setShowLatest(showLatestButton(el, true));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  return { showLatest, toLatest };
}
