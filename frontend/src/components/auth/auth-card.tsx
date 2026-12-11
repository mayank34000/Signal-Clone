import type { ReactNode } from "react";

type AuthCardProps = {
  title: string;
  description: string;
  children: ReactNode;
};

export function AuthCard({ title, description, children }: AuthCardProps) {
  return (
    <main className="flex min-h-dvh items-center justify-center px-4 py-10 text-[#e7edf2] sm:px-6">
      <section
        aria-labelledby="auth-title"
        className="w-full max-w-[440px] rounded-[28px] border border-[#2a3741] bg-[#151d24] p-6 shadow-[0_24px_80px_rgba(0,0,0,0.28)] sm:p-9"
      >
        <header className="mb-8">
          <div className="mb-8 flex items-center gap-3">
            <div
              aria-hidden="true"
              className="flex size-11 items-center justify-center rounded-full bg-[#3a76f0] text-xl font-semibold text-white"
            >
              S
            </div>
            <div>
              <p className="text-base font-semibold tracking-tight text-[#f0f4f7]">
                Signal
              </p>
              <p className="text-[10px] font-semibold uppercase tracking-[0.18em] text-[#91a0ab]">
                Private messenger
              </p>
            </div>
          </div>
          <h1 id="auth-title" className="text-2xl font-semibold tracking-tight">
            {title}
          </h1>
          <p className="mt-2 text-sm leading-6 text-[#9caab4]">{description}</p>
        </header>
        {children}
      </section>
    </main>
  );
}
