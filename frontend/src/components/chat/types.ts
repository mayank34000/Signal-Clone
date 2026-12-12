import type { MessageReceiptSummary } from "@/lib/messenger-api";

export type MockMessage = {
  id: string;
  conversationId: string;
  senderId: string;
  content: string;
  createdAt: string;
  clientMessageId?: string;
  deliveryState?: "pending" | "failed" | "sent" | "delivered" | "read";
  receiptSummary?: MessageReceiptSummary;
};
