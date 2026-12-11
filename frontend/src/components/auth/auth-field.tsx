import type { ReactNode } from "react";

type AuthFieldProps = {
  id: string;
  label: string;
  error?: string;
  optional?: boolean;
  children: ReactNode;
};

export const authInputClassName =
  "h-12 w-full rounded-xl border border-[#34424d] bg-[#1b252d] px-4 text-sm text-[#edf2f5] outline-none placeholder:text-[#758590] focus:border-[#6b95ed] focus:ring-2 focus:ring-[#5688ef]/20";

export function AuthField({
  id,
  label,
  error,
  optional = false,
  children,
}: AuthFieldProps) {
  return (
    <div>
      <div className="mb-2 flex items-center justify-between gap-3">
        <label htmlFor={id} className="text-sm font-medium text-[#dbe2e7]">
          {label}
        </label>
        {optional && <span className="text-xs text-[#8998a3]">Optional</span>}
      </div>
      {children}
      {error && (
        <p id={`${id}-error`} role="alert" className="mt-2 text-xs text-[#ff9b9b]">
          {error}
        </p>
      )}
    </div>
  );
}
