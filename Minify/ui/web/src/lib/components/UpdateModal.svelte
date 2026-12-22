<script lang="ts">
  import { onMount, onDestroy } from "svelte";
  import { ArrowRight, CircleAlert, X } from "lucide-svelte";
  import type { UpdateInfo, DownloadItem } from "../types";
  import { t } from "../i18n";
  import { LATEST_RELEASE_PAGE } from "../updater";
  import { renderMarkdown } from "../markdown";

  export let isOpen: boolean = false;
  export let updateInfo: UpdateInfo | null = null;
  export let downloads: DownloadItem[] = [];
  export let onIgnore: (version: string) => void;
  export let onClose: () => void;

  let isDownloading = false;
  let downloadStatus: "idle" | "downloading" | "finished" | "error" = "idle";
  let downloadedBytes = 0;
  let totalBytes = 0;
  let errorMessage = "";

  $: updateDownload = downloads.find((d) => d.id === "app-update");

  $: if (updateDownload) {
    isDownloading = true;
    downloadedBytes = updateDownload.downloaded_bytes;
    totalBytes = updateDownload.total_bytes;
    if (updateDownload.status === "finished") {
      downloadStatus = "finished";
    } else if (updateDownload.status === "error") {
      downloadStatus = "error";
      errorMessage = updateDownload.error || "Download failed";
    }
  }

  // What will actually land on disk. The running download's own name wins - it is
  // the pack zip when the pack applies and the setup otherwise - and only before
  // it starts does the precomputed target stand in for it.
  $: usingPack = Boolean(updateInfo?.updatePackUrl);
  $: targetName =
    updateDownload?.name ||
    (usingPack ? updateInfo?.updatePackName : undefined) ||
    updateInfo?.downloadName ||
    getFileName(updateInfo?.downloadUrl || "") ||
    "";
  $: targetSize =
    totalBytes > 0 ? totalBytes : usingPack ? updateInfo?.updatePackSize : updateInfo?.downloadSize;
  $: targetHint = !updateInfo
    ? ""
    : updateInfo.installKind === "portable"
      ? $t("update_portable_hint")
      : usingPack
        ? $t("update_pack_hint")
        : updateInfo.installKind === "installed"
          ? $t("update_setup_hint")
          : "";
  $: bodyHtml = updateInfo?.body ? renderMarkdown(updateInfo.body) : "";
  $: percent = getPercent(downloadedBytes, totalBytes);

  function formatMB(bytes: number): string {
    if (!bytes || bytes < 0) return "0 MB";
    if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2).replace(/\.?0+$/, "")} MB`;
  }

  function getPercent(downloaded: number, total: number): number {
    if (!total || total <= 0) return 0;
    return Math.min(100, Math.round((downloaded / total) * 100));
  }

  function getFileName(url: string): string | null {
    try {
      const parsed = new URL(url);
      const parts = parsed.pathname.split("/");
      return parts[parts.length - 1] || null;
    } catch {
      return null;
    }
  }

  async function handleStartDownload() {
    if (!updateInfo) return;
    const url = updateInfo.downloadUrl || updateInfo.releaseUrl;
    if (!url) return;

    isDownloading = true;
    downloadStatus = "downloading";
    downloadedBytes = 0;
    totalBytes = 0;
    errorMessage = "";

    const api = window.pywebview?.api;
    if (api?.perform_update) {
      try {
        const handled = await api.perform_update(
          url,
          updateInfo.downloadSha256,
          updateInfo.updatePackUrl,
          updateInfo.updatePackSha256,
          updateInfo.updatePackFrom,
          updateInfo.updatePackTo,
        );
        if (!handled) {
          downloadStatus = "idle";
          isDownloading = false;
          onClose();
          return;
        }
      } catch (err: any) {
        console.error("perform_update failed:", err);
        downloadStatus = "error";
        errorMessage = err?.message || "Failed to start update";
      }
    } else {
      // No updater in this build (a browser, or a preview): the file is on the releases
      // page of this repository, not on the site of the project it came from.
      window.open(LATEST_RELEASE_PAGE, "_blank");
      downloadStatus = "idle";
      isDownloading = false;
      onClose();
    }
  }

  function handleIgnore() {
    if (!updateInfo) return;
    onIgnore(updateInfo.version);
  }

  function handleCloseModal() {
    onClose();
  }

  function handleKeydown(e: KeyboardEvent) {
    if (!isOpen) return;
    if (e.key === "Escape" && !isDownloading) {
      handleCloseModal();
    }
  }

  onMount(() => {
    window.addEventListener("keydown", handleKeydown);
  });

  onDestroy(() => {
    window.removeEventListener("keydown", handleKeydown);
  });
</script>

{#if isOpen && updateInfo}
  <!-- svelte-ignore a11y-click-events-have-key-events -->
  <!-- svelte-ignore a11y-no-static-element-interactions -->
  <div
    class="modal-backdrop"
    on:click|self={() => {
      if (!isDownloading) handleCloseModal();
    }}
  >
    <div class="modal-card">
      <div class="modal-header">
        <div class="header-title-group">
          <h3>{$t("title_update_available")}</h3>
          <span class="badge">v{updateInfo.version}</span>
        </div>
        {#if !isDownloading}
          <button
            class="close-btn"
            type="button"
            on:click={handleCloseModal}
            title={$t("button_close")}
            aria-label={$t("button_close")}
          >
            <X size={14} />
          </button>
        {/if}
      </div>

      <div class="modal-body">
        <p class="modal-text">
          {$t("modal_update_message")}
        </p>

        <div class="version-box">
          <div class="version-col">
            <span class="version-label">{$t("label_current_version")}</span>
            <span class="version-value">v{updateInfo.currentVersion}</span>
          </div>
          <span class="version-arrow"><ArrowRight size={14} /></span>
          <div class="version-col">
            <span class="version-label">{$t("label_new_version")}</span>
            <span class="version-value new-version">v{updateInfo.version}</span>
          </div>
        </div>

        {#if targetHint}
          <p class="target-hint">
            {targetHint}{#if targetSize} · {formatMB(targetSize)}{/if}
          </p>
        {/if}

        {#if isDownloading}
          <div class="download-section">
            <div class="download-info">
              <span class="download-name">{targetName}</span>
              <span class="download-numbers">
                {#if totalBytes > 0}
                  {formatMB(downloadedBytes)} / {formatMB(totalBytes)} ({percent}%)
                {:else}
                  {formatMB(downloadedBytes)}
                {/if}
              </span>
            </div>

            <div class="progress-bar-bg">
              {#if totalBytes > 0}
                <div class="progress-bar-fill" style="width: {percent}%"></div>
              {:else}
                <div class="progress-bar-fill indeterminate"></div>
              {/if}
            </div>

            {#if downloadStatus === "finished"}
              <div class="status-msg finished">
                {$t("msg_download_complete_launching")}
              </div>
            {:else if downloadStatus === "error"}
              <div class="status-msg error">
                <CircleAlert size={12} />
                <span>{errorMessage}</span>
              </div>
            {/if}
          </div>
        {/if}

        {#if updateInfo.body}
          <div class="changelog-container">
            <span class="changelog-label">{$t("label_release_notes")}</span>
            <div class="changelog-box">
              {@html bodyHtml}
            </div>
          </div>
        {/if}
      </div>

      <div class="modal-footer">
        {#if !isDownloading}
          <button class="btn btn-cancel" on:click={handleIgnore}>
            {$t("button_ignore_version")}
          </button>

          <div class="action-controls">
            <button class="btn btn-cancel" on:click={handleCloseModal}>{$t("button_later")}</button>
            <button class="btn btn-yes" on:click={handleStartDownload}
              >{$t("button_update_now")}{#if targetSize} · {formatMB(targetSize)}{/if}</button
            >
          </div>
        {:else if downloadStatus === "downloading"}
          <div class="status-msg-running">
            {totalBytes > 0
              ? `${formatMB(downloadedBytes)} / ${formatMB(totalBytes)}`
              : $t("status_downloading")}
          </div>
          <div class="action-controls">
            <button class="btn btn-yes" disabled
              >{totalBytes > 0 ? `${percent}%` : $t("status_downloading")}</button
            >
          </div>
        {:else if downloadStatus === "finished"}
          <div class="status-msg finished">{$t("status_launching_installer")}</div>
          <div class="action-controls">
            <button class="btn btn-yes" disabled>{$t("status_closing")}</button>
          </div>
        {:else if downloadStatus === "error"}
          <button class="btn btn-cancel" on:click={handleCloseModal}>{$t("button_close")}</button>
          <div class="action-controls">
            <button class="btn btn-yes" on:click={handleStartDownload}>{$t("button_retry")}</button>
          </div>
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
    z-index: 10001;
  }

  .modal-card {
    width: 560px;
    max-width: 92vw;
    max-height: 88vh;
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

  .header-title-group {
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .modal-header h3 {
    font-size: 14px;
    font-weight: bold;
    margin: 0;
  }

  .badge {
    font-size: 11px;
    padding: 2px 6px;
    background: var(--accent);
    color: var(--accent-text);
    font-weight: bold;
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
    gap: 14px;
    overflow-y: auto;
  }

  .modal-text {
    font-size: 13px;
    color: var(--text-primary);
    line-height: 1.4;
    margin: 0;
  }

  .version-box {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 16px;
    padding: 10px 14px;
    background: var(--bg-secondary);
    border: 1px solid var(--border-color);
  }

  .version-col {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 2px;
  }

  .version-label {
    font-size: 11px;
    text-transform: uppercase;
    color: var(--text-secondary);
  }

  .version-value {
    font-size: 13px;
    font-weight: bold;
    font-family: monospace;
  }

  .new-version {
    color: var(--accent);
  }

  .version-arrow {
    display: inline-flex;
    color: var(--text-secondary);
  }

  .target-hint {
    font-size: 11px;
    color: var(--text-secondary);
    text-align: center;
    margin: 0;
  }

  .changelog-container {
    display: flex;
    flex-direction: column;
    gap: 6px;
  }

  .changelog-label {
    font-size: 11px;
    font-weight: bold;
    text-transform: uppercase;
    color: var(--text-secondary);
  }

  .changelog-box {
    max-height: 230px;
    overflow-y: auto;
    padding: 10px 12px;
    font-size: 12px;
    line-height: 1.45;
    word-break: break-word;
    background: var(--bg-primary);
    border: 1px solid var(--border-color);
    color: var(--text-primary);
  }

  .changelog-box :global(h1) {
    font-size: 15px;
    margin: 10px 0 6px;
  }
  .changelog-box :global(h2) {
    font-size: 14px;
    margin: 10px 0 6px;
  }
  .changelog-box :global(h3) {
    font-size: 13px;
    margin: 8px 0 4px;
  }
  .changelog-box :global(h4),
  .changelog-box :global(h5),
  .changelog-box :global(h6) {
    font-size: 12px;
    margin: 8px 0 4px;
  }
  .changelog-box :global(p) {
    margin: 6px 0;
  }
  .changelog-box :global(ul),
  .changelog-box :global(ol) {
    margin: 6px 0;
    padding-left: 20px;
  }
  .changelog-box :global(li) {
    margin: 3px 0;
  }
  .changelog-box :global(code) {
    background: var(--bg-secondary);
    padding: 0 4px;
    font-family: monospace;
    font-size: 11px;
  }
  .changelog-box :global(pre) {
    background: var(--bg-secondary);
    padding: 8px;
    overflow-x: auto;
    margin: 6px 0;
  }
  .changelog-box :global(pre code) {
    background: none;
    padding: 0;
  }
  .changelog-box :global(a) {
    color: var(--accent);
  }
  .changelog-box :global(blockquote) {
    border-left: 3px solid var(--border-color);
    margin: 6px 0;
    padding-left: 8px;
    color: var(--text-secondary);
  }
  .changelog-box :global(hr) {
    border: none;
    border-top: 1px solid var(--border-color);
    margin: 10px 0;
  }

  .download-section {
    display: flex;
    flex-direction: column;
    gap: 8px;
    padding: 12px;
    background: var(--bg-secondary);
    border: 1px solid var(--border-color);
  }

  .download-info {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    font-size: 12px;
    font-weight: bold;
  }

  .download-name {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .download-numbers {
    font-family: monospace;
    font-size: 11px;
    color: var(--text-secondary);
    white-space: nowrap;
  }

  .progress-bar-bg {
    height: 8px;
    background: var(--bg-primary);
    border: 1px solid var(--border-color);
    width: 100%;
    overflow: hidden;
  }

  .progress-bar-fill {
    height: 100%;
    background: var(--accent);
    transition: width 0.1s linear;
  }

  .progress-bar-fill.indeterminate {
    width: 40%;
    transition: none;
    animation: indeterminate-slide 1.2s ease-in-out infinite;
  }

  @keyframes indeterminate-slide {
    0% {
      margin-left: 0;
    }
    50% {
      margin-left: 60%;
    }
    100% {
      margin-left: 0;
    }
  }

  .status-msg {
    font-size: 12px;
    font-weight: bold;
    margin-top: 2px;
  }

  .status-msg-running {
    font-size: 11px;
    color: var(--text-secondary);
    font-style: italic;
  }

  .status-msg.finished {
    color: var(--accent);
  }

  .status-msg.error {
    display: flex;
    align-items: center;
    gap: 4px;
    color: var(--log-error);
  }

  .modal-footer {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    padding: 8px 12px;
    border-top: 1px solid var(--border-color);
    background: var(--modal-bg);
  }

  .action-controls {
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    height: 26px;
    padding: 0 14px;
    border: 1px solid var(--btn-border);
    background: var(--btn-bg);
    color: var(--btn-text);
    font-size: 12px;
    font-weight: bold;
    cursor: pointer;
    white-space: nowrap;
  }

  .btn:disabled {
    opacity: 0.6;
    cursor: not-allowed;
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
