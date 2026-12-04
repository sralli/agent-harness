"use client";
import { useEffect, useRef } from "react";
import { useRouter } from "next/navigation";
import { threadPath } from "../../../components/threads/model";
import { useShell } from "../../../components/threads/Shell";

/** /chat is a new chat: the newest empty one, or a fresh one, then the address names it. */
export default function NewChatPage() {
  const router = useRouter();
  const { newChat } = useShell();
  const started = useRef(false);
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    newChat().then((id) => router.replace(threadPath(id)), () => { started.current = false; });
  }, [newChat, router]);
  return <p role="status" className="p-6 text-sm text-ink-3">Opening a new chat</p>;
}
