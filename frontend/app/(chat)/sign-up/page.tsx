"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { signUp } from "../lib/client";
import { API_BASE } from "../lib/browser";

export default function SignUpPage() {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  return (
    <main>
      <h1>Sign up</h1>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          try {
            await signUp(API_BASE, fetch, String(f.get("email")), String(f.get("password")));
            router.push("/sign-in");
          } catch (err) {
            setError(err instanceof Error ? err.message : "Sign-up failed");
          }
        }}
      >
        <label>Email <input name="email" type="email" required /></label>
        <label>Password <input name="password" type="password" minLength={8} required /></label>
        <button type="submit">Create account</button>
        {error && <p role="alert">{error}</p>}
      </form>
      <a href="/sign-in">I already have an account</a>
    </main>
  );
}
