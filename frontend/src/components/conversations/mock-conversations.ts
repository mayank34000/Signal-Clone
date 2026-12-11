export type MockConversation = {
  id: string;
  name: string;
  initials: string;
  avatarColor: string;
  preview: string;
  timestamp: string;
  dateTime: string;
};

export const mockConversations: MockConversation[] = [
  {
    id: "ava-morgan",
    name: "Ava Morgan",
    initials: "AM",
    avatarColor: "bg-[#536b83]",
    preview: "Are we still on for coffee?",
    timestamp: "9:41 AM",
    dateTime: "2026-12-12T09:41:00",
  },
  {
    id: "family-chat",
    name: "Family",
    initials: "F",
    avatarColor: "bg-[#7d6652]",
    preview: "Mum: Sent the photos!",
    timestamp: "Yesterday",
    dateTime: "2026-12-11T18:24:00",
  },
  {
    id: "sam-rivera",
    name: "Sam Rivera",
    initials: "SR",
    avatarColor: "bg-[#576f63]",
    preview: "Voice message",
    timestamp: "Monday",
    dateTime: "2026-12-07T14:10:00",
  },
  {
    id: "weekend-plans",
    name: "Weekend plans",
    initials: "W",
    avatarColor: "bg-[#685e83]",
    preview: "You: Sounds good to me",
    timestamp: "Sunday",
    dateTime: "2026-12-06T20:05:00",
  },
];
