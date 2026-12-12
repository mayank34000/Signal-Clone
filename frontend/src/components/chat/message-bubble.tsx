"use client";

import { useState } from "react";

import type { MockMessage } from "@/components/chat/types";

const REACTION_EMOJI = ["👍", "❤️", "😂", "😮", "😢", "🙏"];

type MessageBubbleProps = {
  message: MockMessage;
  isSent: boolean;
  senderName?: string;
  timeLabel: string;
  isGroup?: boolean;
  onReact: (messageId: string, emoji: string) => Promise<void>;
  onRemoveReaction: (messageId: string) => Promise<void>;
  onReply: () => void;
  canEdit: boolean;
  onEdit: () => void;
  onDelete: () => Promise<void>;
};

export function MessageBubble({
  message,
  isSent,
  senderName,
  timeLabel,
  isGroup = false,
  onReact,
  onRemoveReaction,
  onReply,
  canEdit,
  onEdit,
  onDelete,
}: MessageBubbleProps) {
  const [pickerOpen, setPickerOpen] = useState(false);
  const [pending, setPending] = useState(false);
  const [reactionError, setReactionError] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const hasValidTimestamp = Number.isFinite(Date.parse(message.createdAt));

  async function chooseReaction(emoji: string) {
    if (pending) return;
    setPending(true);
    setReactionError(false);
    try {
      await onReact(message.id, emoji);
      setPickerOpen(false);
    } catch {
      setReactionError(true);
    } finally {
      setPending(false);
    }
  }

  async function toggleReaction(emoji: string, reactedByMe: boolean) {
    if (reactedByMe) {
      setPending(true);
      setReactionError(false);
      try {
        await onRemoveReaction(message.id);
      } catch {
        setReactionError(true);
      } finally {
        setPending(false);
      }
    } else {
      await chooseReaction(emoji);
    }
  }

  async function deleteForEveryone() {
    if (window.confirm("Delete this message for everyone?")) {
      try { await onDelete(); } catch { /* The chat remains usable if deletion fails. */ }
    }
  }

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
        {message.replyPreview ? (
          <div className="mb-2 border-l-2 border-[#8db1ff] pl-2 text-xs text-[#c3d4e2]">
            <p className="font-semibold">{message.replyPreview.sender_name}</p>
            <p className="line-clamp-2 break-words">{message.replyPreview.deleted ? "Message deleted" : message.replyPreview.content}</p>
          </div>
        ) : null}
        <p className={`whitespace-pre-wrap break-words [overflow-wrap:anywhere] ${message.isDeleted ? "italic opacity-80" : ""}`}>
          {message.isDeleted ? (isSent ? "You deleted this message" : "This message was deleted") : message.content}
        </p>
        {message.linkPreview && !message.isDeleted ? (
          <a href={message.linkPreview.url} target="_blank" rel="noreferrer noopener" className="mt-2 block overflow-hidden rounded-xl border border-white/15 bg-black/10 text-inherit no-underline">
            <span className="block px-3 py-2">
              <span className="block text-[10px] uppercase tracking-wide opacity-70">{message.linkPreview.domain}</span>
              <span className="mt-0.5 block font-semibold">{message.linkPreview.title}</span>
              {message.linkPreview.description ? <span className="mt-0.5 block line-clamp-2 text-xs opacity-80">{message.linkPreview.description}</span> : null}
            </span>
          </a>
        ) : null}
      </article>
      {!message.isDeleted ? <div className={`flex max-w-[85%] flex-wrap items-center gap-1 ${isSent ? "justify-end" : "justify-start"}`}>
        {(message.reactions ?? []).map((reaction) => (
          <button
            key={reaction.emoji}
            type="button"
            aria-label={`${reaction.emoji}, ${reaction.count}${reaction.count === 1 ? " reaction" : " reactions"}${reaction.reacted_by_me ? ", selected by you" : ""}`}
            aria-pressed={reaction.reacted_by_me}
            disabled={pending}
            onClick={() => void toggleReaction(reaction.emoji, reaction.reacted_by_me)}
            className={`inline-flex min-h-7 items-center gap-1 rounded-full border px-2 text-xs transition-colors disabled:opacity-60 ${reaction.reacted_by_me ? "border-[#6e9df4] bg-[#263f68] text-white" : "border-[#34424c] bg-[#18222a] text-[#d0dae1] hover:border-[#637788]"}`}
          >
            <span aria-hidden="true">{reaction.emoji}</span>
            <span>{reaction.count}</span>
          </button>
        ))}
        <div className="relative">
          <button
            type="button"
            aria-label="Add reaction"
            aria-expanded={pickerOpen}
            disabled={pending}
            onClick={() => { setReactionError(false); setPickerOpen((open) => !open); }}
            className="flex size-7 items-center justify-center rounded-full border border-transparent text-sm text-[#91a0ab] hover:border-[#34424c] hover:bg-[#18222a] hover:text-[#e7edf2] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#6b95ed]"
          >
            <span aria-hidden="true">☺</span>
          </button>
          {pickerOpen ? (
            <div role="group" aria-label="Choose a reaction" className={`absolute z-10 bottom-8 flex gap-1 rounded-xl border border-[#34424c] bg-[#18222a] p-1.5 shadow-xl ${isSent ? "right-0" : "left-0"}`}>
              {REACTION_EMOJI.map((emoji) => (
                <button key={emoji} type="button" aria-label={`React ${emoji}`} disabled={pending} onClick={() => void chooseReaction(emoji)} className="flex size-9 items-center justify-center rounded-lg text-lg hover:bg-[#2b3944] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#6b95ed] disabled:opacity-60">
                  {emoji}
                </button>
              ))}
            </div>
          ) : null}
        </div>
      </div> : null}
      {reactionError ? <span role="alert" className="px-1 text-[10px] text-[#ff9b9b]">Reaction could not be saved.</span> : null}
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
      <div className={`flex items-center gap-3 px-1 text-[10px] text-[#81909b] ${isSent ? "justify-end" : "justify-start"}`}>
        <button type="button" onClick={onReply} className="hover:text-[#a9c1ff]">Reply</button>
        {canEdit ? <button type="button" onClick={onEdit} className="hover:text-[#a9c1ff]">Edit</button> : null}
        {canEdit ? <button type="button" onClick={() => void deleteForEveryone()} className="hover:text-[#ffaaaa]">Delete for everyone</button> : null}
        {(message.editCount ?? 0) > 0 ? (
          <button type="button" aria-expanded={historyOpen} onClick={() => setHistoryOpen((open) => !open)} className="hover:text-[#a9c1ff]">Edited</button>
        ) : null}
      </div>
      {historyOpen ? (
        <div className="max-w-[85%] space-y-2 rounded-xl border border-[#34424c] bg-[#18222a] p-3 text-xs sm:max-w-[70%] lg:max-w-[65%]">
          {message.editHistory?.map((edit, index) => <p key={`${edit.edited_at}-${index}`} className="border-b border-[#34424c] pb-2 last:border-0 last:pb-0"><span className="mb-1 block text-[10px] text-[#91a0ab]">Previous version · {new Date(edit.edited_at).toLocaleString()}</span>{edit.content}</p>)}
          {!message.isDeleted ? <p><span className="mb-1 block text-[10px] text-[#91a0ab]">Current version</span>{message.content}</p> : null}
        </div>
      ) : null}
    </li>
  );
}
