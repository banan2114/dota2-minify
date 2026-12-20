<script lang="ts">
  import { t } from "../i18n";
  import type { PatchStatus } from "../types";

  export let status: PatchStatus | null = null;
  export let isPatching: boolean = false;
  export let onPatch: () => void;

  $: enabledCount = status?.enabled_mods ?? 0;
  $: outdated = status?.game_updated ?? false;
  $: visible = !!status && status.game_found && !status.patched && enabledCount > 0 && !isPatching;
</script>

{#if visible}
  <div class="patch-banner" class:outdated>
    <div class="banner-text">
      <span class="banner-title">
        {outdated ? $t("banner_patch_outdated_title") : $t("banner_patch_missing_title")}
      </span>
      <span class="banner-hint">
        {outdated ? $t("banner_patch_outdated_text") : $t("banner_patch_missing_text", [enabledCount])}
      </span>
    </div>
    <button class="banner-action" type="button" disabled={isPatching} on:click={onPatch}>
      {isPatching ? $t("button_patching") : $t("button_patch")}
    </button>
  </div>
{/if}

<style>
  .patch-banner {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 6px 8px;
    border-bottom: 1px solid var(--border-color, #000);
    background: var(--bg-secondary, #f4f4f4);
    color: var(--text-primary, #000);
    font-size: 12px;
    flex-shrink: 0;
  }

  .patch-banner.outdated {
    border-left: 4px solid var(--log-warning, #ff8800);
  }

  .banner-text {
    display: flex;
    align-items: baseline;
    gap: 8px;
    min-width: 0;
    flex-wrap: wrap;
  }

  .banner-title {
    font-weight: bold;
    white-space: nowrap;
  }

  .banner-hint {
    color: var(--text-secondary, #555);
  }

  .banner-action {
    flex-shrink: 0;
    height: 24px;
    padding: 0 10px;
    border: 1px solid var(--btn-border, #000);
    background: var(--btn-bg, #fff);
    color: var(--btn-text, #000);
    font-size: 12px;
    font-weight: bold;
    cursor: pointer;
    white-space: nowrap;
  }

  .banner-action:hover:not(:disabled) {
    border-color: var(--btn-hover-border, #ffd55e);
    background: var(--btn-hover-bg, #f0f0f0);
  }

  .banner-action:disabled {
    opacity: 0.6;
    cursor: default;
  }
</style>
