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

/** What the last attempt to update reported, when it did not arrive. */
export interface UpdateFailure {
  version: string;
  current: string;
  summary: string;
  /** The setup's exit code, "missing" when the download was gone, null if it never ran. */
  exit_code: number | "missing" | null;
  log: string;
  /** The end of the setup's own log: where it writes why it stopped. */
  tail: string[];
  can_retry: boolean;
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
  /** Differential pack for an installed build: only the files changed since `updatePackFrom`. */
  updatePackUrl?: string;
  updatePackSha256?: string;
  updatePackFrom?: string;
  updatePackTo?: string;
  isPrerelease: boolean;
  publishedAt?: string;
  /** How this build was installed; decides what the download button promises. */
  installKind?: string;
  downloadName?: string;
  downloadSize?: number;
  updatePackName?: string;
  updatePackSize?: number;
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
