"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { signIn } from "../lib/client";
import { btnPrimary, input } from "../../../components/ui";
import { API_BASE, setToken } from "../lib/browser";

export default function SignInPage() {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  return (
    <main className="mx-auto mt-16 max-w-sm space-y-4 p-4">
      <h1 className="text-xl font-semibold">Sign in</h1>
      <form
        className="space-y-3"
        onSubmit={async (e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          try {
            setToken(await signIn(API_BASE, fetch, String(f.get("email")), String(f.get("password"))));
            router.push("/chat");
          } catch (err) {
            setError(err instanceof Error ? err.message : "Sign-in failed");
          }
        }}
      >
        <label className="block text-sm font-medium text-slate-700">Email <input className={input} name="email" type="email" required /></label>
        <label className="block text-sm font-medium text-slate-700">Password <input className={input} name="password" type="password" required /></label>
        <button type="submit" className={btnPrimary}>Sign in</button>
        {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      </form>
      <a className="text-sm text-slate-600 underline" href="/sign-up">Create an account</a>
    </main>
  );
}
