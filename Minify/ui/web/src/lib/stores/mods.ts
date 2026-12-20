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
}

export const modsStore = writable<ModItem[]>([]);
