"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";

import { AuthField, authInputClassName } from "@/components/auth/auth-field";
import { PasswordField } from "@/components/auth/password-field";

type RegisterErrors = {
  username?: string;
  displayName?: string;
  password?: string;
  confirmPassword?: string;
};

export function RegisterForm() {
  const [username, setUsername] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [phoneNumber, setPhoneNumber] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [errors, setErrors] = useState<RegisterErrors>({});

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const nextErrors: RegisterErrors = {};
    if (!username.trim()) {
      nextErrors.username = "Enter a username.";
    }
    if (!displayName.trim()) {
      nextErrors.displayName = "Enter your display name.";
    }
    if (!password.trim()) {
      nextErrors.password = "Enter a password.";
    }
    if (!confirmPassword) {
      nextErrors.confirmPassword = "Confirm your password.";
    } else if (password !== confirmPassword) {
      nextErrors.confirmPassword = "Passwords do not match.";
    }

    setErrors(nextErrors);
  }

  return (
    <form noValidate onSubmit={handleSubmit} className="space-y-4">
      <AuthField id="register-username" label="Username" error={errors.username}>
        <input
          id="register-username"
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
          aria-describedby={errors.username ? "register-username-error" : undefined}
          className={authInputClassName}
        />
      </AuthField>

      <AuthField
        id="register-display-name"
        label="Display name"
        error={errors.displayName}
      >
        <input
          id="register-display-name"
          name="displayName"
          type="text"
          value={displayName}
          onChange={(event) => {
            setDisplayName(event.target.value);
            setErrors((current) => ({ ...current, displayName: undefined }));
          }}
          autoComplete="name"
          maxLength={100}
          required
          aria-invalid={Boolean(errors.displayName)}
          aria-describedby={
            errors.displayName ? "register-display-name-error" : undefined
          }
          className={authInputClassName}
        />
      </AuthField>

      <AuthField id="register-phone-number" label="Phone number" optional>
        <input
          id="register-phone-number"
          name="phoneNumber"
          type="tel"
          value={phoneNumber}
          onChange={(event) => setPhoneNumber(event.target.value)}
          autoComplete="tel"
          maxLength={20}
          className={authInputClassName}
        />
      </AuthField>

      <PasswordField
        id="register-password"
        label="Password"
        value={password}
        onChange={(value) => {
          setPassword(value);
          setErrors((current) => ({
            ...current,
            password: undefined,
            confirmPassword: confirmPassword
              ? confirmPassword === value
                ? undefined
                : "Passwords do not match."
              : current.confirmPassword,
          }));
        }}
        autoComplete="new-password"
        error={errors.password}
      />

      <PasswordField
        id="register-confirm-password"
        label="Confirm password"
        value={confirmPassword}
        onChange={(value) => {
          setConfirmPassword(value);
          setErrors((current) => ({ ...current, confirmPassword: undefined }));
        }}
        autoComplete="new-password"
        error={errors.confirmPassword}
      />

      <button
        type="submit"
        className="mt-2 h-12 w-full rounded-xl bg-[#3a76f0] px-4 text-sm font-semibold text-white transition-colors hover:bg-[#4b83f2] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#9dbbff] focus-visible:ring-offset-2 focus-visible:ring-offset-[#151d24]"
      >
        Create account
      </button>

      <p className="pt-1 text-center text-sm text-[#9caab4]">
        Already have an account?{" "}
        <Link
          href="/login"
          className="font-semibold text-[#8fb1ff] underline-offset-4 hover:text-white hover:underline focus-visible:rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#6b95ed]"
        >
          Sign in
        </Link>
      </p>
    </form>
  );
}
