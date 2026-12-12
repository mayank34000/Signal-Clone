"use client";

import { useEffect, useRef, useState } from "react";

type MessageComposerProps = {
  conversationName: string;
  onSendMessage: (content: string) => void;
  onTyping: (active: boolean) => void;
};

export function MessageComposer({
  conversationName,
  onSendMessage,
  onTyping,
}: MessageComposerProps) {
  const [message, setMessage] = useState("");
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

  function sendMessage() {
    if (!trimmedMessage) return;

    onSendMessage(trimmedMessage);
    setMessage("");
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
        sendMessage();
      }}
      className="shrink-0 border-t border-[#26323b] bg-[#121a20] px-4 py-3 sm:px-6"
    >
      <label htmlFor="message-composer" className="sr-only">
        Message {conversationName}
      </label>
      <div className="flex items-end gap-3">
        <textarea
          id="message-composer"
          value={message}
          onChange={(event) => updateTyping(event.target.value)}
          onKeyDown={(event) => {
            if (
              event.key === "Enter" &&
              !event.shiftKey &&
              !event.nativeEvent.isComposing
            ) {
              event.preventDefault();
              sendMessage();
            }
          }}
          rows={1}
          placeholder="Write a message"
          className="max-h-36 min-h-11 min-w-0 flex-1 resize-none overflow-y-auto rounded-2xl border border-[#34424c] bg-[#1c262e] px-4 py-2.5 text-sm leading-5 text-[#e7edf2] outline-none placeholder:text-[#8695a1] focus:border-[#5688ef] focus:ring-2 focus:ring-[#5688ef]/20"
        />
        <button
          type="submit"
          disabled={!trimmedMessage}
          aria-label="Send message"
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
      <p className="sr-only" aria-live="polite">
        Press Enter to send. Press Shift and Enter for a new line.
      </p>
    </form>
  );
}
