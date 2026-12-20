<script lang="ts">
  import { t } from "../i18n";
  import { X } from "lucide-svelte";

  export let isOpen: boolean = false;
  export let onConfirm: (removeEverything: boolean) => void;
  export let onCancel: () => void;

  let removeEverything: boolean = false;

  function handleConfirm() {
    onConfirm(removeEverything);
  }

  function handleCancel() {
    removeEverything = false;
    onCancel();
  }
</script>

{#if isOpen}
  <!-- svelte-ignore a11y-click-events-have-key-events -->
  <!-- svelte-ignore a11y-no-static-element-interactions -->
  <div class="modal-backdrop" on:click|self={handleCancel}>
    <div class="modal-card">
      <div class="modal-header">
        <h3>{$t("title_uninstall_mods")}</h3>
        <button class="close-btn" type="button" on:click={handleCancel} aria-label={$t("button_close")}>
          <X size={14} />
        </button>
      </div>

      <div class="modal-body">
        <p class="modal-text">
          {$t("modal_uninstall_message")}
        </p>

        <label class="checkbox-label">
          <input type="checkbox" bind:checked={removeEverything} />
          <span>{$t("label_remove_everything")}</span>
        </label>
      </div>

      <div class="modal-footer">
        <button class="btn btn-cancel" on:click={handleCancel}>{$t("button_cancel")}</button>
        <button class="btn btn-yes" on:click={handleConfirm}>{$t("button_yes")}</button>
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
    width: 440px;
    max-width: 90vw;
    background: var(--modal-bg);
    border: 1px solid var(--modal-border);
    display: flex;
    flex-direction: column;
    color: var(--text-primary);
  }

  .modal-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 8px 12px;
    border-bottom: 1px solid var(--border-color);
    background: var(--modal-bg);
  }

  .modal-header h3 {
    font-size: 14px;
    font-weight: bold;
    margin: 0;
  }

  .close-btn {
    border: none;
    background: transparent;
    color: var(--text-primary);
    font-size: 14px;
    font-weight: bold;
    cursor: pointer;
    line-height: 1;
  }

  .modal-body {
    padding: 16px 12px;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }

  .modal-text {
    font-size: 13px;
    color: var(--text-primary);
    line-height: 1.4;
  }

  .checkbox-label {
    display: flex;
    align-items: flex-start;
    gap: 8px;
    font-size: 12px;
    color: var(--text-primary);
    cursor: pointer;
    user-select: none;
  }

  .checkbox-label input[type="checkbox"] {
    margin-top: 2px;
    cursor: pointer;
  }

  .modal-footer {
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: 8px;
    padding: 8px 12px;
    border-top: 1px solid var(--border-color);
    background: var(--modal-bg);
  }

  .btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    height: 26px;
    padding: 0 16px;
    border: 1px solid var(--btn-border);
    background: var(--btn-bg);
    color: var(--btn-text);
    font-size: 13px;
    font-weight: bold;
    cursor: pointer;
  }

  .btn-cancel:hover {
    background: var(--btn-hover-bg);
    border-color: var(--btn-hover-border);
  }

  .btn-cancel:active {
    background: var(--btn-active-bg);
    color: var(--btn-active-text);
  }

  .btn-yes {
    background: var(--accent);
    color: var(--accent-text);
    border-color: var(--accent);
  }
</style>
