<script lang="ts">
  import { Check, Pencil, Plus, Save, Trash2 } from "lucide-svelte";
  import { t } from "../i18n";
  import { refreshMods, refreshProfiles } from "../api";
  import { profilesStore, profileDirty } from "../stores/profiles";
  import ProfilePromptModal from "./ProfilePromptModal.svelte";

  interface Prompt {
    mode: "text" | "confirm";
    title: string;
    message?: string;
    value: string;
    placeholder?: string;
    confirmLabel: string;
    action: "save-as" | "rename" | "delete";
  }

  let selected = "";
  let busy = false;
  let error: string | null = null;
  let prompt: Prompt | null = null;

  $: profiles = $profilesStore.profiles;
  $: selectedProfile = profiles.find((profile) => profile.id === selected) ?? null;
  $: isActive = selected !== "" && selected === $profilesStore.active;
  $: dirty = isActive && $profileDirty;
  // Keep the dropdown in sync with the profile that was applied / saved last.
  $: selected = $profilesStore.active ?? "";

  async function run(action: () => Promise<unknown>) {
    if (busy) return;
    busy = true;
    error = null;
    try {
      await action();
    } catch (err) {
      console.error("Profile action failed:", err);
      error = err instanceof Error ? err.message : String(err);
    } finally {
      busy = false;
    }
  }

  function applyProfile() {
    if (!selected) return;
    run(async () => {
      await window.pywebview?.api?.apply_profile?.(selected);
      await Promise.all([refreshProfiles(), refreshMods()]);
    });
  }

  function saveProfile() {
    if (!selected) return;
    run(async () => {
      await window.pywebview?.api?.save_profile?.("", selected);
      await refreshProfiles();
    });
  }

  function handleConfirm(value: string) {
    const current = prompt;
    prompt = null;
    if (!current) return;
    const name = current.action === "delete" ? "" : value;

    run(async () => {
      if (current.action === "save-as") {
        await window.pywebview?.api?.save_profile?.(name);
      } else if (current.action === "rename") {
        await window.pywebview?.api?.rename_profile?.(selected, name);
      } else {
        await window.pywebview?.api?.delete_profile?.(selected);
      }
      await refreshProfiles();
    });
  }

  function openSaveAs() {
    prompt = {
      mode: "text",
      title: $t("profile_save_as"),
      value: "",
      placeholder: $t("profile_name_placeholder"),
      confirmLabel: $t("profile_save"),
      action: "save-as",
    };
  }

  function openRename() {
    if (!selectedProfile) return;
    prompt = {
      mode: "text",
      title: $t("profile_rename"),
      value: selectedProfile.name,
      confirmLabel: $t("profile_rename"),
      action: "rename",
    };
  }

  function openDelete() {
    if (!selectedProfile) return;
    prompt = {
      mode: "confirm",
      title: $t("profile_delete_title"),
      message: $t("profile_delete_confirm", [selectedProfile.name]),
      value: "",
      confirmLabel: $t("profile_delete"),
      action: "delete",
    };
  }
</script>

<div class="profile-bar">
  <span class="profile-label">{$t("profile_title")}</span>

  {#if profiles.length === 0}
    <!-- Nothing saved yet: make the first step obvious instead of a disabled dropdown. -->
    <button
      type="button"
      class="profile-btn profile-btn-text profile-btn-primary"
      disabled={busy}
      title={$t("profile_save_as_title")}
      aria-label={$t("profile_create")}
      on:click={openSaveAs}
    >
      <Plus size={13} />
      <span>{$t("profile_create")}</span>
    </button>
  {:else}
    <select
      class="profile-select"
      bind:value={selected}
      disabled={busy}
      title={$t("profile_select_hint")}
      aria-label={$t("profile_title")}
    >
      <option value="">{$t("profile_none")}</option>
      {#each profiles as profile (profile.id)}
        <option value={profile.id}>{profile.name}</option>
      {/each}
    </select>

    <button
      type="button"
      class="profile-btn profile-btn-text"
      disabled={!selected || busy}
      title={$t("profile_apply")}
      aria-label={$t("profile_apply")}
      on:click={applyProfile}
    >
      <Check size={13} />
      <span>{$t("profile_apply")}</span>
    </button>
    <button
      type="button"
      class="profile-btn profile-btn-text"
      disabled={!selected || busy}
      title={$t("profile_save_title")}
      aria-label={$t("profile_save")}
      on:click={saveProfile}
    >
      <Save size={13} />
      <span>{$t("profile_save")}</span>
    </button>
    <button
      type="button"
      class="profile-btn"
      disabled={busy}
      title={$t("profile_save_as_title")}
      aria-label={$t("profile_save_as")}
      on:click={openSaveAs}
    >
      <Plus size={13} />
    </button>
    <button
      type="button"
      class="profile-btn"
      disabled={!selected || busy}
      title={$t("profile_rename")}
      aria-label={$t("profile_rename")}
      on:click={openRename}
    >
      <Pencil size={13} />
    </button>
    <button
      type="button"
      class="profile-btn profile-btn-danger"
      disabled={!selected || busy}
      title={$t("profile_delete_title")}
      aria-label={$t("profile_delete_title")}
      on:click={openDelete}
    >
      <Trash2 size={13} />
    </button>
  {/if}

  <div class="profile-status">
    {#if error}
      <span class="status-error" title={error}>{error}</span>
    {:else if profiles.length === 0}
      <span class="status-hint">{$t("profile_empty_hint")}</span>
    {:else if selectedProfile && selectedProfile.missing.length > 0}
      <span class="status-warning">
        {$t("profile_missing_mods", [String(selectedProfile.missing.length)])}
      </span>
    {:else if dirty}
      <span class="status-dirty" title={$t("profile_modified_title")}>{$t("profile_modified")}</span>
    {/if}
  </div>
</div>

{#if prompt}
  <ProfilePromptModal
    mode={prompt.mode}
    title={prompt.title}
    message={prompt.message ?? ""}
    value={prompt.value}
    placeholder={prompt.placeholder ?? ""}
    confirmLabel={prompt.confirmLabel}
    on:confirm={(e) => handleConfirm(e.detail)}
    on:cancel={() => (prompt = null)}
  />
{/if}

<style>
  .profile-bar {
    display: flex;
    align-items: center;
    gap: 4px;
    height: 28px;
    padding: 0 8px;
    border-bottom: 1px solid var(--border-color, #000);
    box-sizing: border-box;
    font-size: 12px;
  }

  .profile-label {
    color: var(--text-secondary, #666);
    white-space: nowrap;
  }

  .profile-select {
    height: 22px;
    max-width: 180px;
    min-width: 90px;
    padding: 0 4px;
    border: 1px solid var(--input-border, #000);
    background: var(--input-bg, #fff);
    color: var(--input-text, #000);
    font-size: 12px;
    box-sizing: border-box;
    cursor: pointer;
  }

  .profile-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 24px;
    height: 22px;
    padding: 0;
    border: 1px solid var(--btn-border, #000);
    background: var(--btn-bg, #fff);
    color: var(--btn-text, #000);
    cursor: pointer;
    box-sizing: border-box;
  }

  .profile-btn:hover:not(:disabled) {
    background: var(--btn-hover-bg, #f0f0f0);
  }

  .profile-btn:active:not(:disabled) {
    background: var(--btn-active-bg, #000);
    color: var(--btn-active-text, #fff);
  }

  .profile-btn:disabled {
    opacity: 0.45;
    cursor: not-allowed;
  }

  .profile-btn-danger:hover:not(:disabled) {
    color: var(--log-error, #c0392b);
    border-color: var(--log-error, #c0392b);
  }

  .profile-btn-text {
    width: auto;
    gap: 5px;
    padding: 0 8px;
    font-size: 12px;
  }

  .profile-btn-primary {
    border-color: var(--accent, #ffd55e);
    font-weight: 600;
  }

  .profile-status {
    margin-left: auto;
    display: flex;
    align-items: center;
    gap: 8px;
    min-width: 0;
    overflow: hidden;
  }

  .status-dirty,
  .status-warning,
  .status-error,
  .status-hint {
    font-size: 11px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .status-hint {
    color: var(--text-muted, #888888);
    font-style: italic;
  }

  .status-dirty {
    color: var(--text-secondary, #666);
    font-style: italic;
  }

  .status-warning {
    color: var(--log-warning, #d97706);
  }

  .status-error {
    color: var(--log-error, #c0392b);
  }
</style>
