import { useEffect, useId, useRef, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import {
  ArrowRight,
  ArrowUpRight,
  BookOpen,
  Check,
  ChevronRight,
  CircleHelp,
  Compass,
  Copy,
  FolderOpen,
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
import { auth, call, research, usesAuth } from "./api";
import { KnowledgeMap, ConceptList } from "./Map";
import { Inspector } from "./Inspector";
import type { Entry, Graph, Session } from "./types";
import example from "./example.json";

type Panel = "new" | "library" | "share" | "help" | "account" | null;
const sample: Graph = example;
const remembered = "burrow.last.v1";
const shareMatch = location.hash.match(
  /^#share\/([0-9a-f-]{36})\/([\w-]{32,64})$/,
);
const demo =
  import.meta.env.VITE_PUBLIC_DEMO === "1" || location.pathname === "/demo";
const readonly = !demo && Boolean(shareMatch);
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
  const controller = useRef<AbortController | null>(null);
  const active = useRef(false);
  const [demoGraph, setDemoGraph] = useState<Graph>(sample);
  const graph = demo ? demoGraph : partial || session?.graph || sample;
  const node = graph.nodes.find((n) => n.id === selection) || graph.nodes[0];
  const sourceCount = new Set(Object.values(graph.sources).map((p) => p.url))
    .size;

  function adopt(s: Session, focus?: string) {
    setSession(s);
    setSelection(focus || s.graph.nodes[0].id);
    setPartial(null);
    if (!readonly) localStorage.setItem(remembered, s.id);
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
      }
      const id = localStorage.getItem(remembered);
      if (id) {
        const s = await call<Session>("/sessions/" + id);
        if (mounted) adopt(s);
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
    if (p === "library") {
      setLibraryLoading(true);
      call<Entry[]>("/sessions")
        .then(setEntries)
        .catch((e) => setError(e.message))
        .finally(() => setLibraryLoading(false));
    }
  }
  function allowResearch() {
    if (usesAuth && !user) {
      openPanel("account");
      return false;
    }
    return true;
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
    if (!allowResearch() || value.trim().length < 2) return;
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
        ),
      ),
    );
  }
  async function ensureSession(signal: AbortSignal) {
    if (session) return session;
    const s = await research(
      "/runs",
      { topic: sample.title },
      setBusy,
      signal,
      setPartial,
    );
    adopt(s, selection);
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
    if (!allowResearch()) return;
    void work(async (signal) => {
      const s = await ensureSession(signal);
      const result = await research(
        "/sessions/" + s.id + "/expand",
        { node_id: node.id },
        setBusy,
        signal,
        setPartial,
      );
      adopt(result, node.id);
      const added = result.graph.nodes.length - s.graph.nodes.length;
      setNotice(
        added
          ? added + " concepts added to the map."
          : "All available connections for this concept are on the map.",
      );
    });
  }
  function share() {
    if (!allowResearch()) return;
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
    try {
      const { error } = await (
        await auth()
      ).auth.signInWithOtp({
        email,
        options: { emailRedirectTo: location.origin },
      });
      if (error) throw error;
      setNotice("Check your email for your sign-in link.");
    } catch (e) {
      setError((e as Error).message);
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
        <a className="brand" href="/" aria-label="Burrow home">
          <img src="/burrow.svg" alt="" />
          Burrow
        </a>
        <span className="brand-line" />
        <nav aria-label="Workspace">
          <button className="nav-active" onClick={() => setPanel(null)}>
            <Compass />
            Workspace
          </button>
          {!readonly && !demo && (
            <button disabled={!!busy} onClick={() => openPanel("library")}>
              <Library />
              Library
            </button>
          )}
        </nav>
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
              disabled={!!busy}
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
                <div className="crumb">
                  <FolderOpen size={14} />
                  {demo
                    ? "Public demo"
                    : readonly
                      ? "Shared library"
                      : "Workspace"}
                  <ChevronRight size={12} />
                  {session ? "Research session" : "Field collection"}
                </div>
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
                  <span className="privacy">
                    <span className="status-dot" />
                    {readonly
                      ? "Shared view"
                      : session
                        ? session.share_key
                          ? "Link sharing on"
                          : "Saved to library"
                        : "Curated example"}
                  </span>
                </div>
              </div>
              {!readonly && !demo && (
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
                pending={!!busy}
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
              {libraryLoading ? (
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
                same map. Completed maps are saved in your library.
              </p>
              <p>
                The Webb example uses a curated NASA collection. New topics use
                the source provider configured on the server.
              </p>
            </>
          )}
          {panel === "account" &&
            (user ? (
              <>
                <p>Signed in as {user}</p>
                <button
                  onClick={async () => {
                    await (await auth()).auth.signOut();
                    localStorage.removeItem(remembered);
                    setSession(null);
                    setPanel(null);
                  }}
                >
                  Sign out
                </button>
              </>
            ) : (
              <form onSubmit={signIn}>
                <label htmlFor="email">Email address</label>
                <input
                  type="email"
                  id="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
                <button className="dark modal-primary">
                  <LockKeyhole size={16} />
                  Email sign-in link
                </button>
              </form>
            ))}
          {alert}
          {notice && <p role="status">{notice}</p>}
        </Dialog>
      )}
    </div>
  );
}
