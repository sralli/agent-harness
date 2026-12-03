"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { signIn } from "../lib/client";
import { API_BASE, setToken } from "../lib/browser";

export default function SignInPage() {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  return (
    <main>
      <h1>Sign in</h1>
      <form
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
        <label>Email <input name="email" type="email" required /></label>
        <label>Password <input name="password" type="password" required /></label>
        <button type="submit">Sign in</button>
        {error && <p role="alert">{error}</p>}
      </form>
      <a href="/sign-up">Create an account</a>
    </main>
  );
}
