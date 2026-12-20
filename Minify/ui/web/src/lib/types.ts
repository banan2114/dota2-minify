export interface DownloadItem {
  id: string;
  name: string;
  downloaded_bytes: number;
  total_bytes: number;
  status: "downloading" | "finished" | "error";
  error?: string;
}

export interface Announcement {
  time: string;
  text: string;
  title?: string;
  urls?: string[];
  url?: string;
  versions?: string[] | string;
}

export interface UpdateInfo {
  version: string;
  currentVersion: string;
  title: string;
  body: string;
  releaseUrl: string;
  downloadUrl?: string;
  /** SHA-256 of the asset, as published by the release API (`digest`), without the prefix. */
  downloadSha256?: string;
  isPrerelease: boolean;
  publishedAt?: string;
}

export type PatchStepState = "pending" | "running" | "done" | "skipped" | "stopped";

/** One stage of the patch run, as `core.steps` reports it. */
export interface PatchStep {
  id: string;
  index: number;
  total: number;
  state: PatchStepState;
  /** Seconds this step took, or has been running so far. */
  elapsed: number;
}

export interface PatchStatus {
  game_found: boolean;
  patched: boolean;
  paks: number;
  game_updated: boolean;
  enabled_mods: number;
}
