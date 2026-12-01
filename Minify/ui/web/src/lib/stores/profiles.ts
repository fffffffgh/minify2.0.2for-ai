import { derived, writable } from "svelte/store";
import type { ProfilesPayload } from "../types";
import { modsStore } from "./mods";

const emptyState: ProfilesPayload = { active: null, profiles: [] };

export const profilesStore = writable<ProfilesPayload>(emptyState);

export const activeProfile = derived(
  profilesStore,
  ($profiles) => $profiles.profiles.find((profile) => profile.id === $profiles.active) ?? null,
);

/**
 * True when the checkbox states no longer match the active profile.
 * Mods the user cannot toggle (always-on / workshop-locked) are ignored.
 */
export const profileDirty = derived([profilesStore, modsStore], ([$profiles, $mods]) => {
  const profile = $profiles.profiles.find((p) => p.id === $profiles.active);
  if (!profile) return false;

  return $mods
    .filter((mod) => !mod.always && !mod.untickable)
    .some((mod) => {
      if (mod.name in profile.mods) {
        return profile.mods[mod.name] !== mod.enabled;
      }
      // installed after the profile was saved: only matters when switched on
      return mod.enabled;
    });
});
