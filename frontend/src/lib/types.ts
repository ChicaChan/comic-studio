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
export interface ProjectInput {
  idea?: string;
  format?: import("./projectFormats").ProjectFormatId;
  title: string;
  genre: string;
  style: string;
  language: string;
}
export interface Project extends ProjectInput {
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
}
export interface Panel extends PanelContent {
  id: number;
  index: number;
  current_version_id: number | null;
}
export interface Storyboard {
  panels: Panel[];
}
export type JobStatus = "queued" | "running" | "succeeded" | "failed";
export interface Job {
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
export interface ComposeOptions {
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
  images: "demo" | "provider";
}
