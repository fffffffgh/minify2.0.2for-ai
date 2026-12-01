<script lang="ts">
  import { t } from "../i18n";
  import { ALL_MODS_FILTER, categoriesStore } from "../stores/mods";

  export let selected: string = ALL_MODS_FILTER;
  export let counts: Record<string, number> = {};
  export let total: number = 0;
  export let onSelect: (id: string) => void;

  $: categories = $categoriesStore;
</script>

<div class="category-bar" aria-label={$t("category_title")}>
  <button
    type="button"
    class="category-chip"
    class:active={selected === ALL_MODS_FILTER}
    aria-pressed={selected === ALL_MODS_FILTER}
    on:click={() => onSelect(ALL_MODS_FILTER)}
  >
    <span class="chip-label">{$t("label_all")}</span>
    <span class="chip-count">{total}</span>
  </button>

  {#each categories as category (category.id)}
    <button
      type="button"
      class="category-chip"
      class:active={selected === category.id}
      aria-pressed={selected === category.id}
      title={$t(category.name_key)}
      on:click={() => onSelect(category.id)}
    >
      <span class="chip-label">{$t(category.name_key)}</span>
      <span class="chip-count">{counts[category.id] ?? 0}</span>
    </button>
  {/each}
</div>

<style>
  .category-bar {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
    padding: 4px 8px;
    border-bottom: 1px solid var(--border-color, #000);
    box-sizing: border-box;
  }

  .category-chip {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    height: 22px;
    padding: 0 7px;
    border: 1px solid var(--btn-border, #000);
    background: var(--btn-bg, #fff);
    color: var(--btn-text, #000);
    font-size: 11px;
    line-height: 1;
    cursor: pointer;
    white-space: nowrap;
    box-sizing: border-box;
  }

  .category-chip:hover {
    background: var(--btn-hover-bg, #f0f0f0);
    border-color: var(--btn-hover-border, var(--border-color, #000));
  }

  .category-chip.active {
    background: var(--btn-active-bg, #000);
    color: var(--btn-active-text, #fff);
    border-color: var(--accent, #ffd55e);
  }

  .chip-count {
    font-family: var(--font-mono, monospace);
    font-size: 10px;
    padding: 0 4px;
    border-radius: 8px;
    background: var(--bg-tertiary, #e8e8e8);
    color: var(--text-secondary, #666);
    line-height: 14px;
    min-width: 16px;
    text-align: center;
  }

  .category-chip.active .chip-count {
    background: var(--accent, #ffd55e);
    color: var(--accent-text, #000);
  }
</style>
