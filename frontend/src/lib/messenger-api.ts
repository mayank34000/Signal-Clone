import { apiRequest } from "@/lib/api-client";

export type Contact = {
  id: number;
  user_id: number;
  username: string;
  display_name: string;
  avatar_url: string | null;
  phone_number: string | null;
  created_at: string;
};

export type UserSearchResult = {
  id: number;
  username: string;
  display_name: string;
  avatar_url: string | null;
};

export type ConversationParticipant = {
  user_id: number;
  username: string;
  display_name: string;
  avatar_url: string | null;
};

export type Conversation = {
  id: number;
  conversation_type: "direct" | "group";
  group_name: string | null;
  description?: string | null;
  avatar_url?: string | null;
  created_by?: number | null;
  created_at: string;
  updated_at: string;
  member_count: number;
  other_participant: ConversationParticipant | null;
};

export type ConversationMember = ConversationParticipant & {
  role: string;
  joined_at: string;
  left_at?: string | null;
  active?: boolean;
};

export type GroupResponse = {
  id: number;
  name: string;
  description: string | null;
  avatar_url: string | null;
  created_by: number;
  created_at: string;
  updated_at: string;
  member_count: number;
  members: (ConversationMember & { active: boolean; left_at: string | null })[];
};

export type GroupCreatePayload = {
  name: string;
  description?: string;
  avatar_url?: string;
  member_ids: number[];
};

export type MessageReceiptSummary = {
  recipient_count: number;
  delivered_count: number;
  read_count: number;
};

export type MessageResponse = {
  id: string;
  conversation_id: string;
  sender_id: string;
  content: string;
  created_at: string;
  client_message_id: string | null;
  receipt_status?: "sent" | "delivered" | "read" | null;
  receipt_summary?: MessageReceiptSummary | null;
};

export type RealtimeEvent = {
  type: "message:new" | "message:delivered" | "message:read" | "typing:start" | "typing:stop" | "conversation:unread_updated" | "conversation:group_updated" | "conversation:members_updated" | "conversation:added" | "conversation:removed";
  data: Record<string, unknown>;
};

export type MessageHistoryResponse = {
  messages: MessageResponse[];
  has_more: boolean;
  next_cursor: number | null;
};

export function getContacts(signal?: AbortSignal) {
  return apiRequest<Contact[]>("/api/contacts", { signal });
}

export function addContact(username: string) {
  return apiRequest<Contact>("/api/contacts", {
    method: "POST",
    body: JSON.stringify({ username }),
  });
}

export function removeContact(contactId: number) {
  return apiRequest<void>(`/api/contacts/${contactId}`, { method: "DELETE" });
}

export function searchUsers(query: string, signal?: AbortSignal) {
  return apiRequest<UserSearchResult[]>(
    `/api/users/search?q=${encodeURIComponent(query)}`,
    { signal },
  );
}

export function getConversations(signal?: AbortSignal) {
  return apiRequest<Conversation[]>("/api/conversations", { signal });
}

export function createDirectConversation(targetUserId: number) {
  return apiRequest<Conversation>("/api/conversations/direct", {
    method: "POST",
    body: JSON.stringify({ target_user_id: targetUserId }),
  });
}

export function getConversation(conversationId: number, signal?: AbortSignal) {
  return apiRequest<Conversation>(`/api/conversations/${conversationId}`, {
    signal,
  });
}

export function getConversationMembers(
  conversationId: number,
  signal?: AbortSignal,
) {
  return apiRequest<ConversationMember[]>(
    `/api/conversations/${conversationId}/members`,
    { signal },
  );
}

export function getConversationMessages(
  conversationId: number,
  signal?: AbortSignal,
) {
  return apiRequest<MessageHistoryResponse>(
    `/api/conversations/${conversationId}/messages?limit=100`,
    { signal },
  );
}

export function sendConversationMessage(conversationId: number, content: string, clientMessageId: string) {
  return apiRequest<MessageResponse>(`/api/conversations/${conversationId}/messages`, {
    method: "POST",
    body: JSON.stringify({ content, client_message_id: clientMessageId }),
  });
}

export function acknowledgeDelivered(conversationId: number, messageId: string) {
  return apiRequest(`/api/conversations/${conversationId}/messages/${messageId}/delivered`, { method: "POST" });
}

export function acknowledgeRead(conversationId: number, messageId: string) {
  return apiRequest(`/api/conversations/${conversationId}/read`, {
    method: "POST",
    body: JSON.stringify({ message_id: Number(messageId) }),
  });
}

export function sendTypingActivity(conversationId: number, active: boolean) {
  return apiRequest(`/api/conversations/${conversationId}/typing`, {
    method: "POST",
    body: JSON.stringify({ active }),
  });
}

export function getUnreadCounts(signal?: AbortSignal) {
  return apiRequest<{ conversations: { conversation_id: string; unread_count: number }[]; total_unread: number }>(
    "/api/conversations/unread-counts", { signal },
  );
}

export function createGroup(payload: GroupCreatePayload) {
  return apiRequest<GroupResponse>("/api/groups", { method: "POST", body: JSON.stringify(payload) });
}

export function getGroup(groupId: number, signal?: AbortSignal) {
  return apiRequest<GroupResponse>(`/api/groups/${groupId}`, { signal });
}

export function updateGroup(groupId: number, payload: { name?: string; description?: string | null; avatar_url?: string | null }) {
  return apiRequest<GroupResponse>(`/api/groups/${groupId}`, { method: "PATCH", body: JSON.stringify(payload) });
}

export function addGroupMember(groupId: number, userId: number) {
  return apiRequest<ConversationMember>(`/api/groups/${groupId}/members`, { method: "POST", body: JSON.stringify({ user_id: userId }) });
}

export function removeGroupMember(groupId: number, userId: number) {
  return apiRequest<void>(`/api/groups/${groupId}/members/${userId}`, { method: "DELETE" });
}

export function updateGroupMemberRole(groupId: number, userId: number, role: "admin" | "member") {
  return apiRequest<ConversationMember>(`/api/groups/${groupId}/members/${userId}/role`, { method: "PATCH", body: JSON.stringify({ role }) });
}
