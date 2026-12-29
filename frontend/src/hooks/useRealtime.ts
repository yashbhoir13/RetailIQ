import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';

export function useRealtime(enabled: boolean) {
  const [connected, setConnected] = useState(false);
  const [lastEvent, setLastEvent] = useState<string | null>(null);
  const queryClient = useQueryClient();

  useEffect(() => {
    if (!enabled) return;

    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const configured = import.meta.env.VITE_WS_URL;
    const wsUrl = configured || `${protocol}//${window.location.host}/ws/live`;

    let ws: WebSocket | null = null;
    let reconnectTimer: number | null = null;
    let active = true;

    const connect = () => {
      if (!active) return;
      try {
        ws = new WebSocket(wsUrl);
        ws.onopen = () => {
          if (active) setConnected(true);
        };
        ws.onmessage = (evt) => {
          try {
            const msg = JSON.parse(evt.data);
            if (msg.type && msg.type.startsWith('ingestion.')) {
              setLastEvent(new Date().toISOString());
              queryClient.invalidateQueries({ queryKey: ['overview'] });
              queryClient.invalidateQueries({ queryKey: ['sales'] });
              queryClient.invalidateQueries({ queryKey: ['inventory'] });
              queryClient.invalidateQueries({ queryKey: ['alerts'] });
              queryClient.invalidateQueries({ queryKey: ['integrations'] });
            }
          } catch {
            // ignore non-json frames
          }
        };
        ws.onclose = () => {
          if (active) {
            setConnected(false);
            reconnectTimer = window.setTimeout(connect, 4000);
          }
        };
        ws.onerror = () => {
          ws?.close();
        };
      } catch {
        setConnected(false);
      }
    };

    connect();

    return () => {
      active = false;
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      ws?.close();
    };
  }, [enabled, queryClient]);

  return { connected, lastEvent };
}
