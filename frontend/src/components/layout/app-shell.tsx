"use client";

import { useState } from "react";

import { ChatPanel } from "@/components/chat/chat-panel";
import { ConversationList } from "@/components/conversations/conversation-list";
import type { MockConversation } from "@/components/conversations/mock-conversations";

export function AppShell() {
  const [selectedConversation, setSelectedConversation] =
    useState<MockConversation | null>(null);
  const [mobileView, setMobileView] = useState<"conversations" | "chat">(
    "conversations",
  );

  function handleSelectConversation(conversation: MockConversation) {
    setSelectedConversation(conversation);
    setMobileView("chat");
  }

  return (
    <div className="flex min-h-dvh w-full min-w-0 overflow-hidden bg-[#10171d] text-[#e7edf2] md:h-dvh md:min-h-0">
      <aside
        aria-label="Conversation list"
        className={`${mobileView === "conversations" ? "flex" : "hidden"} h-dvh w-full min-w-0 flex-col border-r border-[#26323b] bg-[#151d24] md:flex md:w-[360px] md:shrink-0 lg:w-[390px]`}
      >
        <ConversationList
          selectedConversationId={selectedConversation?.id ?? null}
          onSelectConversation={handleSelectConversation}
        />
      </aside>
      <main
        aria-label="Chat area"
        className={`${mobileView === "chat" ? "flex" : "hidden"} min-h-0 min-w-0 flex-1 md:flex`}
      >
        <ChatPanel
          conversation={selectedConversation}
          onBack={() => setMobileView("conversations")}
        />
      </main>
    </div>
  );
}
