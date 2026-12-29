export interface LiveOptions {
  refresh: (signal: AbortSignal) => Promise<void>;
  onOffline?: (offline: boolean) => void;
}

// Only subscribe and read on reconnect. Never replay an approval, merge, or task.
export function openLiveSocket<T>(
  url: string,
  onPayload: (payload: T) => void,
  { refresh, onOffline }: LiveOptions,
) {
  let stopped = false;
  let socket: WebSocket | undefined;
  let retry: number | undefined;
  let delay = 1000;
  let controller: AbortController | undefined;
  let deadline: number | undefined;
  const initialRead = new AbortController();
  // Some proxies allow HTTP but not WebSockets. Still show an initial snapshot.
  const fallback = window.setTimeout(() => {
    if (!initialRead.signal.aborted) void refresh(initialRead.signal).catch(() => undefined);
  }, 1000);

  function stopInitialRead() {
    window.clearTimeout(fallback);
    initialRead.abort();
  }

  function disconnect() {
    window.clearTimeout(deadline);
    window.clearTimeout(retry);
    controller?.abort();
    const current = socket;
    socket = undefined;
    current?.close();
  }

  function reconnect() {
    disconnect();
    if (stopped) return;
    onOffline?.(true);
    retry = window.setTimeout(connect, delay);
    delay = Math.min(30000, delay * 2);
  }

  function connect() {
    if (stopped) return;
    disconnect();
    const { signal } = (controller = new AbortController());
    let ws: WebSocket;
    try {
      ws = new WebSocket(url);
    } catch {
      reconnect();
      return;
    }
    socket = ws;
    let synced = false;
    const pending: T[] = [];
    deadline = window.setTimeout(reconnect, 15000);
    ws.onclose = ws.onerror = () => {
      if (!signal.aborted) reconnect();
    };
    ws.onmessage = (event) => {
      if (signal.aborted) return;
      let data: T;
      try {
        data = JSON.parse(event.data);
      } catch {
        return;
      }
      if (synced) onPayload(data);
      else pending.push(data);
    };
    ws.onopen = async () => {
      if (signal.aborted) return;
      stopInitialRead();
      try {
        // Subscribe before reading so that changes during the read are not lost.
        await refresh(signal);
      } catch {
        if (!signal.aborted) reconnect();
        return;
      }
      if (signal.aborted) return;
      synced = true;
      window.clearTimeout(deadline);
      delay = 1000;
      for (const event of pending) onPayload(event);
      pending.length = 0;
      onOffline?.(false);
    };
  }

  window.addEventListener("online", connect);
  window.addEventListener("offline", reconnect);
  connect();
  return {
    close() {
      stopped = true;
      window.removeEventListener("online", connect);
      window.removeEventListener("offline", reconnect);
      stopInitialRead();
      disconnect();
    },
  };
}
