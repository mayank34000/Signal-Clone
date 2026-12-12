import type { MockMessage } from "@/components/chat/types";

type MessageBubbleProps = {
  message: MockMessage;
  isSent: boolean;
  senderName?: string;
  timeLabel: string;
  isGroup?: boolean;
};

export function MessageBubble({
  message,
  isSent,
  senderName,
  timeLabel,
  isGroup = false,
}: MessageBubbleProps) {
  const hasValidTimestamp = Number.isFinite(Date.parse(message.createdAt));

  return (
    <li data-incoming-message-id={!isSent ? message.id : undefined} className={`flex flex-col gap-1 ${isSent ? "items-end" : "items-start"}`}>
      <article
        aria-label={
          isSent
            ? "Message sent by you"
            : senderName
              ? `Message from ${senderName}`
              : "Received message"
        }
        className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-sm leading-6 text-white sm:max-w-[70%] lg:max-w-[65%] ${
          isSent
            ? "rounded-br-md bg-[#3a76f0]"
            : "rounded-bl-md bg-[#26323b]"
        }`}
      >
        {senderName && !isSent ? (
          <p className="mb-1 text-xs font-semibold text-[#c3d4e2]">
            {senderName}
          </p>
        ) : null}
        <p className="whitespace-pre-wrap break-words [overflow-wrap:anywhere]">
          {message.content}
        </p>
      </article>
      <time
        dateTime={hasValidTimestamp ? message.createdAt : undefined}
        className="px-1 text-[10px] leading-4 text-[#81909b]"
      >
        {timeLabel}
      </time>
      {isSent && message.deliveryState ? (
        <span aria-label={`Message ${message.deliveryState}`} className={`px-1 text-[10px] ${message.deliveryState === "read" ? "text-[#84b7ff]" : "text-[#aeb9c2]"}`}>
          {message.deliveryState === "pending" ? "Sending…" : message.deliveryState === "failed" ? "Not sent · please try again" : isGroup && message.receiptSummary ? message.receiptSummary.read_count > 0 ? `✓✓ Read by ${message.receiptSummary.read_count} of ${message.receiptSummary.recipient_count}` : message.receiptSummary.delivered_count > 0 ? `✓✓ Delivered to ${message.receiptSummary.delivered_count} of ${message.receiptSummary.recipient_count}` : "✓ Sent" : message.deliveryState === "sent" ? "✓ Sent" : message.deliveryState === "delivered" ? "✓✓ Delivered" : "✓✓ Read"}
        </span>
      ) : null}
    </li>
  );
}
