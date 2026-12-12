"use client";

import { useEffect, useRef, useState } from "react";
import type { MessageReplyPreview } from "@/lib/messenger-api";

export type ReplyTarget = MessageReplyPreview;
export type EditTarget = { id: string; content: string };

type MessageComposerProps = {
  conversationName: string;
  onSendMessage: (content: string, replyToMessageId?: string | null) => void;
  onTyping: (active: boolean) => void;
  replyTarget: ReplyTarget | null;
  editTarget: EditTarget | null;
  onCancelReply: () => void;
  onCancelEdit: () => void;
  onSaveEdit: (messageId: string, content: string) => Promise<void>;
};

export function MessageComposer({
  conversationName,
  onSendMessage,
  onTyping,
  replyTarget,
  editTarget,
  onCancelReply,
  onCancelEdit,
  onSaveEdit,
}: MessageComposerProps) {
  const [message, setMessage] = useState(editTarget?.content ?? "");
  const [isSaving, setIsSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const stopTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const typingRef = useRef(false);
  const trimmedMessage = message.trim();

  function updateTyping(value: string) {
    setMessage(value);
    const active = Boolean(value.trim());
    if (active && !typingRef.current) { typingRef.current = true; onTyping(true); }
    if (stopTimer.current) clearTimeout(stopTimer.current);
    if (active) stopTimer.current = setTimeout(() => { typingRef.current = false; onTyping(false); }, 1400);
    else if (typingRef.current) { typingRef.current = false; onTyping(false); }
  }

  async function sendMessage() {
    if (!trimmedMessage) return;

    if (editTarget) {
      setIsSaving(true);
      setSaveError(null);
      try {
        await onSaveEdit(editTarget.id, trimmedMessage);
        setMessage("");
        onCancelEdit();
      } catch (error) {
        setSaveError(error instanceof Error ? error.message : "Unable to save this edit.");
      } finally {
        setIsSaving(false);
      }
      return;
    }

    onSendMessage(trimmedMessage, replyTarget?.message_id ?? null);
    setMessage("");
    onCancelReply();
    if (typingRef.current) { typingRef.current = false; onTyping(false); }
    if (stopTimer.current) clearTimeout(stopTimer.current);
  }

  useEffect(() => () => {
    if (stopTimer.current) clearTimeout(stopTimer.current);
    if (typingRef.current) onTyping(false);
  }, [onTyping]);

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void sendMessage();
      }}
      className="shrink-0 border-t border-[#26323b] bg-[#121a20] px-4 py-3 sm:px-6"
    >
      {editTarget ? (
        <div className="mb-2 flex items-center justify-between rounded-xl border border-[#34424c] bg-[#18222a] px-3 py-2 text-xs">
          <span>Editing message</span>
          <button type="button" onClick={() => { setMessage(""); onCancelEdit(); }} className="rounded px-2 py-1 hover:bg-[#263543]">Cancel</button>
        </div>
      ) : replyTarget ? (
        <div className="mb-2 flex items-center justify-between rounded-xl border border-[#34424c] bg-[#18222a] px-3 py-2 text-xs">
          <div className="min-w-0 border-l-2 border-[#6b95ed] pl-2">
            <p className="font-semibold">Replying to {replyTarget.sender_name}</p>
            <p className="truncate text-[#9caab4]">{replyTarget.deleted ? "Message deleted" : replyTarget.content}</p>
          </div>
          <button type="button" onClick={onCancelReply} aria-label="Cancel reply" className="rounded px-2 py-1 hover:bg-[#263543]">✕</button>
        </div>
      ) : null}
      <label htmlFor="message-composer" className="sr-only">
        Message {conversationName}
      </label>
      <div className="flex items-end gap-3">
        <textarea
          id="message-composer"
          value={message}
          disabled={isSaving}
          onChange={(event) => updateTyping(event.target.value)}
          onKeyDown={(event) => {
            if (
              event.key === "Enter" &&
              !event.shiftKey &&
              !event.nativeEvent.isComposing
            ) {
              event.preventDefault();
              void sendMessage();
            }
          }}
          rows={1}
          placeholder={editTarget ? "Edit your message" : "Write a message"}
          className="max-h-36 min-h-11 min-w-0 flex-1 resize-none overflow-y-auto rounded-2xl border border-[#34424c] bg-[#1c262e] px-4 py-2.5 text-sm leading-5 text-[#e7edf2] outline-none placeholder:text-[#8695a1] focus:border-[#5688ef] focus:ring-2 focus:ring-[#5688ef]/20"
        />
        <button
          type="submit"
          disabled={!trimmedMessage || isSaving}
          aria-label={editTarget ? "Save message edit" : "Send message"}
          className="flex size-11 shrink-0 items-center justify-center rounded-full bg-[#3a76f0] text-white transition-colors hover:bg-[#4b84f5] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#8db1ff] focus-visible:ring-offset-2 focus-visible:ring-offset-[#121a20] disabled:cursor-not-allowed disabled:bg-[#34424c] disabled:text-[#82909a]"
        >
          <svg aria-hidden="true" className="size-5" viewBox="0 0 24 24" fill="none">
            <path
              d="M4 12 20 4l-5 16-3-7-8-1Z"
              stroke="currentColor"
              strokeWidth="1.7"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
            <path
              d="m12 13 4-4"
              stroke="currentColor"
              strokeWidth="1.7"
              strokeLinecap="round"
            />
          </svg>
        </button>
      </div>
      {saveError ? <p role="alert" className="mt-2 text-xs text-[#ff9b9b]">{saveError}</p> : null}
      <p className="sr-only" aria-live="polite">
        Press Enter to send. Press Shift and Enter for a new line.
      </p>
    </form>
  );
}
