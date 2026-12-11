import type { MockConversation } from "@/components/conversations/mock-conversations";

type ConversationListProps = {
  conversations: MockConversation[];
  selectedConversationId: string | null;
  onSelectConversation: (conversation: MockConversation) => void;
  onLogout: () => void;
};

export function ConversationList({
  conversations,
  selectedConversationId,
  onSelectConversation,
  onLogout,
}: ConversationListProps) {
  return (
    <section className="flex min-h-0 flex-1 flex-col" aria-labelledby="inbox-title">
      <header className="flex items-center gap-3 px-5 pb-5 pt-6">
        <div
          aria-hidden="true"
          className="flex size-11 shrink-0 items-center justify-center rounded-full bg-[#3a76f0] text-xl font-semibold text-white"
        >
          S
        </div>
        <div className="min-w-0 flex-1">
          <h1 id="inbox-title" className="text-lg font-semibold tracking-tight">
            Signal
          </h1>
          <p className="text-xs text-[#97a6b2]">Private messenger</p>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <span className="rounded-full border border-[#34424c] px-2.5 py-1 text-[10px] font-semibold uppercase tracking-[0.16em] text-[#9aa9b4]">
            Inbox
          </span>
          <button
            type="button"
            onClick={onLogout}
            className="rounded-lg px-2 py-1.5 text-xs font-medium text-[#9caab4] outline-none hover:bg-[#202b34] hover:text-white focus-visible:ring-2 focus-visible:ring-[#6b95ed]"
          >
            Sign out
          </button>
        </div>
      </header>

      <div className="px-4 pb-4">
        <label htmlFor="conversation-search" className="sr-only">
          Search conversations
        </label>
        <div className="relative">
          <svg
            aria-hidden="true"
            className="pointer-events-none absolute left-3 top-1/2 size-[18px] -translate-y-1/2 text-[#91a0ac]"
            viewBox="0 0 24 24"
            fill="none"
          >
            <circle cx="10.8" cy="10.8" r="6.8" stroke="currentColor" strokeWidth="1.7" />
            <path d="m16 16 4.2 4.2" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
          </svg>
          <input
            id="conversation-search"
            type="search"
            placeholder="Search conversations"
            className="h-11 w-full rounded-xl border border-[#2c3943] bg-[#1c262e] pl-10 pr-4 text-sm text-[#e7edf2] outline-none placeholder:text-[#8695a1] focus:border-[#5688ef] focus:ring-2 focus:ring-[#5688ef]/20"
          />
        </div>
      </div>

      <div className="flex items-center justify-between px-5 pb-2 pt-1">
        <h2 className="text-xs font-semibold uppercase tracking-[0.14em] text-[#8e9da8]">
          Recent
        </h2>
        <span className="text-xs text-[#70808c]">{conversations.length}</span>
      </div>

      <ul
        className="min-h-0 flex-1 divide-y divide-[#27333c] overflow-y-auto px-2 pb-4"
        aria-label="Recent conversations"
      >
        {conversations.map((conversation) => (
          <li key={conversation.id}>
            <button
              type="button"
              onClick={() => onSelectConversation(conversation)}
              aria-pressed={selectedConversationId === conversation.id}
              className={`flex w-full items-center gap-3 rounded-xl px-3 py-3 text-left outline-none transition-colors focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#6b95ed] ${
                selectedConversationId === conversation.id
                  ? "bg-[#263543]"
                  : "hover:bg-[#202b34]"
              }`}
            >
              <div
                aria-hidden="true"
                className={`flex size-12 shrink-0 items-center justify-center rounded-full text-sm font-semibold text-white ${conversation.avatarColor}`}
              >
                {conversation.initials}
              </div>
              <div className="min-w-0 flex-1 py-1">
                <div className="flex items-center justify-between gap-3">
                  <h3 className="truncate text-sm font-semibold text-[#e7edf2]">
                    {conversation.name}
                  </h3>
                  <time
                    dateTime={conversation.dateTime}
                    className="shrink-0 text-[11px] text-[#84939e]"
                  >
                    {conversation.timestamp}
                  </time>
                </div>
                <p className="mt-1 truncate text-xs text-[#98a6b0]">
                  {conversation.preview}
                </p>
              </div>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
