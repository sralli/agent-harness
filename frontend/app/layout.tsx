import type { ReactNode } from "react";
import "./globals.css";

export const metadata = { title: "Agent harness" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body className="bg-white text-slate-900 antialiased">{children}</body>
    </html>
  );
}
