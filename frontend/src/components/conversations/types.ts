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
  unreadCount: number;
};
