import type { ReactNode } from "react";
import { ChatShell } from "../../../components/threads/Shell";

export default function ChatLayout({ children }: { children: ReactNode }) {
  return <ChatShell>{children}</ChatShell>;
}
