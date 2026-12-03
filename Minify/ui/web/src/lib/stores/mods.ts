import { writable } from "svelte/store";

export type CategorySource = "override" | "manifest" | "default" | "auto";

export interface ModItem {
  name: string;
  display_name?: string;
  enabled: boolean;
  always?: boolean;
  untickable?: boolean;
  /** Mod bundled with Minify itself (manifest.json `"builtin": true`); "Clear all" keeps it. */
  builtin?: boolean;
  preview?: string | null;
  /** Ordered category ids; the first one is the primary category used for filtering. */
  categories?: string[];
  /** Where the categories came from: user override, manifest.json, detection from the mod files or the default. */
  category_source?: CategorySource;
}

export interface CategoryDef {
  id: string;
  name_key: string;
}

export const modsStore = writable<ModItem[]>([]);
export const categoriesStore = writable<CategoryDef[]>([]);

/** Pseudo-category that disables category filtering and shows the full list. */
export const ALL_MODS_FILTER = "all";
const DEFAULT_CATEGORY = "other";

export function modPrimaryCategory(mod: ModItem): string {
  return mod.categories && mod.categories.length > 0 ? mod.categories[0] : DEFAULT_CATEGORY;
}

export function modCategoryTags(mod: ModItem): string[] {
  return mod.categories ? mod.categories.slice(1) : [];
}
