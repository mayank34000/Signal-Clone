import { AppShell } from "@/components/layout/app-shell";
import { ChatPanel } from "@/components/chat/chat-panel";

export default function MessengerPage() {
  return (
    <AppShell mobileView="conversations">
      <ChatPanel />
    </AppShell>
  );
}
