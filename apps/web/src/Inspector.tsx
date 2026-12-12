import {
  ArrowDownRight,
  ArrowUpRight,
  BookOpen,
  GitFork,
  Network,
  Quote,
} from "lucide-react";
import { useState } from "react";
import type { Concept, Graph, Passage } from "./types";
import { ConceptIcon } from "./Map";

function Evidence({ p }: { p: Passage }) {
  return (
    <article className="evidence">
      <div className="source-publisher">
        <BookOpen size={14} />
        {p.publisher}
      </div>
      <a href={p.url} target="_blank" rel="noreferrer">
        {p.title}
        <ArrowUpRight size={15} />
      </a>
      <blockquote>
        <Quote size={13} />
        {p.quote}
      </blockquote>
      {p.publisher === "Wikipedia" && (
        <small>
          Wikipedia contributors ·{" "}
          <a
            href="https://creativecommons.org/licenses/by-sa/4.0/"
            target="_blank"
            rel="noreferrer"
          >
            CC BY-SA
          </a>
        </small>
      )}
    </article>
  );
}
export function Inspector({
  graph,
  node,
  select,
  expand,
  pending,
  readOnly,
}: {
  graph: Graph;
  node: Concept;
  select: (id: string) => void;
  expand: () => void;
  pending: boolean;
  readOnly: boolean;
}) {
  const [tab, setTab] = useState<"notes" | "evidence">("notes");
  const sources = node.citations.map((id) => graph.sources[id]);
  const connections = graph.edges.filter(
    (e) => e.target === node.id || e.source === node.id,
  );
  const canExpand =
    !readOnly && !node.expanded && node.depth < 3 && graph.nodes.length < 40;
  return (
    <aside className="inspector" aria-label="Concept inspector">
      <div className="inspector-bar">
        <BookOpen size={16} />
        <span>Field notes</span>
      </div>
      <div className="inspector-scroll">
        <div className="node-meta">
          <span className="small-glyph">
            <ConceptIcon id={node.id} size={15} />
          </span>
          {node.category} · {node.method}
        </div>
        <h2>{node.label}</h2>
        <div className="note-tabs">
          <button
            aria-pressed={tab === "notes"}
            onClick={() => setTab("notes")}
          >
            Overview
          </button>
          <button
            aria-pressed={tab === "evidence"}
            onClick={() => setTab("evidence")}
          >
            Evidence <span>{sources.length}</span>
          </button>
        </div>
        {tab === "notes" ? (
          <>
            <p className="explanation">{node.explanation}</p>
            {["webb", "cliffs", "nircam"].includes(node.id) &&
              graph.mode === "Field collection" && (
                <figure>
                  <img
                    src="/cosmic-cliffs.jpg"
                    alt="NIRCam view of the glowing Cosmic Cliffs and star field in the Carina Nebula"
                  />
                  <figcaption>
                    NASA / ESA / CSA / STScI · Cosmic Cliffs{" "}
                    <a
                      aria-label="Image credit and source"
                      href="https://images.nasa.gov/details/carina_nebula"
                      target="_blank"
                      rel="noreferrer"
                    >
                      <ArrowUpRight size={13} />
                    </a>
                  </figcaption>
                </figure>
              )}
            {connections.length > 0 && (
              <section className="relations">
                <h3>
                  <Network size={15} />
                  Connections
                </h3>
                {connections.map((e) => {
                  const other = graph.nodes.find(
                    (n) =>
                      n.id === (e.source === node.id ? e.target : e.source),
                  )!;
                  return (
                    <button
                      key={e.source + e.target}
                      onClick={() => select(other.id)}
                      title={e.relation}
                    >
                      <span>
                        <ConceptIcon id={other.id} size={15} />
                        {other.label}
                      </span>
                      <ArrowDownRight size={14} />
                    </button>
                  );
                })}
              </section>
            )}
            <button
              className="evidence-link"
              onClick={() => setTab("evidence")}
            >
              <BookOpen size={15} />
              Read source passages <ArrowUpRight size={14} />
            </button>
          </>
        ) : (
          sources.map((p) => <Evidence key={p.url + p.quote} p={p} />)
        )}
      </div>
      {!readOnly && (
        <div className="expand-wrap">
          <button
            className="dark expand"
            disabled={pending || !canExpand}
            onClick={expand}
          >
            <GitFork size={17} />
            {node.expanded
              ? "Concept explored"
              : node.depth >= 3
                ? "Depth limit reached"
                : graph.nodes.length >= 40
                  ? "Map limit reached"
                  : "Expand concept"}
          </button>
        </div>
      )}
    </aside>
  );
}
