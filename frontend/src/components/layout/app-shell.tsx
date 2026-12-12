"use client";

import { useEffect, useRef, useState } from "react";

import { useAuth } from "@/components/auth/auth-provider";
import { ChatPanel } from "@/components/chat/chat-panel";
import { CURRENT_USER_ID, mockMessages } from "@/components/chat/mock-messages";
import type { MockMessage } from "@/components/chat/types";
import { ConversationList } from "@/components/conversations/conversation-list";
import type { MessengerConversation } from "@/components/conversations/types";
import {
  addContact as addContactRequest,
  createDirectConversation,
  getContacts,
  getConversation,
  getConversationMembers,
  getConversations,
  removeContact as removeContactRequest,
  type Contact,
  type Conversation,
  type ConversationMember,
} from "@/lib/messenger-api";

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

export function AppShell() {
  const { logout } = useAuth();
  const [contacts, setContacts] = useState<Contact[]>([]);
  const [contactsLoading, setContactsLoading] = useState(true);
  const [contactsError, setContactsError] = useState<string | null>(null);
  const [conversations, setConversations] = useState<MessengerConversation[]>([]);
  const [conversationsLoading, setConversationsLoading] = useState(true);
  const [conversationsError, setConversationsError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [messages, setMessages] = useState<MockMessage[]>(() => [...mockMessages]);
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
  }, [reloadKey]);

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
      const [details, members] = await Promise.all([
        getConversation(conversation.backendId, controller.signal),
        getConversationMembers(conversation.backendId, controller.signal),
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
    if (!selectedConversation) return;

    const createdAt = new Date().toISOString();
    const newMessage: MockMessage = {
      id: `message-${crypto.randomUUID()}`,
      conversationId: selectedConversation.id,
      senderId: CURRENT_USER_ID,
      content,
      createdAt,
    };

    setMessages((currentMessages) => [...currentMessages, newMessage]);
    setConversations((currentConversations) =>
      sortConversations(
        currentConversations.map((conversation) =>
          conversation.id === selectedConversation.id
            ? {
                ...conversation,
                preview:
                  conversation.conversationType === "group"
                    ? `You: ${content}`
                    : content,
                timestamp: formatActivityTimestamp(createdAt),
                dateTime: createdAt,
              }
            : conversation,
        ),
      ),
    );
  }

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
          onBack={() => setMobileView("conversations")}
        />
      </main>
    </div>
  );
}
