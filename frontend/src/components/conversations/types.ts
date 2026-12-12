export type MessengerConversation = {
  id: string;
  backendId: number;
  conversationType: "direct" | "group";
  name: string;
  initials: string;
  avatarColor: string;
  preview: string;
  timestamp: string;
  dateTime: string;
  memberCount: number;
  memberNames: string[];
  memberProfiles: { userId: string; displayName: string; role: string }[];
  description?: string | null;
  avatarUrl?: string | null;
  createdBy?: number | null;
  unreadCount: number;
  lastMessageId?: string | null;
};
