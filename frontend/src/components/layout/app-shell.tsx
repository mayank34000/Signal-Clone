"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { useAuth } from "@/components/auth/auth-provider";
import { ChatPanel } from "@/components/chat/chat-panel";
import type { MockMessage } from "@/components/chat/types";
import { ConversationList } from "@/components/conversations/conversation-list";
import type { MessengerConversation } from "@/components/conversations/types";
import { GroupDetailsPanel } from "@/components/groups/group-details-panel";
import { FeaturePlaceholderDialog, type PlaceholderFeature } from "@/components/settings/feature-placeholders";
import { SettingsDialog } from "@/components/settings/settings-dialog";
import {
  acknowledgeDelivered,
  acknowledgeRead,
  addContact as addContactRequest,
  addGroupMember,
  createGroup,
  createDirectConversation,
  deleteConversationMessage,
  editConversationMessage,
  getContacts,
  getConversation,
  getConversationMembers,
  getConversations,
  getConversationMessages,
  getGroup,
  getUnreadCounts,
  removeGroupMember,
  removeMessageReaction,
  sendConversationMessage,
  setMessageReaction,
  sendTypingActivity,
  updateGroup,
  updateGroupMemberRole,
  removeContact as removeContactRequest,
  type Contact,
  type Conversation,
  type ConversationMember,
  type GroupCreatePayload,
  type GroupResponse,
  type MessageReactionSummary,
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
  const lastMessage = conversation.last_message;
  const lastContent = lastMessage?.deleted_at
    ? "Message deleted"
    : lastMessage?.message_type === "attachment"
      ? "📎 Attachment"
      : lastMessage?.content ?? "";
  const lastPreview = lastMessage
    ? conversation.conversation_type === "group"
      ? `${lastMessage.sender_name}: ${lastContent}`
      : lastContent
    : preview;
  const activityAt = lastMessage?.created_at ?? conversation.updated_at;

  return {
    id: String(conversation.id),
    backendId: conversation.id,
    conversationType: conversation.conversation_type,
    name,
    initials: getInitials(name),
    avatarColor: avatarColors[conversation.id % avatarColors.length],
    preview: lastPreview,
    timestamp: formatActivityTimestamp(activityAt),
    dateTime: activityAt,
    memberCount: conversation.member_count,
    memberNames: members.map((member) => member.display_name),
    memberProfiles: members.map((member) => ({ userId: String(member.user_id), displayName: member.display_name, role: member.role })),
    description: conversation.description ?? null,
    avatarUrl: conversation.avatar_url ?? null,
    createdBy: conversation.created_by ?? null,
    unreadCount: 0,
    lastMessageId: lastMessage?.id ?? null,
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
    messageType: message.message_type,
    replyToMessageId: message.reply_to_message_id,
    replyPreview: message.reply_preview,
    linkPreview: message.link_preview,
    editCount: message.edit_count,
    reactionVersion: message.reaction_version,
    editHistory: message.edit_history,
    editedAt: message.edited_at,
    deletedAt: message.deleted_at,
    isDeleted: message.is_deleted,
    clientMessageId: message.client_message_id ?? undefined,
    deliveryState: message.receipt_status ?? undefined,
    receiptSummary: message.receipt_summary ?? undefined,
    reactions: message.reactions,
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
  const [typingUserIds, setTypingUserIds] = useState<string[]>([]);
  const typingTimersRef = useRef(new Map<string, ReturnType<typeof setTimeout>>());
  const [groupDetails, setGroupDetails] = useState<GroupResponse | null>(null);
  const [groupDetailsOpen, setGroupDetailsOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [placeholderFeature, setPlaceholderFeature] = useState<PlaceholderFeature | null>(null);
  const [wallpaperByConversation, setWallpaperByConversation] = useState<Record<string, string>>({});
  const [wallpapersLoaded, setWallpapersLoaded] = useState(false);
  const unreadFetchSequenceRef = useRef(0);
  const unreadEventRevisionRef = useRef(0);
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

  useEffect(() => {
    try {
      const stored = localStorage.getItem("signal-clone-chat-wallpapers");
      if (stored) {
        const parsed = JSON.parse(stored) as Record<string, unknown>;
        const validEntries = Object.entries(parsed).filter((entry): entry is [string, string] => typeof entry[1] === "string");
        queueMicrotask(() => setWallpaperByConversation(Object.fromEntries(validEntries)));
      }
    } catch { /* An invalid local preference falls back to the default wallpaper. */ }
    queueMicrotask(() => setWallpapersLoaded(true));
  }, []);

  useEffect(() => {
    if (!wallpapersLoaded) return;
    try { localStorage.setItem("signal-clone-chat-wallpapers", JSON.stringify(wallpaperByConversation)); }
    catch { /* Appearance still works for the current session if storage is unavailable. */ }
  }, [wallpaperByConversation, wallpapersLoaded]);

  const applyServerMessage = useCallback((message: MessageResponse) => {
    const incoming = toChatMessage(message);
    setMessages((current) => {
      const existing = current.findIndex(
        (item) => item.id === incoming.id ||
          (incoming.clientMessageId && item.clientMessageId === incoming.clientMessageId),
      );
      if (existing < 0) return [...current, incoming];
      return current.map((item, index) => {
        if (index !== existing) return item;
        const existingVersion = Date.parse(item.editedAt ?? item.createdAt);
        const incomingVersion = Date.parse(incoming.editedAt ?? incoming.createdAt);
        if (item.isDeleted && !incoming.isDeleted) return item;
        if (!incoming.isDeleted && incomingVersion < existingVersion) return item;
        return { ...incoming, reactions: incoming.reactions ?? item.reactions };
      });
    });
  }, []);

  const updateConversationPreview = useCallback((message: MessageResponse) => {
    const conversationId = Number(message.conversation_id);
    if (!Number.isSafeInteger(conversationId)) return;
    setConversations((current) => sortConversations(current.map((conversation) => {
      if (conversation.backendId !== conversationId) return conversation;
      const isCurrentLatest = conversation.lastMessageId === message.id;
      const isNewer = Date.parse(message.created_at) >= Date.parse(conversation.dateTime);
      if (!isCurrentLatest && !isNewer) return conversation;
      const senderName = message.sender_id === currentUserId
        ? "You"
        : conversation.memberProfiles.find((member) => member.userId === message.sender_id)?.displayName ?? "A member";
      const text = message.is_deleted || message.deleted_at
        ? "Message deleted"
        : message.message_type === "attachment"
          ? "📎 Attachment"
          : message.content ?? "";
      const preview = conversation.conversationType === "group" ? `${senderName}: ${text}` : text;
      const activityAt = isCurrentLatest ? conversation.dateTime : message.created_at;
      return {
        ...conversation,
        preview,
        timestamp: formatActivityTimestamp(activityAt),
        dateTime: activityAt,
        lastMessageId: message.id,
      };
    })));
  }, [currentUserId]);

  const refreshUnreadCounts = useCallback(() => {
    const sequence = ++unreadFetchSequenceRef.current;
    const eventRevision = unreadEventRevisionRef.current;
    getUnreadCounts().then(({ conversations: counts }) => {
      if (sequence !== unreadFetchSequenceRef.current || eventRevision !== unreadEventRevisionRef.current) return;
      const countById = new Map(counts.map((item) => [item.conversation_id, item.unread_count]));
      setConversations((current) => current.map((conversation) => ({
        ...conversation,
        unreadCount: countById.get(String(conversation.backendId)) ?? 0,
      })));
    }).catch(() => undefined);
  }, []);

  const refreshGroupState = useCallback(async (groupId: number) => {
    const [group, conversation, members] = await Promise.all([
      getGroup(groupId), getConversation(groupId), getConversationMembers(groupId),
    ]);
    setGroupDetails((current) => current?.id === groupId ? group : current);
    setConversations((current) => current.map((item) => item.backendId === groupId
      ? { ...toMessengerConversation(conversation, item.preview, members), unreadCount: item.unreadCount, lastMessageId: item.lastMessageId }
      : item));
  }, []);

  const handleRealtimeEvent = useCallback((event: RealtimeEvent | { type: "message"; data: MessageResponse }) => {
    if (event.type === "message:new" || event.type === "message") {
      const message = event.data as unknown as MessageResponse;
      updateConversationPreview(message);
      if (message.sender_id !== currentUserId) {
        acknowledgeDelivered(Number(message.conversation_id), message.id).catch(() => undefined);
      }
    } else if (event.type === "message:updated" || event.type === "message:deleted" || event.type === "message:preview_updated") {
      const message = event.data as unknown as MessageResponse;
      applyServerMessage(message);
      updateConversationPreview(message);
    } else if (event.type === "conversation:preview_updated") {
      const message = event.data as unknown as MessageResponse;
      applyServerMessage(message);
      updateConversationPreview(message);
    } else if (event.type === "message:delivered") {
      const data = event.data as { message_id?: string; status?: string };
      if (data.message_id) setMessages((current) => current.map((message) => message.id === data.message_id
        ? { ...message, deliveryState: data.status === "read" ? "read" : "delivered",
            receiptSummary: (event.data as { receipt_summary?: MockMessage["receiptSummary"] }).receipt_summary ?? message.receiptSummary }
        : message));
    } else if (event.type === "message:read") {
      const data = event.data as { message_ids?: string[] };
      const ids = new Set(data.message_ids ?? []);
      const summaries = new Map(((event.data as { receipts?: { message_id: string; receipt_summary: NonNullable<MockMessage["receiptSummary"]> }[] }).receipts ?? []).map((item) => [item.message_id, item.receipt_summary]));
      setMessages((current) => current.map((message) => ids.has(message.id) ? { ...message, deliveryState: "read", receiptSummary: summaries.get(message.id) ?? message.receiptSummary } : message));
    } else if (event.type === "message:reaction_added" || event.type === "message:reaction_removed") {
      const data = event.data as {
        message_id?: string;
        user_id?: string;
        actor_reaction?: string | null;
        reaction_version?: number;
        reactions?: { emoji: string; count: number }[];
      };
      if (data.message_id && data.reactions) {
        setMessages((current) => current.map((message) => {
          if (message.id !== data.message_id) return message;
          if (data.reaction_version !== undefined && (message.reactionVersion ?? -1) >= data.reaction_version) return message;
          const existing = new Map((message.reactions ?? []).map((reaction) => [reaction.emoji, reaction]));
          const reactions: MessageReactionSummary[] = data.reactions!.map((reaction) => ({
            ...reaction,
            reacted_by_me: data.user_id === currentUserId
              ? reaction.emoji === data.actor_reaction
              : existing.get(reaction.emoji)?.reacted_by_me ?? false,
          }));
          return { ...message, reactions, reactionVersion: data.reaction_version };
        }));
      }
    } else if (event.type === "typing:start" || event.type === "typing:stop") {
      const data = event.data as { user_id?: string };
      if (data.user_id && data.user_id !== currentUserId) {
        const previousTimer = typingTimersRef.current.get(data.user_id);
        if (previousTimer) clearTimeout(previousTimer);
        if (event.type === "typing:start") {
          setTypingUserIds((current) => current.includes(data.user_id!) ? current : [...current, data.user_id!]);
          typingTimersRef.current.set(data.user_id, setTimeout(() => {
            setTypingUserIds((current) => current.filter((userId) => userId !== data.user_id));
            typingTimersRef.current.delete(data.user_id!);
          }, 2500));
        } else {
          setTypingUserIds((current) => current.filter((userId) => userId !== data.user_id));
          typingTimersRef.current.delete(data.user_id);
        }
      }
    }
    if (event.type === "conversation:unread_updated") {
      // The count in the event is a useful hint, but DB counts are authoritative.
      // Re-fetch after each event so an out-of-order older event cannot regress a badge.
      unreadEventRevisionRef.current += 1;
      refreshUnreadCounts();
    }
    if (event.type === "conversation:added") setReloadKey((current) => current + 1);
    if (event.type === "conversation:removed") {
      const conversationId = String((event.data as { conversation_id?: string }).conversation_id ?? "");
      setReloadKey((current) => current + 1);
      if (conversationId && conversationId === selectedConversationId) {
        setSelectedConversationId(null);
        setGroupDetails(null);
        setGroupDetailsOpen(false);
        setMobileView("conversations");
      }
    }
    if (event.type === "conversation:group_updated" || event.type === "conversation:members_updated") {
      const conversationId = Number((event.data as { conversation_id?: string }).conversation_id);
      if (Number.isSafeInteger(conversationId)) void refreshGroupState(conversationId).catch(() => undefined);
    }
    if (event.type === "message:new" || event.type === "message" || event.type === "message:read") refreshUnreadCounts();
  }, [applyServerMessage, currentUserId, refreshGroupState, refreshUnreadCounts, selectedConversationId, updateConversationPreview]);

  const syncSelectedConversation = useCallback(() => {
    if (!selectedConversation) return;
    getConversationMessages(selectedConversation.backendId)
      .then(({ messages: history }) => history.forEach(applyServerMessage))
      .catch(() => undefined);
  }, [applyServerMessage, selectedConversation]);

  const handleRealtimeReconnect = useCallback(() => {
    syncSelectedConversation();
    refreshUnreadCounts();
    setReloadKey((current) => current + 1);
  }, [refreshUnreadCounts, syncSelectedConversation]);

  const { status: connectionStatus } = useChatSocket(
    selectedConversationBackendId,
    conversations.map((conversation) => conversation.backendId),
    currentUserId,
    applyServerMessage,
    handleRealtimeEvent,
    handleRealtimeReconnect,
  );

  useEffect(() => { refreshUnreadCounts(); }, [refreshUnreadCounts, reloadKey]);
  useEffect(() => {
    if (process.env.NEXT_PUBLIC_REALTIME_PROVIDER === "ably") return;
    const interval = setInterval(() => {
      if (document.visibilityState !== "visible") return;
      refreshUnreadCounts();
      getConversations().then((items) => setConversations((current) => {
        const previousById = new Map(current.map((item) => [item.backendId, item]));
        return sortConversations(items.map((item) => {
          const previous = previousById.get(item.id);
          const fresh = toMessengerConversation(item, previous?.preview ?? "");
          return previous ? {
            ...fresh,
            memberNames: previous.memberNames,
            memberProfiles: previous.memberProfiles,
            description: fresh.description,
            avatarUrl: fresh.avatarUrl,
            unreadCount: previous.unreadCount,
          } : fresh;
        }));
      })).catch(() => undefined);
    }, 15000);
    return () => clearInterval(interval);
  }, [refreshUnreadCounts]);
  useEffect(() => () => { typingTimersRef.current.forEach((timer) => clearTimeout(timer)); }, []);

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

  async function handleCreateGroup(payload: GroupCreatePayload) {
    return createGroup(payload);
  }

  async function handleGroupCreated(group: GroupResponse) {
    const details = await getConversation(group.id);
    const members = await getConversationMembers(group.id);
    const conversation = toMessengerConversation(details, "", members);
    setConversations((current) => sortConversations([conversation, ...current.filter((item) => item.id !== conversation.id)]));
    await handleSelectConversation(conversation);
  }

  async function handleSelectConversation(
    conversation: MessengerConversation,
  ) {
    detailRequestRef.current?.abort();
    const controller = new AbortController();
    detailRequestRef.current = controller;
    setSelectedConversationId(conversation.id);
    setGroupDetails(null);
    setGroupDetailsOpen(false);
    setMobileView("chat");
    setSelectedConversationLoading(true);
    setSelectedConversationError(null);

    try {
      const [details, members, history, group] = await Promise.all([
        getConversation(conversation.backendId, controller.signal),
        getConversationMembers(conversation.backendId, controller.signal),
        getConversationMessages(conversation.backendId, controller.signal),
        conversation.conversationType === "group" ? getGroup(conversation.backendId, controller.signal) : Promise.resolve(null),
      ]);
      if (controller.signal.aborted) return;
      setGroupDetails(group);

      const updatedConversation = toMessengerConversation(
        details,
        conversation.preview,
        members,
      );
      setConversations((current) =>
        sortConversations(
          current.map((item) =>
            item.id === updatedConversation.id
              ? { ...updatedConversation, lastMessageId: item.lastMessageId }
              : item,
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

  function handleSendMessage(content: string, replyToMessageId?: string | null) {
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
      replyToMessageId,
      deliveryState: "pending",
    };

    setMessages((currentMessages) => [...currentMessages, newMessage]);
    sendConversationMessage(selectedConversation.backendId, content, clientMessageId, replyToMessageId)
      .then((message) => {
        applyServerMessage(message);
        updateConversationPreview(message);
      })
      .catch(() => setMessages((current) => current.map((message) =>
        message.clientMessageId === clientMessageId ? { ...message, deliveryState: "failed" } : message,
      )));
  }

  const handleSaveEdit = useCallback(async (messageId: string, content: string) => {
    if (!selectedConversationBackendId) return;
    const message = await editConversationMessage(selectedConversationBackendId, messageId, content);
    applyServerMessage(message);
    updateConversationPreview(message);
  }, [applyServerMessage, selectedConversationBackendId, updateConversationPreview]);

  const handleDeleteMessage = useCallback(async (messageId: string) => {
    if (!selectedConversationBackendId) return;
    const message = await deleteConversationMessage(selectedConversationBackendId, messageId);
    applyServerMessage(message);
    updateConversationPreview(message);
  }, [applyServerMessage, selectedConversationBackendId, updateConversationPreview]);

  const handleTyping = useCallback((active: boolean) => {
    if (selectedConversationBackendId) sendTypingActivity(selectedConversationBackendId, active).catch(() => undefined);
  }, [selectedConversationBackendId]);

  const handleReadMessage = useCallback((messageId: string) => {
    if (!selectedConversationBackendId || !currentUserId || !/^\d+$/.test(messageId) || readAckRef.current.has(messageId)) return;
    readAckRef.current.add(messageId);
    acknowledgeRead(selectedConversationBackendId, messageId).then(() => refreshUnreadCounts()).catch(() => readAckRef.current.delete(messageId));
  }, [currentUserId, refreshUnreadCounts, selectedConversationBackendId]);

  const handleReact = useCallback(async (messageId: string, emoji: string) => {
    if (!selectedConversationBackendId) return;
    const response = await setMessageReaction(selectedConversationBackendId, messageId, emoji);
    setMessages((current) => current.map((message) => message.id === response.message_id
      ? response.reaction_version >= (message.reactionVersion ?? 0)
        ? { ...message, reactions: response.reactions, reactionVersion: response.reaction_version }
        : message
      : message));
  }, [selectedConversationBackendId]);

  const handleRemoveReaction = useCallback(async (messageId: string) => {
    if (!selectedConversationBackendId) return;
    const response = await removeMessageReaction(selectedConversationBackendId, messageId);
    setMessages((current) => current.map((message) => message.id === response.message_id
      ? response.reaction_version >= (message.reactionVersion ?? 0)
        ? { ...message, reactions: response.reactions, reactionVersion: response.reaction_version }
        : message
      : message));
  }, [selectedConversationBackendId]);

  const handleUpdateGroup = async (values: { name: string; description: string; avatar_url: string }) => {
    if (!selectedConversationBackendId) return;
    const updated = await updateGroup(selectedConversationBackendId, {
      name: values.name,
      description: values.description || null,
      avatar_url: values.avatar_url || null,
    });
    setGroupDetails(updated);
    await refreshGroupState(selectedConversationBackendId);
  };

  const handleAddGroupMember = async (userId: number) => {
    if (!selectedConversationBackendId) return;
    await addGroupMember(selectedConversationBackendId, userId);
    await refreshGroupState(selectedConversationBackendId);
  };

  const handleRemoveGroupMember = async (userId: number) => {
    if (!selectedConversationBackendId) return;
    await removeGroupMember(selectedConversationBackendId, userId);
    await refreshGroupState(selectedConversationBackendId);
  };

  const handleChangeGroupRole = async (userId: number, role: "admin" | "member") => {
    if (!selectedConversationBackendId) return;
    await updateGroupMemberRole(selectedConversationBackendId, userId, role);
    await refreshGroupState(selectedConversationBackendId);
  };

  const handleLeaveGroup = async () => {
    if (!selectedConversationBackendId || !currentUserId) return;
    await removeGroupMember(selectedConversationBackendId, Number(currentUserId));
    setGroupDetails(null);
    setGroupDetailsOpen(false);
    setSelectedConversationId(null);
    setMobileView("conversations");
    setReloadKey((current) => current + 1);
  };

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
          onCreateGroup={handleCreateGroup}
          onGroupCreated={handleGroupCreated}
          onLogout={logout}
          onOpenSettings={() => setSettingsOpen(true)}
          onOpenStories={() => setPlaceholderFeature("stories")}
        />
      </aside>
      <main
        aria-label="Chat area"
        className={`${mobileView === "chat" ? "flex" : "hidden"} min-h-0 min-w-0 flex-1 md:flex`}
      >
        <ChatPanel
          key={selectedConversationId ?? "no-conversation"}
          conversation={selectedConversation}
          messages={messages}
          isConversationLoading={selectedConversationLoading}
          conversationError={selectedConversationError}
          onSendMessage={handleSendMessage}
          onSaveEdit={handleSaveEdit}
          onDeleteMessage={handleDeleteMessage}
          currentUserId={currentUserId}
          connectionStatus={connectionStatus}
          typing={typingUserIds.length > 0}
          typingNames={typingUserIds.map((userId) => selectedConversation?.memberProfiles.find((member) => member.userId === userId)?.displayName ?? "A member")}
          onTyping={handleTyping}
          onReadMessage={handleReadMessage}
          onReact={handleReact}
          onRemoveReaction={handleRemoveReaction}
          onOpenCall={(feature) => setPlaceholderFeature(feature)}
          onOpenGroupDetails={() => setGroupDetailsOpen(true)}
          wallpaper={selectedConversationBackendId ? wallpaperByConversation[String(selectedConversationBackendId)] ?? null : null}
          onWallpaperChange={(wallpaper) => {
            if (!selectedConversationBackendId) return;
            setWallpaperByConversation((current) => {
              const next = { ...current };
              if (wallpaper) next[String(selectedConversationBackendId)] = wallpaper;
              else delete next[String(selectedConversationBackendId)];
              return next;
            });
          }}
          onBack={() => setMobileView("conversations")}
        />
      </main>
      {groupDetailsOpen && groupDetails && selectedConversation ? (
        <GroupDetailsPanel
          group={groupDetails}
          contacts={contacts}
          currentUserId={currentUserId}
          onUpdate={handleUpdateGroup}
          onAddMember={handleAddGroupMember}
          onRemoveMember={handleRemoveGroupMember}
          onChangeRole={handleChangeGroupRole}
          onLeave={handleLeaveGroup}
          onClose={() => setGroupDetailsOpen(false)}
        />
      ) : null}
      <SettingsDialog open={settingsOpen} onClose={() => setSettingsOpen(false)} />
      <FeaturePlaceholderDialog feature={placeholderFeature} onClose={() => setPlaceholderFeature(null)} />
    </div>
  );
}
