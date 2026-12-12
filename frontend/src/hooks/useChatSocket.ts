"use client";

import { Realtime } from "ably";
import { useEffect, useRef, useState } from "react";

import { clearAccessToken, getAccessTokenSnapshot, subscribeToAccessToken, API_URL } from "@/lib/api-client";
import type { MessageResponse, RealtimeEvent } from "@/lib/messenger-api";

export type ChatConnectionStatus = "connecting" | "connected" | "reconnecting" | "disconnected";
type ChatEvent = RealtimeEvent | { type: "message"; data: MessageResponse };

export function useChatSocket(
  conversationId: number | null,
  conversationIds: number[],
  userId: string | null,
  onMessage: (message: MessageResponse) => void,
  onEvent: (event: ChatEvent) => void,
  onReconnect: () => void,
) {
  const [status, setStatus] = useState<ChatConnectionStatus>("disconnected");
  const callbacksRef = useRef({ onMessage, onEvent, onReconnect });
  const [revision, setRevision] = useState(0);
  const conversationIdsKey = [...new Set([...(conversationId ? [conversationId] : []), ...conversationIds])].sort((a, b) => a - b).join(",");

  useEffect(() => { callbacksRef.current = { onMessage, onEvent, onReconnect }; }, [onMessage, onEvent, onReconnect]);
  useEffect(() => {
    const unsubscribe = subscribeToAccessToken(() => setRevision((current) => current + 1));
    return () => { unsubscribe(); };
  }, []);

  useEffect(() => {
    if (process.env.NEXT_PUBLIC_REALTIME_PROVIDER === "ably" || !userId || !getAccessTokenSnapshot()) return;
    let stopped = false;
    let attempts = 0;
    let retryTimer: ReturnType<typeof setTimeout> | undefined;
    let socket: WebSocket | null = null;
    const connectInbox = () => {
      if (stopped) return;
      const token = getAccessTokenSnapshot();
      if (!token) return;
      const url = new URL("/ws/inbox", API_URL);
      url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
      socket = new WebSocket(url, ["signal-chat", `bearer.${token}`]);
      socket.onopen = () => {
        const reconnected = attempts > 0;
        attempts = 0;
        if (reconnected) callbacksRef.current.onReconnect();
      };
      socket.onmessage = (event) => {
        try {
          callbacksRef.current.onEvent(JSON.parse(String(event.data)) as RealtimeEvent);
        } catch { /* The unread-count API repairs missed or malformed events. */ }
      };
      socket.onerror = () => socket?.close();
      socket.onclose = (event) => {
        if (stopped) return;
        if (event.code === 4401) { clearAccessToken(); return; }
        if (event.code >= 4400 && event.code < 4500) return;
        attempts += 1;
        retryTimer = setTimeout(connectInbox, Math.min(1000 * 2 ** (attempts - 1), 30_000));
      };
    };
    connectInbox();
    return () => {
      stopped = true;
      if (retryTimer) clearTimeout(retryTimer);
      socket?.close(1000, "Inbox changed");
    };
  }, [revision, userId]);

  useEffect(() => {
    const isAbly = process.env.NEXT_PUBLIC_REALTIME_PROVIDER === "ably";
    if ((!conversationId && !isAbly) || (isAbly && !userId) || !getAccessTokenSnapshot()) return;
    let stopped = false;
    let attempts = 0;
    let retryTimer: ReturnType<typeof setTimeout> | undefined;
    let socket: WebSocket | null = null;
    let realtime: Realtime | null = null;

    const handleEvent = (event: ChatEvent) => {
      if (event.type === "message" || event.type === "message:new") callbacksRef.current.onMessage(event.data as MessageResponse);
      callbacksRef.current.onEvent(event);
    };

    if (isAbly) {
      realtime = new Realtime({
        authCallback: async (_params, callback) => {
          const jwt = getAccessTokenSnapshot();
          if (!jwt) { callback("Authentication required", ""); return; }
          try {
            const response = await fetch(`${API_URL}/api/realtime-token`, {
              headers: { Authorization: `Bearer ${jwt}`, Accept: "application/json" }, cache: "no-store",
            });
            if (!response.ok) throw new Error("Realtime authorization failed");
            const result = await response.json() as { token: string };
            callback(null, result.token);
          } catch { callback("Realtime authorization failed", ""); }
        },
      });
      const currentRealtime = realtime;
      const subscribedChannels = [
        ...(userId ? [realtime.channels.get(`user:${userId}:inbox`)] : []),
        ...conversationIdsKey.split(",").filter(Boolean).flatMap((id) => [
        realtime!.channels.get(`conversation:${id}`),
        realtime!.channels.get(`conversation:${id}:activity`),
        ]),
      ];
      for (const currentChannel of subscribedChannels) {
        currentChannel.subscribe((message) => {
          const name = message.name ?? "";
          if (name.startsWith("message:") || name.startsWith("typing:") || name.startsWith("conversation:")) {
            const event = { type: name as RealtimeEvent["type"], data: (message.data ?? {}) as Record<string, unknown> };
            if (name === "message:new") callbacksRef.current.onMessage(event.data as unknown as MessageResponse);
            callbacksRef.current.onEvent(event);
          }
        });
      }
      currentRealtime.connection.on((state) => {
        if (stopped) return;
        if (state.current === "connected") {
          const reconnected = attempts > 0;
          attempts = 0;
          setStatus("connected");
          if (reconnected) callbacksRef.current.onReconnect();
        } else if (["connecting", "disconnected", "suspended"].includes(state.current)) {
          if (state.current === "disconnected" || state.current === "suspended") attempts += 1;
          setStatus(attempts ? "reconnecting" : "connecting");
        } else if (state.current === "failed") setStatus("disconnected");
      });
      return () => {
        stopped = true;
        subscribedChannels.forEach((currentChannel) => currentChannel.unsubscribe());
        currentRealtime.close();
      };
    }

    const connect = () => {
      if (stopped) return;
      setStatus(attempts === 0 ? "connecting" : "reconnecting");
      const url = new URL(`/ws/chat/${conversationId}`, API_URL);
      url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
      const token = getAccessTokenSnapshot();
      if (!token) { setStatus("disconnected"); return; }
      socket = new WebSocket(url, ["signal-chat", `bearer.${token}`]);
      socket.onopen = () => {
        if (stopped) return socket?.close();
        const reconnected = attempts > 0;
        attempts = 0;
        setStatus("connected");
        if (reconnected) callbacksRef.current.onReconnect();
      };
      socket.onmessage = (event) => {
        try {
          const payload = JSON.parse(String(event.data)) as ChatEvent;
          handleEvent(payload);
        } catch { /* History resynchronization repairs malformed or missed events. */ }
      };
      socket.onerror = () => socket?.close();
      socket.onclose = (event) => {
        if (stopped) return;
        if (event.code === 4401) { setStatus("disconnected"); clearAccessToken(); return; }
        if (event.code >= 4400 && event.code < 4500) { setStatus("disconnected"); return; }
        attempts += 1;
        setStatus("reconnecting");
        retryTimer = setTimeout(connect, Math.min(1000 * 2 ** (attempts - 1), 30_000));
      };
    };
    connect();
    return () => { stopped = true; if (retryTimer) clearTimeout(retryTimer); socket?.close(1000, "Conversation changed"); };
  }, [conversationId, conversationIdsKey, revision, userId]);

  return { status: conversationId ? status : "disconnected" };
}
