"use client";

import { Fragment, useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";

import { CURRENT_USER_ID } from "@/components/chat/mock-messages";
import { MessageBubble } from "@/components/chat/message-bubble";
import { MessageComposer, type EditTarget, type ReplyTarget } from "@/components/chat/message-composer";
import type { MockMessage } from "@/components/chat/types";
import type { MessengerConversation } from "@/components/conversations/types";
import type { ChatConnectionStatus } from "@/hooks/useChatSocket";
import { FeatureIcon, type PlaceholderFeature } from "@/components/settings/feature-placeholders";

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
const NEAR_BOTTOM_THRESHOLD = 100;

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

function conversationAvatarStyle(url?: string | null): React.CSSProperties | undefined {
  return url ? { backgroundImage: `url(${JSON.stringify(url)})` } : undefined;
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
  conversation: MessengerConversation | null;
  messages: MockMessage[];
  isConversationLoading: boolean;
  conversationError: string | null;
  onSendMessage: (content: string, replyToMessageId?: string | null) => void;
  onSaveEdit: (messageId: string, content: string) => Promise<void>;
  onDeleteMessage: (messageId: string) => Promise<void>;
  onBack: () => void;
  currentUserId: string | null;
  connectionStatus: ChatConnectionStatus;
  typing: boolean;
  typingNames: string[];
  onTyping: (active: boolean) => void;
  onReadMessage: (messageId: string) => void;
  onReact: (messageId: string, emoji: string) => Promise<void>;
  onRemoveReaction: (messageId: string) => Promise<void>;
  onOpenGroupDetails: () => void;
  onOpenCall: (feature: Extract<PlaceholderFeature, "voice-call" | "video-call">) => void;
  wallpaper: string | null;
  onWallpaperChange: (wallpaper: string | null) => void;
};

export function ChatPanel({
  conversation,
  messages,
  isConversationLoading,
  conversationError,
  onSendMessage,
  onSaveEdit,
  onDeleteMessage,
  onBack,
  currentUserId,
  connectionStatus,
  typing,
  typingNames,
  onTyping,
  onReadMessage,
  onReact,
  onRemoveReaction,
  onOpenGroupDetails,
  onOpenCall,
  wallpaper,
  onWallpaperChange,
}: ChatPanelProps) {
  const isHydrated = useSyncExternalStore(
    subscribe,
    getClientSnapshot,
    getServerSnapshot,
  );
  const messageListRef = useRef<HTMLOListElement | null>(null);
  const previousConversationIdRef = useRef<string | null>(null);
  const previousMessageCountRef = useRef(0);
  const isNearBottomRef = useRef(true);
  const [replyTarget, setReplyTarget] = useState<ReplyTarget | null>(null);
  const [editTarget, setEditTarget] = useState<EditTarget | null>(null);
  const conversationId = conversation?.id ?? null;
  const conversationMessages = useMemo(
    () => conversationId ? messages.filter((message) => message.conversationId === conversationId) : [],
    [conversationId, messages],
  );
  const conversationMessageCount = conversationMessages.length;

  useEffect(() => {
    const root = messageListRef.current;
    if (!root || !conversationId) return;
    const observer = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        if (entry.isIntersecting && entry.intersectionRatio >= 0.6) {
          const messageId = (entry.target as HTMLElement).dataset.incomingMessageId;
          if (messageId) onReadMessage(messageId);
        }
      }
    }, { root, threshold: [0.6] });
    root.querySelectorAll<HTMLElement>("[data-incoming-message-id]").forEach((node) => observer.observe(node));
    return () => observer.disconnect();
  }, [conversationId, conversationMessages, onReadMessage]);

  useLayoutEffect(() => {
    if (isConversationLoading || conversationError) return;

    if (!conversationId) {
      previousConversationIdRef.current = null;
      previousMessageCountRef.current = 0;
      return;
    }

    const messageList = messageListRef.current;
    if (!messageList) return;

    const isNewConversation =
      previousConversationIdRef.current !== conversationId;
    const hasNewMessages =
      conversationMessageCount > previousMessageCountRef.current;

    previousConversationIdRef.current = conversationId;
    previousMessageCountRef.current = conversationMessageCount;

    if (isNewConversation) {
      isNearBottomRef.current = true;
      messageList.scrollTop = messageList.scrollHeight;
    } else if (hasNewMessages && isNearBottomRef.current) {
      messageList.scrollTop = messageList.scrollHeight;
    }
  }, [
    conversationError,
    conversationId,
    conversationMessageCount,
    isConversationLoading,
  ]);

  function handleMessageListScroll() {
    const messageList = messageListRef.current;
    if (!messageList) return;

    const distanceFromBottom =
      messageList.scrollHeight -
      messageList.scrollTop -
      messageList.clientHeight;
    isNearBottomRef.current = distanceFromBottom <= NEAR_BOTTOM_THRESHOLD;
  }

  if (isConversationLoading || conversationError) {
    return (
      <section className="relative flex min-h-0 min-w-0 flex-1 flex-col items-center justify-center gap-4 bg-[#10171d] px-6 text-center">
        <button
          type="button"
          onClick={onBack}
          aria-label="Back to conversations"
          className="absolute left-3 top-3 flex size-10 items-center justify-center rounded-full text-[#bdc8d0] outline-none hover:bg-[#202b34] focus-visible:ring-2 focus-visible:ring-[#6b95ed] md:hidden"
        >
          <span aria-hidden="true">←</span>
        </button>
        {isConversationLoading ? (
          <p role="status" className="text-sm text-[#9caab4]">
            Loading conversation…
          </p>
        ) : (
          <div>
            <p role="alert" className="text-sm text-[#ff9b9b]">
              {conversationError}
            </p>
            <button
              type="button"
              onClick={onBack}
              className="mt-3 text-sm text-[#a9c1ff] hover:underline"
            >
              Back to conversations
            </button>
          </div>
        )}
      </section>
    );
  }

  if (conversation) {
    const messageGroups = groupMessagesByDate(conversationMessages, isHydrated);
    const isGroupConversation = conversation.conversationType === "group";

    return (
      <section className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden bg-[#10171d]">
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
            className={`flex size-11 shrink-0 items-center justify-center rounded-full bg-cover bg-center text-sm font-semibold text-white ${conversation.avatarColor}`}
            style={conversationAvatarStyle(conversation.avatarUrl)}
          >
            {!conversation.avatarUrl ? conversation.initials : null}
          </div>
          <div className="min-w-0">
            <h1 className="truncate text-sm font-semibold text-[#e7edf2]">
              {conversation.name}
            </h1>
            <p className="truncate text-xs text-[#91a0ab]">
              {typing ? <span aria-live="polite">{typingNames.length > 2 ? `${typingNames.slice(0, 2).join(", ")} and others are typing` : typingNames.length === 2 ? `${typingNames[0]} and ${typingNames[1]} are typing` : `${typingNames[0] ?? conversation.name} is typing`}<span className="animate-pulse">…</span></span> : isGroupConversation
                ? `${conversation.memberCount} members${
                    conversation.memberNames.length > 0 ? ` · ${conversation.memberNames.slice(0, 3).join(", ")}` : ""
                  }`
                : "Direct conversation"} · {connectionStatus[0].toUpperCase() + connectionStatus.slice(1)}
            </p>
          </div>
          <div className="ml-auto flex items-center gap-2">
            <button type="button" title="Voice call" aria-label="Start a voice call" onClick={() => onOpenCall("voice-call")} className="flex size-9 shrink-0 items-center justify-center rounded-lg border border-[#34424c] text-[#c1d2df] transition hover:bg-[#263543] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#6b95ed]"><FeatureIcon name="voice" className="size-[18px]" /></button>
            <button type="button" title="Video call" aria-label="Start a video call" onClick={() => onOpenCall("video-call")} className="flex size-9 shrink-0 items-center justify-center rounded-lg border border-[#34424c] text-[#c1d2df] transition hover:bg-[#263543] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#6b95ed]"><FeatureIcon name="video" className="size-[18px]" /></button>
            <details className="relative">
              <summary className="cursor-pointer list-none rounded-lg border border-[#34424c] px-3 py-2 text-xs text-[#c1d2df] hover:bg-[#263543]">Chat appearance</summary>
              <div className="absolute right-0 top-11 z-20 w-56 rounded-xl border border-[#34424c] bg-[#151d24] p-3 shadow-xl">
                <p className="mb-2 text-xs font-semibold">Chat wallpaper</p>
                <div className="grid grid-cols-4 gap-2">
                  {["#10171d", "#1b2b34", "#25263a", "#35292e", "#edf2f5", "#e4edf4", "#eee8df", "#e9e4f1"].map((color) => (
                    <button key={color} type="button" aria-label={`Set wallpaper ${color}`} aria-pressed={wallpaper === color} onClick={() => onWallpaperChange(color)} className={`size-9 rounded-full border-2 ${wallpaper === color ? "border-[#3a76f0]" : "border-[#34424c]"}`} style={{ backgroundColor: color }} />
                  ))}
                </div>
                <button type="button" onClick={() => onWallpaperChange(null)} className="mt-3 w-full rounded-lg border border-[#34424c] px-3 py-2 text-xs hover:bg-[#202b34]">Use default</button>
                <p className="mt-2 text-[10px] leading-4 text-[#84939e]">Only you see this wallpaper. It is saved in this browser.</p>
              </div>
            </details>
            {isGroupConversation ? <button type="button" onClick={onOpenGroupDetails} className="shrink-0 rounded-lg border border-[#34424c] px-3 py-2 text-xs text-[#c1d2df] hover:bg-[#263543]">Group details</button> : null}
          </div>
        </header>

        <ol
          ref={messageListRef}
          onScroll={handleMessageListScroll}
          aria-label={`${conversation.name} messages`}
          className="flex min-h-0 min-w-0 flex-1 flex-col gap-3 overflow-x-hidden overflow-y-auto px-4 py-5 sm:px-6"
          style={wallpaper ? { backgroundColor: wallpaper } : undefined}
        >
          {messageGroups.map((group) => (
            <Fragment key={group.key}>
              <li className="flex justify-center py-2">
                <span className="rounded-full border border-[#34424c] bg-[#18222a] px-3 py-1 text-[11px] font-medium text-[#9eabb5]">
                  {group.label}
                </span>
              </li>
              {group.messages.map(({ message, timestamp }) => {
                const isSent = message.senderId === currentUserId;
                const senderName = isGroupConversation
                  ? (conversation.memberProfiles.find((member) => member.userId === message.senderId)?.displayName ?? groupSenderNames[message.senderId] ?? "Participant")
                  : undefined;

                return (
                  <MessageBubble
                    key={message.id}
                    message={message}
                    isSent={isSent}
                    isGroup={isGroupConversation}
                    senderName={senderName}
                    timeLabel={
                      timestamp === null
                        ? "Time unavailable"
                        : formatMessageTime(timestamp, isHydrated)
                    }
                    onReact={onReact}
                    onRemoveReaction={onRemoveReaction}
                    onReply={() => {
                      setEditTarget(null);
                      setReplyTarget({
                        message_id: message.id,
                        sender_id: message.senderId,
                        sender_name: isSent ? "You" : senderName ?? conversation.name,
                        content: message.content,
                        deleted: Boolean(message.isDeleted),
                      });
                    }}
                    canEdit={isSent && !message.isDeleted && Boolean(message.content)}
                    onEdit={() => {
                      if (!message.content) return;
                      setReplyTarget(null);
                      setEditTarget({ id: message.id, content: message.content });
                    }}
                    onDelete={() => onDeleteMessage(message.id)}
                  />
                );
              })}
            </Fragment>
          ))}
        </ol>
        <MessageComposer
          key={editTarget?.id ?? "message-composer"}
          conversationName={conversation.name}
          onSendMessage={onSendMessage}
          onTyping={onTyping}
          replyTarget={replyTarget}
          editTarget={editTarget}
          onCancelReply={() => setReplyTarget(null)}
          onCancelEdit={() => setEditTarget(null)}
          onSaveEdit={onSaveEdit}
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
