"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { useAuth } from "@/components/auth/auth-provider";
import { ChatPanel } from "@/components/chat/chat-panel";
import type { MockMessage } from "@/components/chat/types";
import { ConversationList } from "@/components/conversations/conversation-list";
import type { MessengerConversation } from "@/components/conversations/types";
import {
  acknowledgeDelivered,
  acknowledgeRead,
  addContact as addContactRequest,
  createDirectConversation,
  getContacts,
  getConversation,
  getConversationMembers,
  getConversations,
  getConversationMessages,
  getUnreadCounts,
  sendConversationMessage,
  sendTypingActivity,
  removeContact as removeContactRequest,
  type Contact,
  type Conversation,
  type ConversationMember,
  type RealtimeEvent,
} from "@/lib/messenger-api";
import type { MessageResponse } from "@/lib/messenger-api";
import { getAccessTokenSnapshot } from "@/lib/api-client";
import { useChatSocket } from "@/hooks/useChatSocket";

const avatarColors = [
  "bg-[#536b83]",
  "bg-[#7d6652]",
  "bg-[#576f63]",
  "bg-[#685e83]",
  "bg-[#78627a]",
];

function getConversationName(conversation: Conversation) {
  if (conversation.conversation_type === "group") {
    return conversation.group_name?.trim() || "Unnamed group";
  }

  return (
    conversation.other_participant?.display_name ||
    conversation.other_participant?.username ||
    "Direct conversation"
  );
}

function getInitials(name: string) {
  const words = name.trim().split(/\s+/).filter(Boolean);
  if (words.length === 0) return "?";
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
  return `${words[0][0]}${words[1][0]}`.toUpperCase();
}

function formatActivityTimestamp(value: string) {
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return "";

  const now = new Date();
  const sameLocalDay = (left: Date, right: Date) =>
    left.getFullYear() === right.getFullYear() &&
    left.getMonth() === right.getMonth() &&
    left.getDate() === right.getDate();

  if (sameLocalDay(date, now)) {
    return new Intl.DateTimeFormat(undefined, {
      hour: "numeric",
      minute: "2-digit",
    }).format(date);
  }

  const yesterday = new Date(now);
  yesterday.setDate(yesterday.getDate() - 1);
  if (sameLocalDay(date, yesterday)) return "Yesterday";

  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
  }).format(date);
}

function toMessengerConversation(
  conversation: Conversation,
  preview = "",
  members: ConversationMember[] = [],
): MessengerConversation {
  const name = getConversationName(conversation);

  return {
    id: String(conversation.id),
    backendId: conversation.id,
    conversationType: conversation.conversation_type,
    name,
    initials: getInitials(name),
    avatarColor: avatarColors[conversation.id % avatarColors.length],
    preview,
    timestamp: formatActivityTimestamp(conversation.updated_at),
    dateTime: conversation.updated_at,
    memberCount: conversation.member_count,
    memberNames: members.map((member) => member.display_name),
    unreadCount: 0,
  };
}

function sortConversations(conversations: MessengerConversation[]) {
  return [...conversations].sort(
    (left, right) => Date.parse(right.dateTime) - Date.parse(left.dateTime),
  );
}

function getErrorMessage(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback;
}

function readCurrentUserId(): string | null {
  const token = getAccessTokenSnapshot();
  if (!token) return null;
  try {
    const part = token.split(".")[1];
    if (!part) return null;
    const payload = JSON.parse(atob(part.replace(/-/g, "+").replace(/_/g, "/"))) as { sub?: unknown };
    return typeof payload.sub === "string" ? payload.sub : null;
  } catch {
    return null;
  }
}

function toChatMessage(message: MessageResponse): MockMessage {
  return {
    id: message.id,
    conversationId: message.conversation_id,
    senderId: message.sender_id,
    content: message.content,
    createdAt: message.created_at,
    clientMessageId: message.client_message_id ?? undefined,
    deliveryState: message.receipt_status ?? undefined,
  };
}

export function AppShell() {
  const { logout } = useAuth();
  const [contacts, setContacts] = useState<Contact[]>([]);
  const [contactsLoading, setContactsLoading] = useState(true);
  const [contactsError, setContactsError] = useState<string | null>(null);
  const [conversations, setConversations] = useState<MessengerConversation[]>([]);
  const [conversationsLoading, setConversationsLoading] = useState(true);
  const [conversationsError, setConversationsError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [messages, setMessages] = useState<MockMessage[]>([]);
  const [typingUserId, setTypingUserId] = useState<string | null>(null);
  const typingTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const readAckRef = useRef(new Set<string>());
  const [selectedConversationId, setSelectedConversationId] = useState<
    string | null
  >(null);
  const [mobileView, setMobileView] = useState<"conversations" | "chat">(
    "conversations",
  );
  const [selectedConversationLoading, setSelectedConversationLoading] =
    useState(false);
  const [selectedConversationError, setSelectedConversationError] = useState<
    string | null
  >(null);
  const detailRequestRef = useRef<AbortController | null>(null);
  const selectedConversation =
    conversations.find(({ id }) => id === selectedConversationId) ?? null;
  const selectedConversationBackendId = selectedConversation?.backendId ?? null;
  const currentUserId = readCurrentUserId();

  const applyServerMessage = useCallback((message: MessageResponse) => {
    const incoming = toChatMessage(message);
    setMessages((current) => {
      const existing = current.findIndex(
        (item) => item.id === incoming.id ||
          (incoming.clientMessageId && item.clientMessageId === incoming.clientMessageId),
      );
      if (existing < 0) return [...current, incoming];
      return current.map((item, index) => index === existing ? incoming : item);
    });
  }, []);

  const refreshUnreadCounts = useCallback(() => {
    getUnreadCounts().then(({ conversations: counts }) => {
      const countById = new Map(counts.map((item) => [item.conversation_id, item.unread_count]));
      setConversations((current) => current.map((conversation) => ({
        ...conversation,
        unreadCount: countById.get(String(conversation.backendId)) ?? 0,
      })));
    }).catch(() => undefined);
  }, []);

  const handleRealtimeEvent = useCallback((event: RealtimeEvent | { type: "message"; data: MessageResponse }) => {
    if (event.type === "message:new" || event.type === "message") {
      const message = event.data as unknown as MessageResponse;
      if (message.sender_id !== currentUserId) {
        acknowledgeDelivered(Number(message.conversation_id), message.id).catch(() => undefined);
      }
    } else if (event.type === "message:delivered") {
      const data = event.data as { message_id?: string; status?: string };
      if (data.message_id) setMessages((current) => current.map((message) => message.id === data.message_id
        ? { ...message, deliveryState: data.status === "read" ? "read" : "delivered" }
        : message));
    } else if (event.type === "message:read") {
      const data = event.data as { message_ids?: string[] };
      const ids = new Set(data.message_ids ?? []);
      setMessages((current) => current.map((message) => ids.has(message.id) ? { ...message, deliveryState: "read" } : message));
    } else if (event.type === "typing:start" || event.type === "typing:stop") {
      const data = event.data as { user_id?: string };
      if (data.user_id && data.user_id !== currentUserId) {
        if (typingTimerRef.current) clearTimeout(typingTimerRef.current);
        setTypingUserId(event.type === "typing:start" ? data.user_id : null);
        if (event.type === "typing:start") typingTimerRef.current = setTimeout(() => setTypingUserId(null), 2500);
      }
    }
    if (event.type === "message:new" || event.type === "message" || event.type === "conversation:unread_updated" || event.type === "message:read") refreshUnreadCounts();
  }, [currentUserId, refreshUnreadCounts]);

  const syncSelectedConversation = useCallback(() => {
    if (!selectedConversation) return;
    getConversationMessages(selectedConversation.backendId)
      .then(({ messages: history }) => history.forEach(applyServerMessage))
      .catch(() => undefined);
  }, [applyServerMessage, selectedConversation]);

  const handleRealtimeReconnect = useCallback(() => {
    syncSelectedConversation();
    refreshUnreadCounts();
  }, [refreshUnreadCounts, syncSelectedConversation]);

  const { status: connectionStatus } = useChatSocket(
    selectedConversationBackendId,
    conversations.map((conversation) => conversation.backendId),
    applyServerMessage,
    handleRealtimeEvent,
    handleRealtimeReconnect,
  );

  useEffect(() => { refreshUnreadCounts(); }, [refreshUnreadCounts, reloadKey]);
  useEffect(() => {
    if (process.env.NEXT_PUBLIC_REALTIME_PROVIDER === "ably") return;
    const interval = setInterval(() => {
      if (document.visibilityState === "visible") refreshUnreadCounts();
    }, 5000);
    return () => clearInterval(interval);
  }, [refreshUnreadCounts]);
  useEffect(() => () => { if (typingTimerRef.current) clearTimeout(typingTimerRef.current); }, []);

  useEffect(() => {
    const controller = new AbortController();

    getContacts(controller.signal)
      .then((items) => {
        if (!controller.signal.aborted) {
          setContacts(items);
          setContactsError(null);
        }
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setContactsError(getErrorMessage(error, "Unable to load contacts."));
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setContactsLoading(false);
      });

    getConversations(controller.signal)
      .then((items) => {
        if (!controller.signal.aborted) {
          setConversations(
            sortConversations(items.map((item) => toMessengerConversation(item))),
          );
          setConversationsError(null);
          refreshUnreadCounts();
        }
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setConversationsError(
            getErrorMessage(error, "Unable to load conversations."),
          );
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setConversationsLoading(false);
      });

    return () => controller.abort();
  }, [refreshUnreadCounts, reloadKey]);

  useEffect(() => {
    return () => detailRequestRef.current?.abort();
  }, []);

  async function handleAddContact(username: string) {
    const addedContact = await addContactRequest(username);
    setContacts((current) =>
      current.some((contact) => contact.id === addedContact.id)
        ? current
        : [addedContact, ...current],
    );
    setContactsError(null);
  }

  async function handleRemoveContact(contactId: number) {
    await removeContactRequest(contactId);
    setContacts((current) => current.filter((contact) => contact.id !== contactId));
  }

  async function handleStartConversation(contact: Contact) {
    const response = await createDirectConversation(contact.user_id);
    const existingConversation = conversations.find(
      (conversation) => conversation.backendId === response.id,
    );
    const conversation = toMessengerConversation(
      response,
      existingConversation?.preview ?? "",
    );

    setConversations((current) =>
      sortConversations([
        conversation,
            ...current.filter((item) => item.id !== conversation.id),
      ]),
    );
    await handleSelectConversation(conversation);
  }

  async function handleSelectConversation(
    conversation: MessengerConversation,
  ) {
    detailRequestRef.current?.abort();
    const controller = new AbortController();
    detailRequestRef.current = controller;
    setSelectedConversationId(conversation.id);
    setMobileView("chat");
    setSelectedConversationLoading(true);
    setSelectedConversationError(null);

    try {
      const [details, members, history] = await Promise.all([
        getConversation(conversation.backendId, controller.signal),
        getConversationMembers(conversation.backendId, controller.signal),
        getConversationMessages(conversation.backendId, controller.signal),
      ]);
      if (controller.signal.aborted) return;

      const updatedConversation = toMessengerConversation(
        details,
        conversation.preview,
        members,
      );
      setConversations((current) =>
        sortConversations(
          current.map((item) =>
            item.id === updatedConversation.id ? updatedConversation : item,
          ),
        ),
      );
      const loadedMessages = history.messages.map(toChatMessage);
      loadedMessages.filter((message) => message.senderId !== currentUserId).forEach((message) => {
        acknowledgeDelivered(conversation.backendId, message.id).catch(() => undefined);
      });
      setMessages((current) => [
        ...current.filter((message) => message.conversationId !== conversation.id),
        ...loadedMessages,
      ]);
    } catch (error) {
      if (!controller.signal.aborted) {
        setSelectedConversationError(
          getErrorMessage(error, "Unable to open this conversation."),
        );
      }
    } finally {
      if (!controller.signal.aborted) setSelectedConversationLoading(false);
    }
  }

  function retryLoading() {
    setContactsLoading(true);
    setConversationsLoading(true);
    setContactsError(null);
    setConversationsError(null);
    setReloadKey((current) => current + 1);
  }

  function handleSendMessage(content: string) {
    if (!selectedConversation || !currentUserId) return;
    const clientMessageId = crypto.randomUUID();
    const createdAt = new Date().toISOString();
    const newMessage: MockMessage = {
      id: `pending-${clientMessageId}`,
      conversationId: selectedConversation.id,
      senderId: currentUserId,
      content,
      createdAt,
      clientMessageId,
      deliveryState: "pending",
    };

    setMessages((currentMessages) => [...currentMessages, newMessage]);
    sendConversationMessage(selectedConversation.backendId, content, clientMessageId)
      .then((message) => {
        applyServerMessage(message);
        setConversations((currentConversations) => sortConversations(currentConversations.map((conversation) =>
          conversation.id === selectedConversation.id
            ? { ...conversation, preview: conversation.conversationType === "group" ? `You: ${content}` : content,
                timestamp: formatActivityTimestamp(message.created_at), dateTime: message.created_at }
            : conversation,
        )));
      })
      .catch(() => setMessages((current) => current.map((message) =>
        message.clientMessageId === clientMessageId ? { ...message, deliveryState: "failed" } : message,
      )));
  }

  const handleTyping = useCallback((active: boolean) => {
    if (selectedConversationBackendId) sendTypingActivity(selectedConversationBackendId, active).catch(() => undefined);
  }, [selectedConversationBackendId]);

  const handleReadMessage = useCallback((messageId: string) => {
    if (!selectedConversationBackendId || !currentUserId || !/^\d+$/.test(messageId) || readAckRef.current.has(messageId)) return;
    readAckRef.current.add(messageId);
    acknowledgeRead(selectedConversationBackendId, messageId).then(() => refreshUnreadCounts()).catch(() => readAckRef.current.delete(messageId));
  }, [currentUserId, refreshUnreadCounts, selectedConversationBackendId]);

  return (
    <div className="flex h-dvh min-h-0 w-full min-w-0 overflow-hidden bg-[#10171d] text-[#e7edf2]">
      <aside
        aria-label="Conversation list"
        className={`${mobileView === "conversations" ? "flex" : "hidden"} h-dvh min-h-0 w-full min-w-0 flex-col border-r border-[#26323b] bg-[#151d24] md:flex md:w-[360px] md:shrink-0 lg:w-[390px]`}
      >
        <ConversationList
          conversations={conversations}
          contacts={contacts}
          isLoading={conversationsLoading}
          error={conversationsError}
          contactsLoading={contactsLoading}
          contactsError={contactsError}
          selectedConversationId={selectedConversationId}
          onSelectConversation={handleSelectConversation}
          onRetry={retryLoading}
          onAddContact={handleAddContact}
          onRemoveContact={handleRemoveContact}
          onStartConversation={handleStartConversation}
          onLogout={logout}
        />
      </aside>
      <main
        aria-label="Chat area"
        className={`${mobileView === "chat" ? "flex" : "hidden"} min-h-0 min-w-0 flex-1 md:flex`}
      >
        <ChatPanel
          conversation={selectedConversation}
          messages={messages}
          isConversationLoading={selectedConversationLoading}
          conversationError={selectedConversationError}
          onSendMessage={handleSendMessage}
          currentUserId={currentUserId}
          connectionStatus={connectionStatus}
          typing={typingUserId !== null}
          onTyping={handleTyping}
          onReadMessage={handleReadMessage}
          onBack={() => setMobileView("conversations")}
        />
      </main>
    </div>
  );
}
