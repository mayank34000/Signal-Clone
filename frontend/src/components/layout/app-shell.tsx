import type { ReactNode } from "react";

import { ConversationList } from "@/components/conversations/conversation-list";

type AppShellProps = {
  children: ReactNode;
  mobileView?: "conversations" | "chat";
};

export function AppShell({
  children,
  mobileView = "conversations",
}: AppShellProps) {
  const showConversationsOnMobile = mobileView === "conversations";

  return (
    <div className="flex min-h-dvh w-full min-w-0 overflow-hidden bg-[#10171d] text-[#e7edf2] md:h-dvh md:min-h-0">
      <aside
        aria-label="Conversation list"
        className={`${showConversationsOnMobile ? "flex" : "hidden"} h-dvh w-full min-w-0 flex-col border-r border-[#26323b] bg-[#151d24] md:flex md:w-[360px] md:shrink-0 lg:w-[390px]`}
      >
        <ConversationList />
      </aside>
      <main
        aria-label="Chat area"
        className={`${showConversationsOnMobile ? "hidden" : "flex"} min-h-0 min-w-0 flex-1 md:flex`}
      >
        {children}
      </main>
    </div>
  );
}
