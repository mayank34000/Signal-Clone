"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { clearAccessToken, getAccessTokenSnapshot, subscribeToAccessToken, API_URL } from "@/lib/api-client";
import type { MessageResponse } from "@/lib/messenger-api";

export type ChatConnectionStatus = "connecting" | "connected" | "reconnecting" | "disconnected";

type ServerEvent =
  | { type: "message"; data: MessageResponse }
  | { type: "error"; detail?: string };

export function useChatSocket(
  conversationId: number | null,
  onMessage: (message: MessageResponse) => void,
  onReconnect: () => void,
) {
  const [status, setStatus] = useState<ChatConnectionStatus>("disconnected");
  const socketRef = useRef<WebSocket | null>(null);
  const callbacksRef = useRef({ onMessage, onReconnect });
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    callbacksRef.current = { onMessage, onReconnect };
  }, [onMessage, onReconnect]);

  useEffect(() => {
    const unsubscribe = subscribeToAccessToken(() => setRevision((current) => current + 1));
    return () => { unsubscribe(); };
  }, []);

  useEffect(() => {
    if (!conversationId) {
      return;
    }
    let stopped = false;
    let socket: WebSocket | null = null;
    let retryTimer: ReturnType<typeof setTimeout> | undefined;
    let attempts = 0;
    const token = getAccessTokenSnapshot();
    if (!token) {
      return;
    }

    const connect = () => {
      if (stopped) return;
      setStatus(attempts === 0 ? "connecting" : "reconnecting");
      const url = new URL(`/ws/chat/${conversationId}`, API_URL);
      url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
      socket = new WebSocket(url, ["signal-chat", `bearer.${token}`]);
      socketRef.current = socket;
      socket.onopen = () => {
        if (stopped) return socket?.close();
        const wasReconnect = attempts > 0;
        attempts = 0;
        setStatus("connected");
        if (wasReconnect) callbacksRef.current.onReconnect();
      };
      socket.onmessage = (event) => {
        try {
          const payload = JSON.parse(String(event.data)) as ServerEvent;
          if (payload.type === "message") callbacksRef.current.onMessage(payload.data);
        } catch {
          // Ignore malformed server events; the next history sync repairs state.
        }
      };
      socket.onerror = () => socket?.close();
      socket.onclose = (event) => {
        if (stopped) return;
        socketRef.current = null;
        if (event.code === 4401) {
          setStatus("disconnected");
          clearAccessToken();
          return;
        }
        if (event.code >= 4400 && event.code < 4500) {
          setStatus("disconnected");
          return;
        }
        attempts += 1;
        setStatus("reconnecting");
        retryTimer = setTimeout(connect, Math.min(1000 * 2 ** (attempts - 1), 30_000));
      };
    };
    connect();
    return () => {
      stopped = true;
      if (retryTimer) clearTimeout(retryTimer);
      socketRef.current = null;
      socket?.close(1000, "Conversation changed");
    };
  }, [conversationId, revision]);

  const sendMessage = useCallback((content: string, clientMessageId: string) => {
    const socket = socketRef.current;
    if (!socket || socket.readyState !== WebSocket.OPEN) return false;
    socket.send(JSON.stringify({ type: "message", content, client_message_id: clientMessageId }));
    return true;
  }, []);

  return { status: conversationId ? status : "disconnected", sendMessage };
}
