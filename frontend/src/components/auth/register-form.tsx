"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";

import { AuthField, authInputClassName } from "@/components/auth/auth-field";
import { PasswordField } from "@/components/auth/password-field";
import { useAuth } from "@/components/auth/auth-provider";
import { ApiError } from "@/lib/api-client";

type RegisterErrors = {
  username?: string;
  displayName?: string;
  phoneNumber?: string;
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
  const [serverError, setServerError] = useState("");
  const [successMessage, setSuccessMessage] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const { register } = useAuth();

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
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
    setServerError("");
    setSuccessMessage("");
    if (Object.keys(nextErrors).length > 0) return;

    setIsSubmitting(true);
    try {
      await register({
        username: username.trim(),
        display_name: displayName.trim(),
        password,
        ...(phoneNumber.trim() ? { phone_number: phoneNumber.trim() } : {}),
      });
      setSuccessMessage("Account created. You can now sign in.");
    } catch (error) {
      if (error instanceof ApiError) {
        setErrors({
          username: error.fieldErrors.username,
          displayName: error.fieldErrors.display_name,
          phoneNumber: error.fieldErrors.phone_number,
          password: error.fieldErrors.password,
        });
      }
      setServerError(
        error instanceof Error
          ? error.message
          : "Unable to create your account. Please try again.",
      );
    } finally {
      setIsSubmitting(false);
    }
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
            setServerError("");
            setSuccessMessage("");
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
            setServerError("");
            setSuccessMessage("");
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

      <AuthField
        id="register-phone-number"
        label="Phone number"
        optional
        error={errors.phoneNumber}
      >
        <input
          id="register-phone-number"
          name="phoneNumber"
          type="tel"
          value={phoneNumber}
          onChange={(event) => {
            setPhoneNumber(event.target.value);
            setErrors((current) => ({ ...current, phoneNumber: undefined }));
            setServerError("");
            setSuccessMessage("");
          }}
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
          setServerError("");
          setSuccessMessage("");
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
          setServerError("");
          setSuccessMessage("");
        }}
        autoComplete="new-password"
        error={errors.confirmPassword}
      />

      {serverError && (
        <p role="alert" className="text-sm leading-5 text-[#ff9b9b]">
          {serverError}
        </p>
      )}
      {successMessage && (
        <p role="status" className="text-sm leading-5 text-[#9ed8ae]">
          {successMessage}
        </p>
      )}

      <button
        type="submit"
        disabled={isSubmitting}
        aria-busy={isSubmitting}
        className="mt-2 h-12 w-full rounded-xl bg-[#3a76f0] px-4 text-sm font-semibold text-white transition-colors hover:bg-[#4b83f2] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#9dbbff] focus-visible:ring-offset-2 focus-visible:ring-offset-[#151d24] disabled:cursor-wait disabled:opacity-70"
      >
        {isSubmitting ? "Creating account..." : "Create account"}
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
