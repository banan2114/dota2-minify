<script lang="ts">
  import { AlertTriangle, X } from "lucide-svelte";
  import { t } from "../i18n";
  import type { UpdateFailure } from "../types";

  export let isOpen: boolean = false;
  export let failure: UpdateFailure | null = null;
  export let onRetry: () => void;
  export let onReleases: () => void;
  export let onDismiss: () => void;

  // The setup's log is English regardless of the interface language, so only the framing
  // around it is translated; the lines themselves are shown exactly as written.
  $: code = failure?.exit_code ?? null;
  $: detail =
    code === "missing"
      ? $t("update_failed_missing")
      : code === null
        ? $t("update_failed_never_ran")
        : code === 0
          ? $t("update_failed_unchanged", [failure?.current ?? ""])
          : $t("update_failed_exit", [String(code)]);
</script>

{#if isOpen && failure}
  <!-- svelte-ignore a11y-click-events-have-key-events -->
  <!-- svelte-ignore a11y-no-static-element-interactions -->
  <div class="modal-backdrop" on:click|self={onDismiss}>
    <div class="modal-card">
      <div class="modal-header">
        <h3 class="title">
          <AlertTriangle size={14} />
          {$t("title_update_failed")}
        </h3>
        <button class="close-btn" type="button" on:click={onDismiss} aria-label={$t("button_close")}>
          <X size={14} />
        </button>
      </div>

      <div class="modal-body">
        <p class="modal-text">{$t("msg_update_failed", [failure.current, failure.version])}</p>
        <p class="modal-text">{detail}</p>

        {#if failure.tail.length > 0}
          <div class="log-block">
            {#if failure.log}
              <div class="log-caption">{$t("update_failed_log", [failure.log])}</div>
            {/if}
            <pre class="log-tail">{failure.tail.join("\n")}</pre>
          </div>
        {/if}
      </div>

      <div class="modal-footer">
        <button class="btn btn-cancel" on:click={onReleases}>{$t("button_open_releases")}</button>
        {#if failure.can_retry}
          <button class="btn btn-yes" on:click={onRetry}>{$t("button_retry_update")}</button>
        {:else}
          <button class="btn btn-yes" on:click={onDismiss}>{$t("button_close")}</button>
        {/if}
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
    width: 560px;
    max-width: 92vw;
    max-height: 86vh;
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

  .title {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 14px;
    font-weight: bold;
    margin: 0;
    color: var(--log-warning);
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
    gap: 10px;
    overflow-y: auto;
  }

  .modal-text {
    font-size: 13px;
    color: var(--text-primary);
    line-height: 1.45;
    margin: 0;
  }

  .log-block {
    display: flex;
    flex-direction: column;
    gap: 4px;
  }

  .log-caption {
    font-size: 11px;
    color: var(--text-muted);
  }

  .log-tail {
    margin: 0;
    padding: 8px;
    max-height: 220px;
    overflow: auto;
    background: var(--terminal-bg);
    color: var(--terminal-text);
    border: 1px solid var(--border-color);
    font-family: monospace;
    font-size: 11px;
    line-height: 1.4;
    white-space: pre-wrap;
    word-break: break-all;
  }

  .modal-footer {
    display: flex;
    justify-content: flex-end;
    gap: 8px;
    padding: 8px 12px;
    border-top: 1px solid var(--border-color);
  }
</style>
