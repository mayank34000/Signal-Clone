import type {
  MessageEditSnapshot,
  MessageLinkPreview,
  MessageReactionSummary,
  MessageReceiptSummary,
  MessageReplyPreview,
} from "@/lib/messenger-api";

export type MockMessage = {
  id: string;
  conversationId: string;
  senderId: string;
  content: string | null;
  createdAt: string;
  messageType?: "text" | "attachment";
  replyToMessageId?: string | null;
  replyPreview?: MessageReplyPreview | null;
  linkPreview?: MessageLinkPreview | null;
  editCount?: number;
  reactionVersion?: number;
  editHistory?: MessageEditSnapshot[];
  editedAt?: string | null;
  deletedAt?: string | null;
  isDeleted?: boolean;
  clientMessageId?: string;
  deliveryState?: "pending" | "failed" | "sent" | "delivered" | "read";
  receiptSummary?: MessageReceiptSummary;
  reactions?: MessageReactionSummary[];
};
