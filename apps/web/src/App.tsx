import { useEffect, useId, useRef, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import {
  ArrowRight,
  ArrowUpRight,
  BookOpen,
  Bookmark,
  Check,
  ChevronRight,
  CircleHelp,
  Compass,
  Copy,
  GitFork,
  Library,
  Link2,
  List,
  LoaderCircle,
  LockKeyhole,
  Network,
  Plus,
  Search,
  Share2,
  X,
} from "lucide-react";
import { auth, call, guestHeaders, research, usesAuth } from "./api";
import { KnowledgeMap, ConceptList } from "./Map";
import { Inspector } from "./Inspector";
import type { Entry, Graph, Session } from "./types";
import example from "./example.json";

type Panel = "new" | "library" | "share" | "help" | "account" | "save" | null;
const sample: Graph = example;
const remembered = "burrow.last.v1";
const lastGuest = "burrow.last-guest.v1";
const pendingSave = "burrow.pending-save.v1";
const shareMatch = location.hash.match(
  /^#share\/([0-9a-f-]{36})\/([\w-]{32,64})$/,
);
const demo =
  import.meta.env.VITE_PUBLIC_DEMO === "1" || location.pathname === "/demo";
const readonly = !demo && Boolean(shareMatch);

function saveMap(id: string) {
  return call<Session>("/sessions/" + id + "/save", {
    method: "POST",
    headers: guestHeaders(),
  });
}

function Dialog({
  title,
  children,
  close,
}: {
  title: string;
  children: ReactNode;
  close: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    const el = ref.current;
    el?.showModal();
    return () => el?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      className="dialog"
      aria-labelledby={id}
      onCancel={close}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
    >
      <div className="dialog-body">
        <div className="dialog-heading">
          <h2 id={id}>{title}</h2>
          <button aria-label="Close dialog" onClick={close}>
            <X size={20} />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}
export default function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [guestMap, setGuestMap] = useState(false);
  const [partial, setPartial] = useState<Graph | null>(null);
  const [selection, setSelection] = useState("webb");
  const [panel, setPanel] = useState<Panel>(null);
  const [view, setView] = useState<"map" | "list">("map");
  const [topic, setTopic] = useState("");
  const [entries, setEntries] = useState<Entry[]>([]);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [link, setLink] = useState("");
  const [copied, setCopied] = useState(false);
  const [user, setUser] = useState("");
  const [email, setEmail] = useState("");
  const [notice, setNotice] = useState("");
  const [sharedReady, setSharedReady] = useState(!readonly);
  const [libraryLoading, setLibraryLoading] = useState(false);
  const [sendingLink, setSendingLink] = useState(false);
  const [saving, setSaving] = useState(false);
  const controller = useRef<AbortController | null>(null);
  const active = useRef(false);
  const [demoGraph, setDemoGraph] = useState<Graph>(sample);
  const graph = demo ? demoGraph : partial || session?.graph || sample;
  const node = graph.nodes.find((n) => n.id === selection) || graph.nodes[0];
  const sourceCount = new Set(Object.values(graph.sources).map((p) => p.url))
    .size;

  function adopt(s: Session, focus?: string, guest = false) {
    setSession(s);
    setGuestMap(guest);
    setSelection(focus || s.graph.nodes[0].id);
    setPartial(null);
    if (readonly) return;
    if (guest) {
      localStorage.setItem(lastGuest, s.id);
    } else {
      localStorage.removeItem(lastGuest);
      localStorage.removeItem(pendingSave);
      localStorage.setItem(remembered, s.id);
    }
  }
  useEffect(() => {
    let mounted = true;
    let unsubscribe = () => {};
    async function init() {
      if (demo) return;
      if (shareMatch) {
        const s = await call<Session>("/shared/" + shareMatch[1], {
          headers: { Authorization: "Share " + shareMatch[2] },
        });
        if (mounted) {
          adopt(s);
          setSharedReady(true);
        }
        return;
      }
      if (usesAuth) {
        const a = (await auth()).auth;
        if (!mounted) return;
        const { data } = a.onAuthStateChange((_, s) => {
          if (mounted) setUser(s?.user.email || "");
        });
        unsubscribe = () => data.subscription.unsubscribe();
        const { data: current } = await a.getSession();
        const guestId = localStorage.getItem(lastGuest);
        const signedInEmail = current.session?.user.email?.toLowerCase();
        if (guestId) {
          const shouldSave =
            signedInEmail &&
            localStorage.getItem(pendingSave) === guestId + ":" + signedInEmail;
          if (shouldSave) {
            try {
              const saved = await saveMap(guestId);
              if (mounted && !active.current) {
                adopt(saved);
                setNotice("Map saved to your library.");
              }
              return;
            } catch (err) {
              if (mounted) setError((err as Error).message);
            }
          }
          const temporary = await call<Session>(
            "/sessions/" + guestId,
            {},
            true,
          );
          if (mounted && !active.current) adopt(temporary, undefined, true);
          return;
        }
        if (!current.session) return;
      }
      const id = localStorage.getItem(remembered);
      if (id) {
        const s = await call<Session>("/sessions/" + id);
        if (mounted && !active.current) adopt(s);
      }
    }
    init().catch((err) => {
      if (mounted) setError(err.message);
    });
    return () => {
      mounted = false;
      unsubscribe();
    };
  }, []);

  function openPanel(p: Panel) {
    setError("");
    setNotice("");
    setCopied(false);
    setPanel(p);
    if (p === "library" && (!usesAuth || user)) {
      setLibraryLoading(true);
      call<Entry[]>("/sessions")
        .then(setEntries)
        .catch((e) => setError(e.message))
        .finally(() => setLibraryLoading(false));
    }
  }
  async function work(fn: (signal: AbortSignal) => Promise<void>) {
    if (active.current) return;
    active.current = true;
    setError("");
    setBusy("Preparing research");
    const c = new AbortController();
    controller.current = c;
    try {
      await fn(c.signal);
    } catch (e) {
      setError(
        c.signal.aborted
          ? "Research cancelled"
          : e instanceof Error
            ? e.message
            : "Request failed",
      );
    } finally {
      active.current = false;
      setBusy("");
      setPartial(null);
      controller.current = null;
    }
  }
  function start(value: string) {
    if (value.trim().length < 2) return;
    const guest = usesAuth && !user;
    setPanel(null);
    setView("map");
    setTopic("");
    void work(async (signal) =>
      adopt(
        await research(
          "/runs",
          { topic: value.trim() },
          setBusy,
          signal,
          setPartial,
          guest,
        ),
        undefined,
        guest,
      ),
    );
  }
  async function ensureSession(signal: AbortSignal, guest = false) {
    if (session) return session;
    const s = await research(
      "/runs",
      { topic: sample.title },
      setBusy,
      signal,
      setPartial,
      guest,
    );
    adopt(s, selection, guest);
    return s;
  }
  function expand() {
    if (demo) {
      void import("./field-guide.json").then(({ default: all }) => {
        const visible = new Set(graph.nodes.map((n) => n.id));
        for (const edge of all.edges) {
          if (node.id === "webb" || edge.source === node.id)
            visible.add(edge.target);
        }
        const expanded = new Set(
          graph.nodes.filter((n) => n.expanded).map((n) => n.id),
        );
        expanded.add(node.id);
        const nodes = all.nodes
          .filter((n) => visible.has(n.id))
          .map((n) => ({ ...n, expanded: expanded.has(n.id) }));
        const cited = new Set(nodes.flatMap((n) => n.citations));
        setDemoGraph({
          ...all,
          nodes,
          edges: all.edges.filter(
            (e) => visible.has(e.source) && visible.has(e.target),
          ),
          sources: Object.fromEntries(
            Object.entries(all.sources).filter(([id]) => cited.has(id)),
          ),
        });
        setNotice(
          nodes.length > graph.nodes.length
            ? "Added related concepts from the field collection."
            : "All available connections for this concept are on the map.",
        );
      });
      return;
    }
    const guest = guestMap || (usesAuth && !user);
    void work(async (signal) => {
      const s = await ensureSession(signal, guest);
      const result = await research(
        "/sessions/" + s.id + "/expand",
        { node_id: node.id },
        setBusy,
        signal,
        setPartial,
        guest,
      );
      adopt(result, node.id, guest);
      const added = result.graph.nodes.length - s.graph.nodes.length;
      setNotice(
        added
          ? added + " concepts added to the map."
          : "All available connections for this concept are on the map.",
      );
    });
  }
  function share() {
    openPanel("share");
    setLink(
      session?.share_key
        ? location.origin +
            location.pathname +
            "#share/" +
            session.id +
            "/" +
            session.share_key
        : "",
    );
  }
  function updateShare(enabled: boolean) {
    void work(async (signal) => {
      const s = await ensureSession(signal);
      const result = await call<Session>("/sessions/" + s.id + "/share", {
        method: "POST",
        body: JSON.stringify({ enabled }),
      });
      adopt(result, node.id);
      setLink(
        enabled
          ? location.origin +
              location.pathname +
              "#share/" +
              s.id +
              "/" +
              result.share_key
          : "",
      );
    });
  }
  async function signIn(e: FormEvent) {
    e.preventDefault();
    if (sendingLink) return;
    setError("");
    setNotice("");
    setSendingLink(true);
    const forMap = panel === "save" && guestMap ? session : null;
    const address = email.trim().toLowerCase();
    try {
      const { error } = await (
        await auth()
      ).auth.signInWithOtp({
        email: address,
        options: { emailRedirectTo: location.origin },
      });
      if (error) throw error;
      if (forMap) localStorage.setItem(pendingSave, forMap.id + ":" + address);
      setNotice(
        forMap
          ? "Open the link in this browser to save your map."
          : "Check your email for your sign-in link.",
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSendingLink(false);
    }
  }
  async function saveGuestMap() {
    if (!session || !guestMap || saving) return;
    if (!user) {
      openPanel("save");
      return;
    }
    setError("");
    setNotice("");
    setSaving(true);
    try {
      adopt(await saveMap(session.id), selection);
      setPanel(null);
      setNotice("Map saved to your library.");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  }
  const alert = error ? (
    <div className="message error" role="alert">
      {error}
      <button onClick={() => setError("")} aria-label="Dismiss error">
        <X size={14} />
      </button>
    </div>
  ) : null;
  return (
    <div className="app-shell">
      <header className="topbar">
        <a
          className="brand"
          href={demo ? "/demo" : "/"}
          aria-label="Burrow home"
        >
          BURROW
        </a>
        {!readonly && !demo && (
          <nav aria-label="Workspace">
            <button
              aria-label="Library"
              disabled={!!busy || saving}
              onClick={() => openPanel("library")}
            >
              <Library />
              <span>Library</span>
            </button>
          </nav>
        )}
        <div className="top-actions">
          {demo && (
            <button
              className="share-button"
              onClick={() => {
                setDemoGraph(sample);
                setSelection("webb");
                setNotice("");
              }}
            >
              Reset map
            </button>
          )}
          {usesAuth && !readonly && !demo && (
            <button onClick={() => openPanel("account")}>
              {user ? "Account" : "Sign in"}
            </button>
          )}
          <button
            className="help"
            aria-label="Workspace help"
            onClick={() => openPanel("help")}
          >
            <CircleHelp size={19} />
          </button>
          {!readonly && !demo && (
            <button
              className="dark new"
              disabled={!!busy || saving}
              onClick={() => openPanel("new")}
            >
              <Plus size={17} />
              New research
            </button>
          )}
        </div>
      </header>
      {(!readonly || sharedReady) && (
        <>
          <main className="workspace">
            <div className="workspace-heading">
              <div>
                {(demo || readonly) && (
                  <div className="crumb">{demo ? "Demo" : "Shared map"}</div>
                )}
                <h1>{graph.title}</h1>
                <div className="metadata">
                  <span>
                    <Network size={14} />
                    {graph.nodes.length} concepts
                  </span>
                  <i />
                  <span>
                    <BookOpen size={14} />
                    {sourceCount} sources
                  </span>
                  <i />
                  <span>
                    {readonly
                      ? "Shared view"
                      : guestMap
                        ? "Unsaved map"
                        : session
                          ? session.share_key
                            ? "Link sharing on"
                            : "Saved to library"
                          : "Curated example"}
                  </span>
                </div>
              </div>
              {!readonly && !demo && guestMap && (
                <button
                  className="dark save-button"
                  disabled={!!busy || saving}
                  onClick={saveGuestMap}
                >
                  <Bookmark size={16} />
                  {saving ? "Saving…" : user ? "Save map" : "Sign in to save"}
                </button>
              )}
              {!readonly && !demo && !guestMap && (!usesAuth || user) && (
                <button
                  className="share-button"
                  disabled={!!busy}
                  onClick={share}
                >
                  <Share2 size={15} />
                  Share map
                </button>
              )}
            </div>
            {!panel && alert}
            {!panel && notice && (
              <div className="message" role="status">
                {notice}
                <button
                  aria-label="Dismiss notice"
                  onClick={() => setNotice("")}
                >
                  <X size={14} />
                </button>
              </div>
            )}
            <section className="research-grid" aria-label="Research workspace">
              <div className="canvas-section">
                <div className="canvas-toolbar">
                  <div className="canvas-heading">
                    <Network size={17} />
                    Knowledge map
                  </div>
                  <div className="view-switch">
                    <button
                      aria-pressed={view === "map"}
                      onClick={() => setView("map")}
                    >
                      <GitFork size={14} />
                      Map
                    </button>
                    <button
                      aria-pressed={view === "list"}
                      onClick={() => setView("list")}
                    >
                      <List size={14} />
                      List
                    </button>
                  </div>
                </div>
                <div className="canvas">
                  {view === "map" ? (
                    <KnowledgeMap
                      graph={graph}
                      selected={node.id}
                      select={setSelection}
                    />
                  ) : (
                    <ConceptList
                      graph={graph}
                      selected={node.id}
                      select={setSelection}
                    />
                  )}
                </div>
                <div className="canvas-footer">
                  {busy ? (
                    <span role="status">
                      <LoaderCircle className="spin" size={13} />
                      {busy}
                    </span>
                  ) : (
                    <span>
                      <Compass size={13} />
                      {view === "map"
                        ? "Drag to pan · Scroll to zoom"
                        : "Select a concept to read its field notes"}
                    </span>
                  )}
                  {busy ? (
                    <button onClick={() => controller.current?.abort()}>
                      Cancel
                    </button>
                  ) : (
                    <span>{graph.mode}</span>
                  )}
                </div>
              </div>
              <Inspector
                key={node.id}
                graph={graph}
                node={node}
                select={setSelection}
                expand={expand}
                pending={!!busy || saving}
                readOnly={readonly}
              />
            </section>
          </main>
        </>
      )}
      {readonly && !sharedReady && (
        <main className="workspace">
          <h1>Shared research</h1>
          {alert || "Opening shared map…"}
        </main>
      )}
      {panel && (
        <Dialog
          title={
            {
              new: "New research",
              library: "Research library",
              share: "Share this map",
              help: "Explore the workspace",
              account: "Your account",
              save: "Save this map",
            }[panel]
          }
          close={() => setPanel(null)}
        >
          {panel === "new" && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                start(topic);
              }}
            >
              <label htmlFor="topic">Topic or research question</label>
              <div className="input-wrap">
                <Search size={18} />
                <input
                  id="topic"
                  autoFocus
                  value={topic}
                  maxLength={240}
                  minLength={2}
                  required
                  onChange={(e) => setTopic(e.target.value)}
                  placeholder="How does quantum computing work?"
                />
              </div>
              <button
                className="dark modal-primary"
                disabled={topic.trim().length < 2}
              >
                Research topic
                <ArrowRight size={16} />
              </button>
              <p className="suggest-label">Try a topic</p>
              <div className="suggestions">
                {[
                  "The Webb observatory",
                  "Quantum computing",
                  "Plate tectonics",
                ].map((t) => (
                  <button type="button" key={t} onClick={() => start(t)}>
                    {t}
                    <ArrowUpRight size={14} />
                  </button>
                ))}
              </div>
            </form>
          )}
          {panel === "library" && (
            <div className="history">
              {usesAuth && !user ? (
                <>
                  <p>Sign in to view your saved research.</p>
                  <button onClick={() => openPanel("account")}>Sign in</button>
                </>
              ) : libraryLoading ? (
                <p>Loading sessions…</p>
              ) : entries.length ? (
                entries.map((s) => (
                  <button
                    key={s.id}
                    onClick={() => {
                      call<Session>("/sessions/" + s.id)
                        .then((r) => {
                          adopt(r);
                          setPanel(null);
                          setNotice("");
                        })
                        .catch((e) => setError(e.message));
                    }}
                  >
                    <BookOpen size={18} />
                    <span>
                      {s.title}
                      <small>
                        {s.count} concepts ·{" "}
                        {new Date(s.updated).toLocaleDateString()}
                      </small>
                    </span>
                    <ChevronRight size={16} />
                  </button>
                ))
              ) : (
                <p>
                  Your completed research sessions appear here. Start a topic or
                  expand the example to save your first map.
                </p>
              )}
            </div>
          )}
          {panel === "share" && (
            <>
              <p>
                {link
                  ? "Anyone with this link can read the map and its sources."
                  : "This map is private. Create a read-only link to share its concepts and sources."}
              </p>
              {link ? (
                <>
                  <label htmlFor="sharelink">Read-only link</label>
                  <input
                    id="sharelink"
                    readOnly
                    value={link}
                    onFocus={(e) => e.target.select()}
                  />
                  <div className="dialog-actions">
                    <button
                      onClick={() => updateShare(false)}
                      disabled={!!busy}
                    >
                      Revoke link
                    </button>
                    <button
                      className="dark"
                      onClick={() =>
                        navigator.clipboard
                          .writeText(link)
                          .then(() => setCopied(true))
                          .catch(() =>
                            setNotice("Select and copy the link above."),
                          )
                      }
                    >
                      {copied ? <Check size={16} /> : <Copy size={16} />}{" "}
                      {copied ? "Copied" : "Copy link"}
                    </button>
                  </div>
                </>
              ) : (
                <button
                  className="dark modal-primary"
                  disabled={!!busy}
                  onClick={() => updateShare(true)}
                >
                  <Link2 size={16} />
                  Create link
                </button>
              )}
              {location.hostname === "127.0.0.1" ||
              location.hostname === "localhost" ? (
                <small className="local-note">
                  Local links open on this computer.
                </small>
              ) : null}
            </>
          )}
          {panel === "help" && demo && (
            <p>
              Explore the NASA field collection. Select a concept, open its
              evidence, or expand a branch. The full local workspace also
              supports live research, private sessions, and sharing.
            </p>
          )}
          {panel === "help" && !demo && (
            <>
              <p>
                Select a concept on the map or in the list. Open{" "}
                <strong>Evidence</strong> to read the supporting passage and
                visit its source.
              </p>
              <p>
                <strong>Expand concept</strong> adds related research to the
                same map.{" "}
                {usesAuth
                  ? "Sign in to keep your research in your library."
                  : "Completed maps are saved in your library."}
              </p>
              <p>
                The Webb example uses a curated NASA collection. New topics use
                the source provider configured on the server.
              </p>
            </>
          )}
          {panel === "save" && (
            <p>
              {user
                ? "Keep this map and its sources in your library."
                : "Sign in to keep this map and its sources. You can keep exploring as a guest."}
            </p>
          )}
          {panel === "save" && user && (
            <button
              className="dark modal-primary"
              disabled={saving}
              onClick={saveGuestMap}
            >
              {saving ? "Saving…" : "Save map"}
            </button>
          )}
          {panel === "account" &&
            (user ? (
              <>
                <p>Signed in as {user}</p>
                <button
                  onClick={async () => {
                    await (await auth()).auth.signOut();
                    localStorage.removeItem(remembered);
                    if (!guestMap) setSession(null);
                    setPanel(null);
                  }}
                >
                  Sign out
                </button>
              </>
            ) : null)}
          {(panel === "save" || panel === "account") && !user && (
            <form onSubmit={signIn}>
              <label htmlFor="email">Email address</label>
              <input
                type="email"
                id="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
              <button className="dark modal-primary" disabled={sendingLink}>
                <LockKeyhole size={16} />
                {sendingLink ? "Sending…" : "Email sign-in link"}
              </button>
            </form>
          )}
          {alert}
          {notice && <p role="status">{notice}</p>}
        </Dialog>
      )}
    </div>
  );
}
