<script lang="ts">
  import { t } from "../i18n";
  export let name: string;
  export let displayName: string = "";
  export let enabled: boolean;
  export let always: boolean = false;
  export let untickable: boolean = false;
  export let preview: string | null | undefined = undefined;
  export let conflict: boolean = false;
  /** Tile size chosen in the mods grid; medium is the original card. */
  export let size: "large" | "medium" | "small" = "medium";
  export let ontoggle: (value: boolean) => void;
  export let onDetails: ((name: string) => void) | undefined = undefined;

  $: effectiveName = displayName || name;
  $: initialLetter = (
    (effectiveName || "").replace(/^[^a-zA-Z0-9]+/, "").charAt(0) || (effectiveName || "").charAt(0)
  ).toUpperCase();

  function handleToggle() {
    if (always || untickable) return;
    ontoggle(!enabled);
  }

  function handleCardClick() {
    if (always || untickable) {
      if (onDetails) onDetails(name);
    } else {
      handleToggle();
    }
  }

  function handleDetails(e: MouseEvent) {
    e.stopPropagation();
    if (onDetails) {
      onDetails(name);
    }
  }
</script>

<div
  class="mod-card size-{size} {always ? 'always-mod' : ''} {untickable ? 'untickable-mod' : ''}"
  class:active={!untickable && (enabled || always)}
  class:conflict
  on:click={handleCardClick}
  role="button"
  tabindex="0"
  on:keydown={(e) => (e.key === "Enter" || e.key === " ") && handleCardClick()}
>
  <div class="preview-container">
    {#if preview}
      <img src={preview} alt={effectiveName} loading="lazy" decoding="async" class="preview-image" />
    {:else}
      <div class="preview-placeholder">
        <span class="placeholder-letter">{initialLetter}</span>
      </div>
    {/if}
  </div>

  <div class="card-footer">
    <span class="mod-name" title={effectiveName}>
      {#if conflict}
        <span class="conflict-badge" title={$t("conflicts_badge_hint")}>!</span>
      {/if}
      {effectiveName}
    </span>

    <div class="mod-actions">
      {#if onDetails}
        <button class="details-btn" type="button" on:click={handleDetails}>
          {$t("button_details")}
        </button>
      {/if}
      <input
        type="checkbox"
        checked={!untickable && (enabled || always)}
        disabled={always || untickable}
        on:change={handleToggle}
        on:click|stopPropagation
      />
    </div>
  </div>
</div>

<style>
  .mod-card {
    display: flex;
    flex-direction: column;
    height: 100px;
    border: 1px solid var(--card-border);
    cursor: pointer;
    background: var(--card-bg);
    color: var(--text-primary);
    overflow: hidden;
    box-sizing: border-box;
    transition: border-color 0.15s ease;
  }

  .mod-card.active {
    border-color: var(--accent);
  }

  .mod-card.size-large {
    height: 150px;
  }

  .mod-card.size-large .preview-container {
    height: 100px;
  }

  .mod-card.size-small {
    height: 76px;
  }

  .mod-card.size-small .preview-container {
    height: 36px;
  }

  .mod-card.conflict {
    border-color: var(--log-error);
  }

  .conflict-badge {
    display: inline-block;
    width: 13px;
    height: 13px;
    margin-right: 4px;
    border: 1px solid var(--log-error);
    background: var(--log-error);
    color: #fff;
    font-size: 10px;
    font-weight: bold;
    line-height: 11px;
    text-align: center;
    vertical-align: middle;
  }

  .mod-card.active .preview-container {
    border-bottom-color: var(--accent);
  }

  .mod-card.always-mod {
    background: var(--bg-secondary);
  }

  .mod-card.always-mod .card-footer {
    background: var(--bg-tertiary);
    opacity: 0.85;
  }

  .mod-card.untickable-mod {
    opacity: 0.6;
    cursor: default;
  }

  .mod-card.untickable-mod .card-footer {
    opacity: 0.85;
  }

  .preview-container {
    height: 60px;
    width: 100%;
    overflow: hidden;
    border-bottom: 1px solid var(--card-border);
    background: var(--card-preview-bg);
    flex-shrink: 0;
  }

  .preview-image {
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
  }

  .preview-placeholder {
    width: 100%;
    height: 100%;
    background: var(--card-preview-bg);
    display: flex;
    align-items: center;
    justify-content: center;
    user-select: none;
  }

  .placeholder-letter {
    font-size: 32px;
    font-weight: 700;
    color: var(--text-muted);
    line-height: 1;
    text-transform: uppercase;
  }

  .card-footer {
    display: flex;
    align-items: center;
    justify-content: space-between;
    height: 40px;
    padding: 0 8px;
    gap: 6px;
    background: var(--card-footer-bg);
    flex: 1;
  }

  .mod-name {
    font-size: 12px;
    font-weight: 500;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--text-primary);
  }

  .mod-actions {
    display: flex;
    align-items: center;
    gap: 6px;
    flex-shrink: 0;
  }

  .details-btn {
    padding: 2px 6px;
    font-size: 11px;
    color: var(--btn-text);
    background: var(--btn-bg);
    border: 1px solid var(--btn-border);
    cursor: pointer;
  }

  .details-btn:hover {
    background: var(--btn-hover-bg);
    border-color: var(--btn-hover-border);
  }

  .details-btn:active {
    background: var(--btn-active-bg);
    color: var(--btn-active-text);
  }

  input[type="checkbox"] {
    cursor: pointer;
  }

  input[type="checkbox"]:disabled {
    cursor: not-allowed;
  }
</style>
