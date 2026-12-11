"use client";

import { useState } from "react";

import { useAuth } from "@/components/auth/auth-provider";
import { CURRENT_USER_ID, mockMessages } from "@/components/chat/mock-messages";
import type { MockMessage } from "@/components/chat/types";
import { ChatPanel } from "@/components/chat/chat-panel";
import { ConversationList } from "@/components/conversations/conversation-list";
import { mockConversations } from "@/components/conversations/mock-conversations";
import type { MockConversation } from "@/components/conversations/mock-conversations";

function sortConversationsByActivity(conversations: MockConversation[]) {
  return [...conversations].sort(
    (a, b) => Date.parse(b.dateTime) - Date.parse(a.dateTime),
  );
}

export function AppShell() {
  const { logout } = useAuth();
  const [conversations, setConversations] = useState(() =>
    sortConversationsByActivity(mockConversations),
  );
  const [messages, setMessages] = useState(mockMessages);
  const [selectedConversationId, setSelectedConversationId] = useState<
    string | null
  >(null);
  const [mobileView, setMobileView] = useState<"conversations" | "chat">(
    "conversations",
  );
  const selectedConversation =
    conversations.find(({ id }) => id === selectedConversationId) ?? null;

  function handleSelectConversation(conversation: MockConversation) {
    setSelectedConversationId(conversation.id);
    setMobileView("chat");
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
      sortConversationsByActivity(
        currentConversations.map((conversation) =>
          conversation.id === selectedConversation.id
            ? {
                ...conversation,
                preview:
                  conversation.id === "family-chat" ||
                  conversation.id === "weekend-plans"
                    ? `You: ${content}`
                    : content,
                timestamp: new Intl.DateTimeFormat(undefined, {
                  hour: "numeric",
                  minute: "2-digit",
                }).format(new Date(createdAt)),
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
          selectedConversationId={selectedConversationId}
          onSelectConversation={handleSelectConversation}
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
          onSendMessage={handleSendMessage}
          onBack={() => setMobileView("conversations")}
        />
      </main>
    </div>
  );
}
