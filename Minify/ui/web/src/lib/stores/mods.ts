import { writable } from "svelte/store";

export interface ModItem {
  name: string;
  display_name?: string;
  enabled: boolean;
  always?: boolean;
  untickable?: boolean;
  preview?: string | null;
  /** Mods declared to clash with this one; the patcher refuses to run while both are on. */
  conflicts?: string[];
  /** The manifest's category, when it declares one; the grid can sort by it. */
  category?: string | null;
}

export const modsStore = writable<ModItem[]>([]);
