import type { Session, Graph } from "./types";
import type { SupabaseClient } from "@supabase/supabase-js";

const base = (import.meta.env.VITE_API_URL || "").replace(/\/$/, "");
const supabaseUrl = import.meta.env.VITE_SUPABASE_URL;
const publishable = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY;
export const usesAuth = Boolean(supabaseUrl && publishable);
let client: Promise<SupabaseClient> | undefined;
export function auth() {
  return (client ??= import("@supabase/supabase-js").then(({ createClient }) =>
    createClient(supabaseUrl, publishable),
  ));
}
function browserToken(key: string) {
  let token = localStorage.getItem(key);
  if (!token) {
    token = Array.from(crypto.getRandomValues(new Uint8Array(32)), (v) =>
      v.toString(16).padStart(2, "0"),
    ).join("");
    localStorage.setItem(key, token);
  }
  return token;
}
export function guestHeaders() {
  return { "X-Burrow-Guest": browserToken("burrow.guest.v1") };
}
async function headers(guest: boolean): Promise<Record<string, string>> {
  if (guest) return guestHeaders();
  if (usesAuth) {
    const { data } = await (await auth()).auth.getSession();
    return data.session
      ? { Authorization: "Bearer " + data.session.access_token }
      : {};
  }
  return { "X-Burrow-Local": browserToken("burrow.local.v1") };
}
export async function call<T>(
  path: string,
  options: RequestInit = {},
  guest = false,
): Promise<T> {
  const response = await fetch(base + "/api" + path, {
    ...options,
    headers: {
      ...(await headers(guest)),
      ...(options.body ? { "Content-Type": "application/json" } : {}),
      ...options.headers,
    },
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(
      typeof data.detail === "string"
        ? data.detail
        : "The request could not be completed.",
    );
  }
  return response.status === 204 ? (undefined as T) : response.json();
}
export async function research(
  path: string,
  body: object,
  stage: (message: string) => void,
  signal: AbortSignal,
  preview: ((g: Graph) => void) | undefined,
  guest = false,
): Promise<Session> {
  const { run_id, session_id } = await call<{
    run_id: string;
    session_id: string;
  }>(
    path,
    {
      method: "POST",
      body: JSON.stringify({ ...body, request_id: crypto.randomUUID() }),
    },
    guest,
  );
  const cancel = () => {
    void call("/runs/" + run_id, { method: "DELETE" }, guest).catch(() => {});
  };
  if (signal.aborted) {
    cancel();
    throw new Error("Research cancelled");
  }
  signal.addEventListener("abort", cancel, { once: true });
  let last = 0;
  try {
    for (let attempt = 0; attempt < 2; attempt++) {
      let response: Response;
      try {
        response = await fetch(base + "/api/runs/" + run_id + "/events", {
          headers: { ...(await headers(guest)), "Last-Event-ID": String(last) },
          signal,
        });
      } catch (err) {
        if (signal.aborted || attempt) throw err;
        continue;
      }
      if (response.status === 404)
        return await call<Session>("/sessions/" + session_id, {}, guest);
      if (!response.ok || !response.body)
        throw new Error("The research stream is unavailable.");
      const reader = response.body
        .pipeThrough(new TextDecoderStream())
        .getReader();
      let buffer = "";
      try {
        while (true) {
          let chunk;
          try {
            chunk = await reader.read();
          } catch (err) {
            if (signal.aborted || attempt) throw err;
            break;
          }
          if (chunk.done) break;
          buffer += chunk.value;
          let boundary;
          while ((boundary = buffer.indexOf("\n\n")) >= 0) {
            const lines = buffer.slice(0, boundary).split("\n");
            buffer = buffer.slice(boundary + 2);
            const value = (name: string) =>
              lines
                .find((l) => l.startsWith(name + ": "))
                ?.slice(name.length + 2);
            const event = value("event");
            if (!event) continue;
            last = Number(value("id"));
            const data = JSON.parse(value("data") || "{}");
            if (event === "progress") stage(data.stage);
            if (event === "graph") preview?.(data.graph);
            if (event === "error") throw new Error(data.message);
            if (event === "complete") return data.session;
          }
        }
      } finally {
        reader.releaseLock();
      }
    }
    throw new Error(
      guest
        ? "The stream disconnected. Please retry the run."
        : "The stream disconnected. Check your library for the saved session.",
    );
  } finally {
    signal.removeEventListener("abort", cancel);
  }
}
