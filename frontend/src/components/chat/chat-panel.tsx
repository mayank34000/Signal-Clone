import type { MockConversation } from "@/components/conversations/mock-conversations";

type ChatPanelProps = {
  conversation: MockConversation | null;
  onBack: () => void;
};

export function ChatPanel({ conversation, onBack }: ChatPanelProps) {
  if (conversation) {
    return (
      <section className="flex min-h-[320px] min-w-0 flex-1 flex-col bg-[#10171d]">
        <header className="flex h-[76px] shrink-0 items-center gap-3 border-b border-[#26323b] px-4 md:px-6">
          <button
            type="button"
            onClick={onBack}
            aria-label="Back to conversations"
            className="flex size-10 shrink-0 items-center justify-center rounded-full text-[#bdc8d0] outline-none hover:bg-[#202b34] focus-visible:ring-2 focus-visible:ring-[#6b95ed] md:hidden"
          >
            <svg aria-hidden="true" className="size-5" viewBox="0 0 24 24" fill="none">
              <path
                d="m14.5 5-7 7 7 7"
                stroke="currentColor"
                strokeWidth="1.8"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </button>
          <div
            aria-hidden="true"
            className={`flex size-11 shrink-0 items-center justify-center rounded-full text-sm font-semibold text-white ${conversation.avatarColor}`}
          >
            {conversation.initials}
          </div>
          <div className="min-w-0">
            <h1 className="truncate text-sm font-semibold text-[#e7edf2]">
              {conversation.name}
            </h1>
            <p className="text-xs text-[#91a0ab]">Conversation</p>
          </div>
        </header>

        <div className="flex min-h-0 flex-1 items-center justify-center px-6 py-12 text-center">
          <div className="max-w-sm">
            <div
              aria-hidden="true"
              className="mx-auto mb-5 flex size-14 items-center justify-center rounded-full border border-[#34434d] bg-[#18222a] text-[#7f9bb2]"
            >
              <svg className="size-6" viewBox="0 0 24 24" fill="none">
                <path
                  d="M20 11.5a7.5 7.5 0 0 1-7.5 7.5H5l1.8-3.1A7.5 7.5 0 1 1 20 11.5Z"
                  stroke="currentColor"
                  strokeWidth="1.6"
                  strokeLinejoin="round"
                />
              </svg>
            </div>
            <h2 className="text-lg font-semibold tracking-tight text-[#e5ebef]">
              Conversation selected
            </h2>
            <p className="mt-2 text-sm leading-6 text-[#98a6b0]">
              Messaging will be implemented in a later milestone.
            </p>
          </div>
        </div>
      </section>
    );
  }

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
