<script lang="ts">
  import { modsStore } from "../stores/mods";
  import { localeStore } from "../stores/locale";
  import { t } from "../i18n";
  import { refreshMods } from "../api";
  import ModCard from "./ModCard.svelte";
  import ModDetailsModal from "./ModDetailsModal.svelte";
  import { ArrowLeftRight, RotateCw } from "lucide-svelte";

  export let onSaveMods: ((data: Record<string, boolean>) => void) | undefined = undefined;

  let searchQuery = "";
  let selectedModForDetails: string | null = null;
  let isRefreshing = false;

  async function handleRefresh() {
    if (isRefreshing) return;
    isRefreshing = true;
    try {
      await refreshMods();
    } finally {
      setTimeout(() => {
        isRefreshing = false;
      }, 300);
    }
  }

  $: mods = $modsStore;

  $: enabledNames = new Set(mods.filter((mod) => mod.enabled || mod.always).map((mod) => mod.name));

  $: displayNames = new Map(mods.map((mod) => [mod.name, mod.display_name || mod.name]));

  $: conflictPairs = (() => {
    const seen = new Set<string>();
    const pairs: Array<[string, string]> = [];
    for (const mod of mods) {
      if (!enabledNames.has(mod.name)) continue;
      for (const other of mod.conflicts ?? []) {
        if (!enabledNames.has(other)) continue;
        const key = [mod.name, other].sort().join("|");
        if (seen.has(key)) continue;
        seen.add(key);
        pairs.push([displayNames.get(mod.name) || mod.name, displayNames.get(other) || other]);
      }
    }
    return pairs;
  })();

  $: conflictingNames = new Set(
    mods
      .filter((mod) => enabledNames.has(mod.name) && (mod.conflicts ?? []).some((other) => enabledNames.has(other)))
      .map((mod) => mod.name),
  );

  $: filteredMods = mods.filter((mod) => {
    const q = searchQuery.toLowerCase().trim();
    return (mod.display_name && mod.display_name.toLowerCase().includes(q)) || mod.name.toLowerCase().includes(q);
  });

  async function toggleMod(modName: string, enabled: boolean) {
    const updated = mods.map((m) => (m.name === modName ? { ...m, enabled } : m));
    modsStore.set(updated);

    const payload: Record<string, boolean> = {};
    updated.forEach((m) => (payload[m.name] = m.enabled));
    if (onSaveMods) {
      onSaveMods(payload);
    } else if (window.pywebview?.api?.set_mods) {
      try {
        await window.pywebview.api.set_mods(payload);
      } catch (err) {
        console.error("Failed to save mods:", err);
      }
    }
  }

  function openDetails(modName: string) {
    selectedModForDetails = modName;
  }

  function closeDetails() {
    selectedModForDetails = null;
  }
</script>

<div class="mod-grid-container">
  <div class="grid-toolbar">
    <div class="toolbar-title">
      <h3>{$t("title_mods")}</h3>
    </div>
    <div class="toolbar-controls">
      <button class="refresh-btn" class:refreshing={isRefreshing} on:click={handleRefresh} title={$t("button_refresh")}>
        <span class="refresh-icon" class:spin={isRefreshing}>
          <RotateCw size={13} />
        </span>
        {$t("button_refresh")}
      </button>
      <div class="search-box">
        <input type="text" placeholder={$t("placeholder_search_mods")} bind:value={searchQuery} />
        {#if searchQuery}
          <button on:click={() => (searchQuery = "")}>
            {$t("button_clear")}
          </button>
        {/if}
      </div>
    </div>
  </div>

  {#if conflictPairs.length > 0}
    <div class="conflict-banner">
      <span class="conflict-title">{$t("conflicts_detected")}</span>
      {#each conflictPairs as pair}
        <span class="conflict-pair">
          {pair[0]}
          <ArrowLeftRight size={11} />
          {pair[1]}
        </span>
      {/each}
      <span class="conflict-hint">{$t("conflicts_hint")}</span>
    </div>
  {/if}

  <div class="mod-grid">
    {#each filteredMods as mod (mod.name)}
      <ModCard
        name={mod.name}
        displayName={mod.display_name}
        enabled={mod.enabled}
        always={mod.always}
        untickable={mod.untickable}
        preview={mod.preview}
        conflict={conflictingNames.has(mod.name)}
        ontoggle={(value) => toggleMod(mod.name, value)}
        onDetails={openDetails}
      />
    {/each}
  </div>

  <ModDetailsModal modName={selectedModForDetails} onClose={closeDetails} />
</div>

<style>
  .mod-grid-container {
    display: flex;
    flex-direction: column;
    height: 100%;
    overflow: hidden;
  }

  .grid-toolbar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    height: 38px;
    padding: 0 8px;
    border-bottom: 1px solid var(--border-color);
    font-size: 13px;
    box-sizing: border-box;
  }

  .toolbar-title {
    display: flex;
    align-items: center;
  }

  .toolbar-title h3 {
    margin: 0;
    font-size: 14px;
    font-weight: bold;
    line-height: 1;
    display: flex;
    align-items: center;
  }

  .toolbar-controls {
    display: flex;
    gap: 8px;
    align-items: center;
  }

  .refresh-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 4px;
    height: 24px;
    padding: 0 8px;
    border: 1px solid var(--btn-border);
    background: var(--btn-bg);
    color: var(--btn-text);
    font-size: 12px;
    cursor: pointer;
    line-height: 1;
    box-sizing: border-box;
  }

  .refresh-btn:hover {
    background: var(--btn-hover-bg);
    border-color: var(--btn-hover-border);
  }

  .refresh-btn:active {
    background: var(--btn-active-bg);
    color: var(--btn-active-text);
  }

  .refresh-icon {
    display: inline-flex;
    transform-origin: center;
  }

  .refresh-icon.spin {
    animation: spin 0.6s linear infinite;
  }

  @keyframes spin {
    100% {
      transform: rotate(360deg);
    }
  }

  .search-box {
    display: flex;
    align-items: center;
    gap: 4px;
  }

  .search-box input {
    height: 24px;
    padding: 0 8px;
    border: 1px solid var(--input-border);
    background: var(--input-bg);
    color: var(--input-text);
    font-size: 13px;
    box-sizing: border-box;
  }

  .search-box button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    height: 24px;
    padding: 0 8px;
    border: 1px solid var(--btn-border);
    background: var(--btn-bg);
    color: var(--btn-text);
    cursor: pointer;
    line-height: 1;
    box-sizing: border-box;
  }

  .search-box button:active {
    background: var(--btn-active-bg);
    color: var(--btn-active-text);
  }

  .conflict-banner {
    display: flex;
    align-items: baseline;
    flex-wrap: wrap;
    gap: 8px;
    padding: 5px 8px;
    border-bottom: 1px solid var(--border-color);
    border-left: 4px solid var(--log-error);
    background: var(--bg-secondary);
    font-size: 12px;
    flex-shrink: 0;
  }

  .conflict-title {
    font-weight: bold;
    color: var(--log-error);
  }

  .conflict-pair {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    font-weight: bold;
  }

  .conflict-hint {
    color: var(--text-secondary);
  }

  .mod-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
    align-content: start;
    gap: 8px;
    padding: 8px;
    overflow-y: auto;
    flex: 1;
  }
</style>
