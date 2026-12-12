import { ContactManager } from "@/components/contacts/contact-manager";
import type { Contact } from "@/lib/messenger-api";
import type { MessengerConversation } from "@/components/conversations/types";
import { GroupCreator } from "@/components/groups/group-creator";
import type { GroupCreatePayload, GroupResponse } from "@/lib/messenger-api";
import { ComingSoonBadge, FeatureIcon } from "@/components/settings/feature-placeholders";

type ConversationListProps = {
  conversations: MessengerConversation[];
  contacts: Contact[];
  isLoading: boolean;
  error: string | null;
  contactsLoading: boolean;
  contactsError: string | null;
  selectedConversationId: string | null;
  onSelectConversation: (conversation: MessengerConversation) => void;
  onRetry: () => void;
  onAddContact: (username: string) => Promise<void>;
  onRemoveContact: (contactId: number) => Promise<void>;
  onStartConversation: (contact: Contact) => Promise<void>;
  onLogout: () => void;
  onOpenSettings: () => void;
  onOpenStories: () => void;
  onCreateGroup: (payload: GroupCreatePayload) => Promise<GroupResponse>;
  onGroupCreated: (group: GroupResponse) => void;
};

export function ConversationList({
  conversations,
  contacts,
  isLoading,
  error,
  contactsLoading,
  contactsError,
  selectedConversationId,
  onSelectConversation,
  onRetry,
  onAddContact,
  onRemoveContact,
  onStartConversation,
  onLogout,
  onOpenSettings,
  onOpenStories,
  onCreateGroup,
  onGroupCreated,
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
            onClick={onOpenSettings}
            className="rounded-lg px-2 py-1.5 text-xs font-medium text-[#9caab4] outline-none hover:bg-[#202b34] hover:text-white focus-visible:ring-2 focus-visible:ring-[#6b95ed]"
          >
            Settings
          </button>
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
        <button type="button" onClick={onOpenStories} className="flex w-full items-center gap-3 rounded-2xl border border-[#2e3c46] bg-[#18222a] p-3 text-left transition hover:border-[#49617a] hover:bg-[#1d2a34] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#6b95ed]">
          <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-[#243443] text-[#b9d3e9]"><FeatureIcon name="stories" /></span>
          <span className="min-w-0 flex-1"><span className="block text-sm font-semibold text-[#e7edf2]">Stories</span><span className="mt-0.5 block truncate text-[11px] text-[#91a0ab]">Share moments with your contacts</span></span>
          <ComingSoonBadge />
        </button>
      </div>

      <ContactManager
        contacts={contacts}
        isLoading={contactsLoading}
        loadError={contactsError}
        onRetry={onRetry}
        onAddContact={onAddContact}
        onRemoveContact={onRemoveContact}
        onStartConversation={onStartConversation}
      />

      <div className="flex items-center justify-between px-5 pb-2 pt-1">
        <h2 className="text-xs font-semibold uppercase tracking-[0.14em] text-[#8e9da8]">
          Recent
        </h2>
        <div className="flex items-center gap-2">
          <span className="text-xs text-[#70808c]">{conversations.length}</span>
          <GroupCreator contacts={contacts} onCreate={onCreateGroup} onCreated={onGroupCreated} />
        </div>
      </div>

      {isLoading ? (
        <p role="status" className="px-5 py-4 text-sm text-[#9caab4]">
          Loading conversations…
        </p>
      ) : error ? (
        <div className="px-5 py-4">
          <p role="alert" className="text-sm text-[#ff9b9b]">
            {error}
          </p>
          <button
            type="button"
            onClick={onRetry}
            className="mt-2 text-sm text-[#a9c1ff] hover:underline"
          >
            Retry
          </button>
        </div>
      ) : conversations.length === 0 ? (
        <p className="px-5 py-4 text-sm text-[#9caab4]">
          No conversations yet.
        </p>
      ) : (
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
                  className={`flex size-12 shrink-0 items-center justify-center rounded-full bg-cover bg-center text-sm font-semibold text-white ${conversation.avatarColor}`}
                  style={conversation.avatarUrl ? { backgroundImage: `url(${JSON.stringify(conversation.avatarUrl)})` } : undefined}
                >
                  {!conversation.avatarUrl ? conversation.initials : null}
                </div>
                <div className="min-w-0 flex-1 py-1">
                  <div className="flex items-center justify-between gap-3">
                    <h3 className="truncate text-sm font-semibold text-[#e7edf2]">
                      {conversation.name}
                    </h3>
                    {conversation.conversationType === "group" ? <span className="shrink-0 rounded-full border border-[#394a56] px-1.5 py-0.5 text-[8px] font-medium uppercase tracking-wide text-[#8fa4b4]">Group</span> : null}
                    <time
                      dateTime={conversation.dateTime}
                      className="shrink-0 text-[11px] text-[#84939e]"
                    >
                      {conversation.timestamp}
                    </time>
                  </div>
                  <p className="mt-1 truncate text-xs text-[#98a6b0]">
                    {conversation.preview || "No message preview available"}
                  </p>
                </div>
                {conversation.unreadCount > 0 ? (
                  <span aria-label={`${conversation.unreadCount} unread messages`} className="flex min-w-5 shrink-0 items-center justify-center rounded-full bg-[#3a76f0] px-1.5 py-0.5 text-[10px] font-semibold text-white">
                    {conversation.unreadCount > 99 ? "99+" : conversation.unreadCount}
                  </span>
                ) : null}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
