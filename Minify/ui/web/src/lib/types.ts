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
  isPrerelease: boolean;
  publishedAt?: string;
}

export interface Profile {
  id: string;
  name: string;
  created_at: number;
  updated_at: number;
  /** Enabled state per installed mod folder name. */
  mods: Record<string, boolean>;
  /** Profile entries whose mods are no longer installed. */
  missing: string[];
}

export interface ProfilesPayload {
  active: string | null;
  profiles: Profile[];
}

/** Result of `import_mod_selection`: the checkbox selection of a regular Minify install applied to our mods. */
export interface ImportSelectionPayload {
  status: "ok" | "not_found" | "invalid";
  /** Path of the mods.json that was read, if any. */
  source: string | null;
  /** Locations that were checked when nothing was found. */
  searched: string[];
  matched: number;
  enabled: string[];
  disabled: string[];
  /** Mods enabled there, missing here and copied over from that install. */
  copied: string[];
  /** Mods of that install that could not be resolved here (disabled there, no folder). */
  unmatched: string[];
  /** Mods that should have been copied but the copy failed. */
  failed: string[];
}

/** Result of `clear_mods`: which mods were deleted, kept (bundled with Minify) or could not be deleted. */
export interface ClearModsPayload {
  status: "ok" | "already_running";
  removed: string[];
  skipped: string[];
  failed: string[];
}
