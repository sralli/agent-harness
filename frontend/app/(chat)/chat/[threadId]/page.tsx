"use client";
import { useParams } from "next/navigation";
import { ChatView } from "../ChatView";

export default function ThreadPage() {
  const { threadId } = useParams<{ threadId: string }>();
  return <ChatView key={threadId} threadId={decodeURIComponent(threadId)} />;
}
