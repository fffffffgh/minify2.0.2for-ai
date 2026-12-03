<script lang="ts">
  import { t } from "../i18n";

  export let isOpen: boolean = false;
  /** «Yes»: Minify removes itself (game leftovers, data, program folder) and closes. */
  export let onConfirm: () => void;
  export let onCancel: () => void;

  function handleKeyDown(e: KeyboardEvent) {
    if (e.key === "Escape") {
      e.preventDefault();
      onCancel();
    }
  }
</script>

<svelte:window on:keydown={handleKeyDown} />

{#if isOpen}
  <!-- svelte-ignore a11y-click-events-have-key-events -->
  <!-- svelte-ignore a11y-no-static-element-interactions -->
  <div class="modal-backdrop" on:click|self={onCancel}>
    <div class="modal-card" role="dialog" aria-modal="true" aria-labelledby="uninstall-app-title">
      <div class="modal-header">
        <h3 id="uninstall-app-title">{$t("title_uninstall_app")}</h3>
        <button class="close-btn" type="button" on:click={onCancel} aria-label={$t("button_cancel")}>✕</button>
      </div>

      <div class="modal-body">
        <p class="modal-text">{$t("modal_uninstall_app_message")}</p>
        <p class="modal-hint">{$t("modal_uninstall_app_details")}</p>
      </div>

      <div class="modal-footer">
        <button class="btn btn-cancel" type="button" on:click={onCancel}>{$t("button_no")}</button>
        <button class="btn btn-yes" type="button" on:click={onConfirm}>{$t("button_yes")}</button>
      </div>
    </div>
  </div>
{/if}

<style>
  .modal-backdrop {
    position: fixed;
    top: 0;
    left: 0;
    width: 100vw;
    height: 100vh;
    background: var(--modal-backdrop, rgba(0, 0, 0, 0.5));
    display: flex;
    align-items: center;
    justify-content: center;
    z-index: 10000;
  }

  .modal-card {
    width: 440px;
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
    padding: 8px 12px;
    border-bottom: 1px solid var(--border-color, #000);
    background: var(--modal-bg, #fff);
  }

  .modal-header h3 {
    font-size: 14px;
    font-weight: bold;
    margin: 0;
  }

  .close-btn {
    border: none;
    background: transparent;
    color: var(--text-primary, #000);
    font-size: 14px;
    font-weight: bold;
    cursor: pointer;
    line-height: 1;
  }

  .modal-body {
    padding: 16px 12px;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }

  .modal-text {
    font-size: 13px;
    color: var(--text-primary, #000);
    line-height: 1.4;
    margin: 0;
  }

  .modal-hint {
    font-size: 12px;
    color: var(--text-secondary, #666);
    line-height: 1.4;
    margin: 0;
  }

  .modal-footer {
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: 8px;
    padding: 8px 12px;
    border-top: 1px solid var(--border-color, #000);
    background: var(--modal-bg, #fff);
  }

  .btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    height: 26px;
    min-width: 72px;
    padding: 0 16px;
    border: 1px solid var(--btn-border, #000);
    background: var(--btn-bg, #fff);
    color: var(--btn-text, #000);
    font-size: 13px;
    font-weight: bold;
    cursor: pointer;
  }

  .btn-cancel:hover {
    background: var(--btn-hover-bg, #f0f0f0);
    border-color: var(--btn-hover-border, var(--border-color, #000));
  }

  .btn-cancel:active {
    background: var(--btn-active-bg, #000);
    color: var(--btn-active-text, #fff);
  }

  .btn-yes {
    background: var(--accent, #ffd55e);
    color: var(--accent-text, #000);
    border-color: var(--accent, #ffd55e);
  }
</style>
