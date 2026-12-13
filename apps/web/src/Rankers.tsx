import { useEffect, useState } from "react";
import {
  ArrowLeft,
  ArrowUpRight,
  Check,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";
import { call } from "./api";
import report from "./wikiqa-results.json";
import "./rankers.css";

const methods = [
  ["burrow", "Burrow"],
  ["minilm", "MiniLM"],
  ["keyword", "Keyword"],
] as const;
const demoOnly = import.meta.env.VITE_PUBLIC_DEMO === "1";
const live = !demoOnly && import.meta.env.VITE_BRANCH_LAB === "1";
const { training } = report;
const datasets = {
  wikiqa: "WikiQA",
  test: "Synthetic",
  webb: "Webb passages",
} as const;
type Dataset = keyof typeof datasets;
const summaryMethods = [...methods, ["previous", "Prior model"]] as const;
type Example =
  (typeof report.test.cases)[number] | (typeof report.webb.cases)[number];
type Order = Omit<Example["order"], "previous">;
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
          <strong>{concept}</strong>{" "}
          {context === concept ? "Wikipedia article" : context}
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
        <button hidden={candidates.length <= 3} onClick={() => setAll(!all)}>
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
        <h3>{concept === context ? candidate.title : nameOf(candidate)}</h3>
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
  const [dataset, setDataset] = useState<Dataset>("wikiqa");
  const [wikiCases, setWikiCases] = useState<Example[]>([]);
  const [error, setError] = useState("");
  useEffect(() => {
    if (live) {
      call<Example[]>("/branches/wikiqa")
        .then(setWikiCases)
        .catch((e) => setError(e.message));
    }
  }, []);
  const [index, setIndex] = useState(0);
  const [misses, setMisses] = useState(false);
  const summary = report[dataset].summary;
  const cases = dataset === "wikiqa" ? wikiCases : report[dataset].cases;
  const count =
    dataset === "wikiqa" ? training.splits.test.questions : cases.length;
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
        <a href={demoOnly ? "/demo" : "/"} className="rank-back">
          <ArrowLeft size={15} /> {demoOnly ? "Explore the map" : "Workspace"}
        </a>
      </header>
      <main className="rankers">
        <div className="rank-heading">
          <h1>Branch rankings</h1>
          <div className="view-switch" aria-label="Evaluation set">
            {(Object.keys(datasets) as Dataset[]).map((key) => (
              <button
                key={key}
                aria-pressed={key === dataset}
                onClick={() => {
                  setDataset(key);
                  setIndex(0);
                  setMisses(false);
                }}
              >
                {datasets[key]}
              </button>
            ))}
          </div>
        </div>
        <p className="rank-description">
          {dataset === "wikiqa"
            ? `Burrow’s PyTorch model ranked a correct answer first on ${(summary.burrow.top1 * 100).toFixed(1)}% of ${count} held-out questions. MiniLM scored ${(summary.minilm.top1 * 100).toFixed(1)}% on the same sentences. Each question draws from one article.`
            : webb
              ? "8 questions about Webb. Each has one reference answer among 11 NASA passages."
              : "20 questions across 10 synthetic topics. Each has two useful branches among six candidates."}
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
            {summaryMethods.map(([key, name]) => {
              const score = summary[key];
              return (
                <tr key={key}>
                  <th scope="row">{name}</th>
                  <td>
                    <div className="rank-score">
                      <span>
                        {Math.round(score.top1 * count)} / {count}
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
            Burrow trained on{" "}
            {training.splits.train.rows.toLocaleString("en-US")} human judgments
            from {training.splits.train.questions} questions in{" "}
            <a
              href="https://aclanthology.org/D15-1237/"
              target="_blank"
              rel="noreferrer"
            >
              Microsoft WikiQA
            </a>
            . The prior model trained on synthetic branches. The new model
            learns which sentence answers a question. The other two sets test
            how that skill transfers to different tasks.
          </p>
          <p>
            Only questions with both relevant and irrelevant sentences qualify.
            We kept articles and sentences separate across splits. The{" "}
            {training.parameters}-parameter PyTorch network learned from{" "}
            {training.pairs.toLocaleString("en-US")} pairs using frozen MiniLM
            similarities, word overlap, length and numerical cues. Validation on{" "}
            {training.splits.validation.questions} questions selected epoch{" "}
            {training.epoch} of {training.loss.length}.
          </p>
          <LossChart />
          {dataset === "wikiqa" && (
            <p>
              The 95% bootstrap interval for Burrow’s first-place advantage over
              MiniLM is{" "}
              {report.wikiqa.top1_delta_minilm_ci95
                .map((x) => (100 * x).toFixed(1))
                .join(" to ")}{" "}
              percentage points. We resampled whole Wikipedia articles 10,000
              times. This estimate applies to WikiQA sentence ranking.
            </p>
          )}
          <p>
            Each baseline compares the question with the candidate title and
            passage. Recall@3 counts the fraction of useful branches in the
            first three. nDCG@3 rewards placing useful results closer to the
            top. Higher is better for both.
          </p>
        </details>
        {!example ? (
          <p className="rank-description" role="status">
            {live
              ? error || "Loading local examples…"
              : "Choose Webb passages or Synthetic to inspect individual rankings. WikiQA examples stay on the training machine."}
          </p>
        ) : (
          <>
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
            <Comparison key={dataset + example.question} example={example} />
          </>
        )}
      </main>
    </>
  );
}
