import type { MockMessage } from "@/components/chat/types";

type MessageBubbleProps = {
  message: MockMessage;
  isSent: boolean;
  senderName?: string;
};

export function MessageBubble({
  message,
  isSent,
  senderName,
}: MessageBubbleProps) {
  return (
    <li className={`flex ${isSent ? "justify-end" : "justify-start"}`}>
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
    </li>
  );
}
