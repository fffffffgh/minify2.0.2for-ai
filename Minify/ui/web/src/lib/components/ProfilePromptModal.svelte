<script lang="ts">
  import { createEventDispatcher, onDestroy, onMount } from "svelte";
  import { t } from "../i18n";

  export let mode: "text" | "confirm" = "text";
  export let title = "";
  export let message = "";
  export let value = "";
  export let placeholder = "";
  export let confirmLabel = "";
  export let cancelLabel = "";
  /** Informational prompt with a single button (the backdrop, Escape and × still close it). */
  export let hideCancel: boolean = false;

  const dispatch = createEventDispatcher<{ confirm: string; cancel: void }>();

  // Work on a copy so the parent's prop is never mutated.
  let draft = value;
  let inputEl: HTMLInputElement | null = null;

  function confirmPrompt() {
    if (mode === "text") {
      const trimmed = draft.trim();
      if (!trimmed) return;
      dispatch("confirm", trimmed);
      return;
    }
    dispatch("confirm", "");
  }

  function handleKeyDown(e: KeyboardEvent) {
    if (e.key === "Escape") {
      e.preventDefault();
      dispatch("cancel");
    }
  }

  onMount(() => {
    window.addEventListener("keydown", handleKeyDown);
    if (inputEl) {
      inputEl.focus();
      inputEl.select();
    }
  });

  onDestroy(() => {
    window.removeEventListener("keydown", handleKeyDown);
  });
</script>

<div class="modal-backdrop" on:click={() => dispatch("cancel")} role="presentation">
  <!-- svelte-ignore a11y-no-noninteractive-element-interactions -->
  <!-- svelte-ignore a11y-click-events-have-key-events -->
  <div
    class="modal-card"
    on:click|stopPropagation
    role="dialog"
    aria-modal="true"
    aria-labelledby="profile-prompt-title"
  >
    <header class="modal-header">
      <h2 id="profile-prompt-title">{title}</h2>
      <button class="close-btn" type="button" on:click={() => dispatch("cancel")} aria-label={$t("button_close")}>
        &times;
      </button>
    </header>

    <div class="modal-body">
      {#if message}
        <p class="prompt-message">{message}</p>
      {/if}
      {#if mode === "text"}
        <label class="prompt-label" for="profile-prompt-input">{$t("profile_name_label")}</label>
        <input
          id="profile-prompt-input"
          class="prompt-input"
          type="text"
          bind:this={inputEl}
          bind:value={draft}
          {placeholder}
          maxlength="64"
          on:keydown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              confirmPrompt();
            }
          }}
        />
      {/if}
    </div>

    <footer class="modal-footer">
      {#if !hideCancel}
        <button class="btn" type="button" on:click={() => dispatch("cancel")}>
          {cancelLabel || $t("button_cancel")}
        </button>
      {/if}
      <button
        class="btn btn-primary"
        type="button"
        disabled={mode === "text" && !draft.trim()}
        on:click={confirmPrompt}
      >
        {confirmLabel || $t("button_ok")}
      </button>
    </footer>
  </div>
</div>

<style>
  .modal-backdrop {
    position: fixed;
    inset: 0;
    background: var(--modal-backdrop, rgba(0, 0, 0, 0.5));
    z-index: 1100;
    display: flex;
    align-items: center;
    justify-content: center;
  }

  .modal-card {
    width: 360px;
    max-width: 90vw;
    background: var(--modal-bg, #fff);
    border: 1px solid var(--modal-border, #000);
    display: flex;
    flex-direction: column;
    color: var(--text-primary, #000);
  }

  .modal-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    height: 38px;
    padding: 6px 8px;
    border-bottom: 1px solid var(--border-color, #000);
    box-sizing: border-box;
  }

  .modal-header h2 {
    font-size: 14px;
    font-weight: bold;
    margin: 0;
    line-height: 1.2;
  }

  .close-btn {
    background: var(--btn-bg, #fff);
    color: var(--btn-text, #000);
    border: 1px solid var(--btn-border, #000);
    padding: 2px 8px;
    cursor: pointer;
  }

  .close-btn:hover {
    background: var(--btn-hover-bg, #f0f0f0);
  }

  .modal-body {
    padding: 16px 12px;
    display: flex;
    flex-direction: column;
    gap: 6px;
  }

  .prompt-message {
    margin: 0;
    font-size: 13px;
    line-height: 1.5;
    overflow-wrap: anywhere;
  }

  .prompt-label {
    font-size: 12px;
    color: var(--text-secondary, #666);
  }

  .prompt-input {
    height: 26px;
    padding: 0 8px;
    border: 1px solid var(--input-border, #000);
    background: var(--input-bg, #fff);
    color: var(--input-text, #000);
    font-size: 13px;
    box-sizing: border-box;
    width: 100%;
  }

  .modal-footer {
    display: flex;
    justify-content: flex-end;
    gap: 8px;
    padding: 8px 12px;
    border-top: 1px solid var(--border-color, #000);
  }

  .btn {
    height: 24px;
    padding: 0 10px;
    border: 1px solid var(--btn-border, #000);
    background: var(--btn-bg, #fff);
    color: var(--btn-text, #000);
    font-size: 12px;
    cursor: pointer;
    line-height: 1;
  }

  .btn:hover {
    background: var(--btn-hover-bg, #f0f0f0);
  }

  .btn:active {
    background: var(--btn-active-bg, #000);
    color: var(--btn-active-text, #fff);
  }

  .btn:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }

  .btn-primary {
    border-color: var(--accent, #ffd55e);
  }
</style>
