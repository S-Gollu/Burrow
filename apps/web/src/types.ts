export interface Passage {
  title: string;
  url: string;
  quote: string;
  publisher: string;
}
export interface Concept {
  id: string;
  label: string;
  explanation: string;
  category: string;
  citations: string[];
  depth: number;
  expanded: boolean;
  method: string;
}
export interface Link {
  source: string;
  target: string;
  relation: string;
}
export interface Graph {
  title: string;
  mode: string;
  nodes: Concept[];
  edges: Link[];
  sources: Record<string, Passage>;
}
export interface Session {
  id: string;
  revision: number;
  created: string;
  updated: string;
  graph: Graph;
  share_key: string | null;
}
export interface Entry {
  id: string;
  title: string;
  updated: string;
  count: number;
}
