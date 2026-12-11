"use client";

import { useState } from "react";

import { AuthField, authInputClassName } from "@/components/auth/auth-field";

type PasswordFieldProps = {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  autoComplete: "current-password" | "new-password";
  error?: string;
  required?: boolean;
};

export function PasswordField({
  id,
  label,
  value,
  onChange,
  autoComplete,
  error,
  required = true,
}: PasswordFieldProps) {
  const [isVisible, setIsVisible] = useState(false);

  return (
    <AuthField id={id} label={label} error={error}>
      <div className="relative">
        <input
          id={id}
          name={id}
          type={isVisible ? "text" : "password"}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          autoComplete={autoComplete}
          maxLength={128}
          required={required}
          aria-invalid={Boolean(error)}
          aria-describedby={error ? `${id}-error` : undefined}
          className={`${authInputClassName} pr-20`}
        />
        <button
          type="button"
          onClick={() => setIsVisible((visible) => !visible)}
          aria-label={`${isVisible ? "Hide" : "Show"} ${label.toLowerCase()}`}
          aria-pressed={isVisible}
          className="absolute inset-y-0 right-2 my-auto h-9 rounded-lg px-2 text-xs font-semibold text-[#a9b7c1] outline-none hover:bg-[#28343d] hover:text-white focus-visible:ring-2 focus-visible:ring-[#6b95ed]"
        >
          {isVisible ? "Hide" : "Show"}
        </button>
      </div>
    </AuthField>
  );
}
