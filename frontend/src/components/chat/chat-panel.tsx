export function ChatPanel() {
  return (
    <section className="flex min-h-[320px] flex-1 items-center justify-center px-6 py-12 text-center">
      <div className="max-w-sm">
        <div
          aria-hidden="true"
          className="mx-auto mb-6 flex size-16 items-center justify-center rounded-full border border-[#34434d] bg-[#18222a] text-[#7f9bb2]"
        >
          <svg className="size-7" viewBox="0 0 24 24" fill="none">
            <path
              d="M20 11.5a7.5 7.5 0 0 1-7.5 7.5H5l1.8-3.1A7.5 7.5 0 1 1 20 11.5Z"
              stroke="currentColor"
              strokeWidth="1.6"
              strokeLinejoin="round"
            />
            <path
              d="M8.5 11.5h.01m4 0h.01m4 0h.01"
              stroke="currentColor"
              strokeWidth="2.2"
              strokeLinecap="round"
            />
          </svg>
        </div>
        <h2 className="text-xl font-semibold tracking-tight text-[#e5ebef]">
          Select a conversation
        </h2>
        <p className="mt-2 text-sm leading-6 text-[#98a6b0]">
          Choose a conversation from your inbox to see it here.
        </p>
      </div>
    </section>
  );
}
