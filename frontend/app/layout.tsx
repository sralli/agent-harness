import type { ReactNode } from "react";
import { Inter } from "next/font/google";
import "./globals.css";

export const metadata = { title: "Agent harness" };

const inter = Inter({ subsets: ["latin"], variable: "--font-inter", display: "swap" });

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className={inter.variable}>
      <body className="bg-canvas text-ink antialiased">{children}</body>
    </html>
  );
}
