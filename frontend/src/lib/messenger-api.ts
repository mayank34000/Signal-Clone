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
  created_at: string;
  updated_at: string;
  member_count: number;
  other_participant: ConversationParticipant | null;
};

export type ConversationMember = ConversationParticipant & {
  role: string;
  joined_at: string;
};

export type MessageResponse = {
  id: string;
  conversation_id: string;
  sender_id: string;
  content: string;
  created_at: string;
  client_message_id: string | null;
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
