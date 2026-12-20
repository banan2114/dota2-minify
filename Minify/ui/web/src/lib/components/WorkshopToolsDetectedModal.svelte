<script lang="ts">
  import { t } from "../i18n";
  import { X } from "lucide-svelte";

  export let isOpen: boolean = false;
  export let onExtract: () => void;
  export let onSkip: () => void;
  export let onCancel: () => void;

  function handleExtract() {
    onExtract();
  }

  function handleSkip() {
    onSkip();
  }

  function handleClose() {
    onCancel();
  }
</script>

{#if isOpen}
  <!-- svelte-ignore a11y-click-events-have-key-events -->
  <!-- svelte-ignore a11y-no-static-element-interactions -->
  <div class="modal-backdrop" on:click|self={handleClose}>
    <div class="modal-card">
      <div class="modal-header">
        <h3>{$t("title_extract_workshop_tools")}</h3>
        <button class="close-btn" type="button" on:click={handleClose} aria-label={$t("button_close")}>
          <X size={14} />
        </button>
      </div>

      <div class="modal-body">
        <p class="modal-text">
          {$t("modal_workshop_tools_detected")}
        </p>
        <p class="modal-subtext">
          {$t("modal_workshop_tools_prompt")}
        </p>
      </div>

      <div class="modal-footer">
        <button class="btn btn-cancel" on:click={handleClose}>{$t("button_cancel")}</button>
        <button class="btn btn-skip" on:click={handleSkip}>{$t("button_skip")}</button>
        <button class="btn btn-extract" on:click={handleExtract}>{$t("button_extract")}</button>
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
    background: var(--modal-backdrop);
    display: flex;
    align-items: center;
    justify-content: center;
    z-index: 10000;
  }

  .modal-card {
    background: var(--bg-primary);
    border: 1px solid var(--border-color);
    box-shadow: 4px 4px 0 rgba(0, 0, 0, 0.2);
    width: 480px;
    max-width: 90vw;
    display: flex;
    flex-direction: column;
    color: var(--text-primary);
  }

  .modal-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 12px 16px;
    border-bottom: 1px solid var(--border-color);
  }

  .modal-header h3 {
    margin: 0;
    font-size: 14px;
    font-weight: 600;
  }

  .close-btn {
    background: transparent;
    border: none;
    font-size: 14px;
    cursor: pointer;
    color: var(--text-secondary);
  }

  .close-btn:hover {
    color: var(--text-primary);
  }

  .modal-body {
    padding: 16px;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }

  .modal-text {
    margin: 0;
    font-size: 13px;
    line-height: 1.4;
  }

  .modal-subtext {
    margin: 0;
    font-size: 12px;
    color: var(--text-secondary);
    line-height: 1.4;
  }

  .modal-footer {
    display: flex;
    align-items: center;
    justify-content: flex-end;
    padding: 12px 16px;
    gap: 8px;
    border-top: 1px solid var(--border-color);
    background: var(--bg-secondary);
  }

  .btn {
    padding: 6px 14px;
    font-size: 12px;
    cursor: pointer;
    border: 1px solid var(--border-color);
    background: var(--bg-primary);
    color: var(--text-primary);
  }

  .btn:hover {
    background: var(--btn-hover-bg);
  }

  .btn-cancel {
    margin-right: auto;
  }

  .btn-extract {
    background: var(--accent);
    color: var(--accent-text);
    border-color: var(--accent);
  }

  .btn-extract:hover {
    opacity: 0.9;
  }
</style>
