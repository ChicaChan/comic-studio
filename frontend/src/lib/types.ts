export interface Credentials {
  email: string;
  password: string;
}
export interface User {
  id: number;
  email: string;
}
export interface Token {
  access_token: string;
  token_type: string;
  expires_in: number;
}
export interface Pitch {
  title: string;
  mechanism: string;
  opening: string;
  conflict: string;
  payoff: string;
  character: CharacterInput;
  style: string;
  panels: PanelContent[];
}
export interface ProjectInput {
  pitch?: Pitch;
  idea?: string;
  format?: import("./projectFormats").ProjectFormatId;
  title: string;
  genre: string;
  style: string;
  language: string;
}
export interface EventInput {
  title: string;
  source_name: string;
  source_url: string;
  published_at: string;
  summary: string;
  facts: string[];
  unknowns: string[];
  cast?: string;
  props?: string;
  adaptation_hook?: string;
}

export interface RealEvent extends EventInput {
  id: string;
  cast: string;
  props: string;
  adaptation_hook: string;
  beats: string[];
}

export interface SequenceEdit {
  panel_id: number;
  operation: "insert" | "remove" | "earlier" | "later";
  expected: number[];
}

export interface Project extends ProjectInput {
  source_event?: RealEvent | null;
  id: number;
  owner_id: number;
  created_at?: string;
}
export interface CharacterInput {
  name: string;
  appearance_anchor: string;
}
export interface Character extends CharacterInput {
  id: number;
  project_id: number;
  approved: boolean;
  reference_asset_id: number | null;
}
export interface Asset {
  id: number;
  kind: string;
  storage_path: string;
  mime: string;
  width: number;
  height: number;
  sha256: string;
  bytes: number;
}
export interface InspirationCandidate {
  title: string;
  logline: string;
  style_prompt: string;
  beats: string[];
}
export interface InspirationResult {
  candidates: InspirationCandidate[];
}
export interface PanelContent {
  scene: string;
  action: string;
  expression: string;
  shot: string;
  dialogue: string;
  reply: string;
}
export interface Panel extends PanelContent {
  id: number;
  index: number;
  suggestion: Corner;
  current_version_id: number | null;
}
export interface Storyboard {
  panels: Panel[];
}
export type JobStatus = "queued" | "running" | "succeeded" | "failed";
export interface Job {
  candidate_asset_id?: number | null;
  id: number;
  project_id: number;
  panel_id: number;
  kind: string;
  status: JobStatus;
  attempts: number;
  error: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}
export interface JobCreated {
  job_id: number;
  status: JobStatus;
}
export interface PanelVersion {
  id: number;
  panel_id: number;
  asset_id: number | null;
  model: string;
  reference_asset_id?: number | null;
  prompt: string;
  status: JobStatus;
  error: string | null;
  created_at?: string;
}
export interface Usage {
  calls: number;
  failures: number;
  cost: string;
}
export type Corner = "tl" | "tr" | "bl" | "br";
export interface ComposeOptions {
  layout: "mobile" | "2x2" | "focus" | "strip";
  bubbles: readonly (Corner | "auto")[];
  overflow: "error" | "truncate";
  vertical: boolean;
}

export interface SkillReference {
  name: string;
  description: string;
  content: string;
}

export type SavedRender = ComposeOptions & { asset_id: number };

export interface StudioCapabilities {
  text: "demo" | "provider";
  reference: "off" | "edit" | "mock";
  images: "demo" | "provider" | "unconfigured";
}
