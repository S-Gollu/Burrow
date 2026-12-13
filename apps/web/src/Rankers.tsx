import { useState } from "react";
import {
  ArrowLeft,
  ArrowUpRight,
  Check,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";
import { call } from "./api";
import report from "./branch-results.json";
import "./rankers.css";

const methods = [
  ["burrow", "Burrow"],
  ["minilm", "MiniLM"],
  ["keyword", "Keyword"],
] as const;
const live = import.meta.env.VITE_BRANCH_LAB === "1";
const { training } = report;
type Dataset = "test" | "webb";
type Example =
  (typeof report.test.cases)[number] | (typeof report.webb.cases)[number];
type Order = Example["order"];
type Candidate = Example["candidates"][number];

function nameOf(candidate: Candidate) {
  return "label" in candidate ? candidate.label : candidate.title;
}

function LossChart() {
  const { epoch, loss } = training;
  const [selected, setSelected] = useState(epoch);
  const [train, validation] = loss[selected - 1];
  const low = Math.floor(Math.min(...loss.flat()) * 10) / 10;
  const high = Math.ceil(Math.max(...loss.flat()) * 10) / 10;
  const x = (index: number) => (100 * index) / (loss.length - 1);
  const y = (value: number) => (100 * (high - value)) / (high - low);
  return (
    <figure className="rank-loss">
      <figcaption>
        <strong>Loss at epoch {selected}</strong>
        <span>Training {train.toFixed(4)}</span>
        <span>Validation {validation.toFixed(4)}</span>
      </figcaption>
      <div>
        <span>{high.toFixed(1)}</span>
        <span>{low.toFixed(1)}</span>
        <svg
          role="img"
          aria-label={`Training and validation loss over ${loss.length} epochs. Lowest validation loss at epoch ${epoch}.`}
          viewBox="0 0 100 100"
          preserveAspectRatio="none"
          fill="none"
        >
          <path
            d={`M ${x(epoch - 1)} 0 v100`}
            stroke="currentColor"
            strokeDasharray="4 4"
          />
          <path
            d={`M ${x(selected - 1)} 0 v100`}
            stroke="currentColor"
            opacity=".4"
          />
          {["var(--green)", "#a64f19"].map((color, i) => (
            <polyline
              key={color}
              stroke={color}
              strokeWidth="2.5"
              points={loss.map((row, j) => `${x(j)},${y(row[i])}`).join(" ")}
            />
          ))}
        </svg>
        <input
          aria-label="Inspect epoch"
          type="range"
          min={1}
          max={loss.length}
          value={selected}
          onChange={(e) => setSelected(e.target.valueAsNumber)}
        />
      </div>
      <button onClick={() => setSelected(epoch)}>
        Best validation loss · epoch {epoch}
      </button>
    </figure>
  );
}

function Comparison({ example }: { example: Example }) {
  const [question, setQuestion] = useState(example.question);
  const [editing, setEditing] = useState(false);
  const [edited, setEdited] = useState<{
    question: string;
    order: Order;
  } | null>(null);
  const [picked, setPicked] = useState(example.order.burrow[0]);
  const [all, setAll] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const { candidates, concept, context } = example;
  const order = edited?.order ?? example.order;
  const candidate = candidates[picked];
  const changed = question.trim() !== (edited?.question ?? example.question);

  async function compare() {
    const input = question.trim();
    if (busy || input.length < 2) return;
    setError("");
    if (input === example.question) {
      setEdited(null);
      setPicked(example.order.burrow[0]);
      return;
    }
    setBusy(true);
    try {
      const next = await call<Order>("/branches/compare", {
        method: "POST",
        body: JSON.stringify({ question: input, concept, context, candidates }),
      });
      setEdited({ question: input, order: next });
      setPicked(next.burrow[0]);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="rank-example" aria-label="Branch recommendations">
      <div className="rank-context">
        <p>
          <strong>{concept}</strong> {context}
        </p>
        {live && !editing && (
          <button onClick={() => setEditing(true)}>Edit question</button>
        )}
      </div>
      {editing && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void compare();
          }}
        >
          <input
            aria-label="Try a different question"
            disabled={busy}
            maxLength={240}
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
          />
          <button
            className="dark"
            disabled={!changed || question.trim().length < 2 || busy}
          >
            {busy ? "Ranking…" : "Rerank"}
          </button>
        </form>
      )}
      {error && (
        <div className="message error" role="alert">
          {error}
        </div>
      )}
      <div className="rank-guide">
        {edited ? (
          <span role="status">Unlabeled results for “{edited.question}”</span>
        ) : (
          <span>
            <Check size={16} /> Marked useful in the dataset
          </span>
        )}
        <button onClick={() => setAll(!all)}>
          {all ? "Show top 3" : "Show all " + candidates.length}
        </button>
      </div>
      <div className="rank-columns">
        {methods.map(([method, name]) => (
          <section key={method} aria-label={name + " ranking"}>
            <h3>{name}</h3>
            {order[method]
              .slice(0, all ? candidates.length : 3)
              .map((id, position) => (
                <button
                  key={id}
                  aria-pressed={id === picked}
                  onClick={() => setPicked(id)}
                >
                  <span>{position + 1}</span>
                  {nameOf(candidates[id])}
                  {!edited && example.useful.includes(id) && (
                    <Check aria-label="Useful" size={17} />
                  )}
                </button>
              ))}
          </section>
        ))}
      </div>
      <article className="rank-evidence" aria-live="polite">
        <h3>{nameOf(candidate)}</h3>
        <p>{candidate.text}</p>
        {"url" in candidate && (
          <a href={candidate.url} target="_blank" rel="noreferrer">
            NASA · {candidate.title} <ArrowUpRight size={15} />
          </a>
        )}
        <div>
          {methods.map(([method, name]) => (
            <span key={method}>
              {name} #{order[method].indexOf(picked) + 1}
            </span>
          ))}
        </div>
      </article>
    </section>
  );
}

export default function Rankers() {
  const [dataset, setDataset] = useState<Dataset>("test");
  const [index, setIndex] = useState(0);
  const [misses, setMisses] = useState(false);
  const { cases, summary } = report[dataset];
  const missed = cases.filter(
    (row) => !row.useful.includes(row.order.burrow[0]),
  );
  const options = misses && missed.length ? missed : cases;
  const example = options[index];
  const webb = dataset === "webb";
  return (
    <>
      <header className="topbar">
        <a href="/" className="brand" aria-label="Burrow home">
          BURROW
        </a>
        <a href="/" className="rank-back">
          <ArrowLeft size={15} /> Workspace
        </a>
      </header>
      <main className="rankers">
        <div className="rank-heading">
          <h1>Branch rankings</h1>
          <div className="view-switch" aria-label="Evaluation set">
            {(["test", "webb"] as const).map((key) => (
              <button
                key={key}
                aria-pressed={key === dataset}
                onClick={() => {
                  setDataset(key);
                  setIndex(0);
                  setMisses(false);
                }}
              >
                {key === "test" ? "Held-out topics" : "Webb passages"}
              </button>
            ))}
          </div>
        </div>
        <p className="rank-description">
          {webb
            ? "8 questions about Webb. Each has one reference answer among 11 NASA passages."
            : "20 questions across 10 unseen topics. Each has two useful branches among six synthetic candidates."}
        </p>
        <table aria-label="Evaluation results">
          <thead>
            <tr>
              <th>Ranker</th>
              <th>Useful first</th>
              <th>Recall@3</th>
              <th>nDCG@3</th>
            </tr>
          </thead>
          <tbody>
            {methods.map(([key, name]) => {
              const score = summary[key];
              return (
                <tr key={key}>
                  <th scope="row">{name}</th>
                  <td>
                    <div className="rank-score">
                      <span>
                        {Math.round(score.top1 * cases.length)} / {cases.length}
                      </span>
                      <i>
                        <b style={{ width: score.top1 * 100 + "%" }} />
                      </i>
                    </div>
                  </td>
                  <td>{Number((score.recall * 100).toFixed(1))}%</td>
                  <td>{score.ndcg.toFixed(3)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <details>
          <summary>Training and metrics</summary>
          <p>
            Burrow learned from {training.pairs} pairwise preferences across{" "}
            {training.topics.train} training topics. A {training.parameters}
            -parameter PyTorch network combines MiniLM similarity and word
            overlap with the question, concept and source text. MiniLM stayed
            frozen.
          </p>
          <p>
            Validation on {training.topics.validation} more topics selected
            epoch {training.epoch} of {training.loss.length}. The synthetic
            passages and labels were generated together. The Webb check uses
            separate source material.
          </p>
          <LossChart />
          <p>
            Each baseline compares the question with the candidate title and
            passage. Recall@3 counts the fraction of useful branches in the
            first three. nDCG@3 rewards placing useful results closer to the
            top. Higher is better for both.
          </p>
        </details>
        <div className="rank-heading">
          <h2>Explore a question</h2>
          <label>
            <input
              type="checkbox"
              disabled={!missed.length}
              checked={misses}
              onChange={(event) => {
                setIndex(0);
                setMisses(event.target.checked);
              }}
            />{" "}
            Burrow misses only
          </label>
        </div>
        <div className="rank-picker">
          <select
            aria-label="Benchmark question"
            value={index}
            onChange={(e) => setIndex(Number(e.target.value))}
          >
            {options.map((item, i) => (
              <option key={item.question} value={i}>
                {item.question}
              </option>
            ))}
          </select>
          <button
            aria-label="Previous question"
            onClick={() =>
              setIndex((index + options.length - 1) % options.length)
            }
            disabled={options.length === 1}
          >
            <ChevronLeft size={18} />
          </button>
          <button
            aria-label="Next question"
            onClick={() => setIndex((index + 1) % options.length)}
            disabled={options.length === 1}
          >
            <ChevronRight size={18} />
          </button>
        </div>
        <Comparison key={example.question} example={example} />
      </main>
    </>
  );
}
