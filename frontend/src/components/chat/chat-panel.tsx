"use client";

import { Fragment, useSyncExternalStore } from "react";

import { CURRENT_USER_ID } from "@/components/chat/mock-messages";
import { MessageBubble } from "@/components/chat/message-bubble";
import { MessageComposer } from "@/components/chat/message-composer";
import type { MockMessage } from "@/components/chat/types";
import type { MockConversation } from "@/components/conversations/mock-conversations";

const groupSenderNames: Record<string, string> = {
  [CURRENT_USER_ID]: "You",
  mum: "Mum",
  dad: "Dad",
  alex: "Alex",
  jordan: "Jordan",
};

const subscribe = () => () => {};
const getClientSnapshot = () => true;
const getServerSnapshot = () => false;

type SortedMessage = {
  message: MockMessage;
  timestamp: number | null;
  originalIndex: number;
};

type MessageGroup = {
  key: string;
  label: string;
  messages: SortedMessage[];
};

function getUtcDateKey(date: Date) {
  return date.toISOString().slice(0, 10);
}

function getLocalDateKey(date: Date) {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");

  return `${year}-${month}-${day}`;
}

function formatDateLabel(date: Date, isHydrated: boolean) {
  return new Intl.DateTimeFormat("en-US", {
    month: "long",
    day: "numeric",
    year: "numeric",
    ...(isHydrated ? {} : { timeZone: "UTC" }),
  }).format(date);
}

function formatMessageTime(timestamp: number, isHydrated: boolean) {
  return new Intl.DateTimeFormat("en-US", {
    hour: "numeric",
    minute: "2-digit",
    ...(isHydrated ? {} : { timeZone: "UTC" }),
  }).format(new Date(timestamp));
}

function groupMessagesByDate(messages: MockMessage[], isHydrated: boolean) {
  const sortedMessages: SortedMessage[] = messages
    .map((message, originalIndex) => {
      const parsedTimestamp = Date.parse(message.createdAt);

      return {
        message,
        timestamp: Number.isFinite(parsedTimestamp) ? parsedTimestamp : null,
        originalIndex,
      };
    })
    .sort((a, b) => {
      if (a.timestamp === null && b.timestamp === null) {
        return a.originalIndex - b.originalIndex;
      }
      if (a.timestamp === null) return 1;
      if (b.timestamp === null) return -1;

      return a.timestamp - b.timestamp || a.originalIndex - b.originalIndex;
    });

  const today = isHydrated ? new Date() : null;
  const todayKey = today ? getLocalDateKey(today) : null;
  const yesterday = today ? new Date(today) : null;
  yesterday?.setDate(yesterday.getDate() - 1);
  const yesterdayKey = yesterday ? getLocalDateKey(yesterday) : null;
  const groups: MessageGroup[] = [];

  for (const sortedMessage of sortedMessages) {
    const date =
      sortedMessage.timestamp === null
        ? null
        : new Date(sortedMessage.timestamp);
    const dateKey = date
      ? isHydrated
        ? getLocalDateKey(date)
        : getUtcDateKey(date)
      : "invalid-date";
    const currentGroup = groups[groups.length - 1];

    if (!currentGroup || currentGroup.key !== dateKey) {
      let label = "Date unavailable";

      if (date) {
        if (isHydrated && dateKey === todayKey) {
          label = "Today";
        } else if (isHydrated && dateKey === yesterdayKey) {
          label = "Yesterday";
        } else {
          label = formatDateLabel(date, isHydrated);
        }
      }

      groups.push({ key: dateKey, label, messages: [sortedMessage] });
    } else {
      currentGroup.messages.push(sortedMessage);
    }
  }

  return groups;
}

type ChatPanelProps = {
  conversation: MockConversation | null;
  messages: MockMessage[];
  onSendMessage: (content: string) => void;
  onBack: () => void;
};

export function ChatPanel({
  conversation,
  messages,
  onSendMessage,
  onBack,
}: ChatPanelProps) {
  const isHydrated = useSyncExternalStore(
    subscribe,
    getClientSnapshot,
    getServerSnapshot,
  );

  if (conversation) {
    const conversationMessages = messages.filter(
      (message) => message.conversationId === conversation.id,
    );
    const messageGroups = groupMessagesByDate(conversationMessages, isHydrated);
    const isGroupConversation =
      conversation.id === "family-chat" || conversation.id === "weekend-plans";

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

        <ol
          aria-label={`${conversation.name} messages`}
          className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto px-4 py-5 sm:px-6"
        >
          {messageGroups.map((group) => (
            <Fragment key={group.key}>
              <li className="flex justify-center py-2">
                <span className="rounded-full border border-[#34424c] bg-[#18222a] px-3 py-1 text-[11px] font-medium text-[#9eabb5]">
                  {group.label}
                </span>
              </li>
              {group.messages.map(({ message, timestamp }) => {
                const isSent = message.senderId === CURRENT_USER_ID;
                const senderName = isGroupConversation
                  ? (groupSenderNames[message.senderId] ?? "Participant")
                  : undefined;

                return (
                  <MessageBubble
                    key={message.id}
                    message={message}
                    isSent={isSent}
                    senderName={senderName}
                    timeLabel={
                      timestamp === null
                        ? "Time unavailable"
                        : formatMessageTime(timestamp, isHydrated)
                    }
                  />
                );
              })}
            </Fragment>
          ))}
        </ol>
        <MessageComposer
          conversationName={conversation.name}
          onSendMessage={onSendMessage}
        />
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
