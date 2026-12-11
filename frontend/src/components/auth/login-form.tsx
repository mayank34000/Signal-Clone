"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";

import { AuthField, authInputClassName } from "@/components/auth/auth-field";
import { PasswordField } from "@/components/auth/password-field";

type LoginErrors = {
  username?: string;
  password?: string;
};

export function LoginForm() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [errors, setErrors] = useState<LoginErrors>({});

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const nextErrors: LoginErrors = {};
    if (!username.trim()) {
      nextErrors.username = "Enter your username.";
    }
    if (!password.trim()) {
      nextErrors.password = "Enter your password.";
    }

    setErrors(nextErrors);
  }

  return (
    <form noValidate onSubmit={handleSubmit} className="space-y-5">
      <AuthField id="login-username" label="Username" error={errors.username}>
        <input
          id="login-username"
          name="username"
          type="text"
          value={username}
          onChange={(event) => {
            setUsername(event.target.value);
            setErrors((current) => ({ ...current, username: undefined }));
          }}
          autoComplete="username"
          maxLength={50}
          required
          aria-invalid={Boolean(errors.username)}
          aria-describedby={errors.username ? "login-username-error" : undefined}
          className={authInputClassName}
        />
      </AuthField>

      <PasswordField
        id="login-password"
        label="Password"
        value={password}
        onChange={(value) => {
          setPassword(value);
          setErrors((current) => ({ ...current, password: undefined }));
        }}
        autoComplete="current-password"
        error={errors.password}
      />

      <button
        type="submit"
        className="mt-2 h-12 w-full rounded-xl bg-[#3a76f0] px-4 text-sm font-semibold text-white transition-colors hover:bg-[#4b83f2] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#9dbbff] focus-visible:ring-offset-2 focus-visible:ring-offset-[#151d24]"
      >
        Sign in
      </button>

      <p className="pt-1 text-center text-sm text-[#9caab4]">
        New to Signal?{" "}
        <Link
          href="/register"
          className="font-semibold text-[#8fb1ff] underline-offset-4 hover:text-white hover:underline focus-visible:rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#6b95ed]"
        >
          Create an account
        </Link>
      </p>
    </form>
  );
}
