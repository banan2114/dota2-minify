<script lang="ts">
  import { Check, Loader, Minus, X } from "lucide-svelte";
  import { onDestroy } from "svelte";
  import { t } from "../i18n";
  import type { PatchStep } from "../types";

  /** The step list from `core.steps`, newest snapshot. */
  export let steps: PatchStep[] = [];

  // A snapshot arrives when a step starts and when it ends, and no sooner: the time a
  // step has been running is only worth anything if it keeps moving between the two, so
  // the component ticks on its own and restarts from the number the backend sent.
  // `now` is handed to the formatters in the template rather than read inside them:
  // Svelte re-renders an expression when a variable the expression mentions changes, and
  // a call to a function that reads `now` on its own is not a mention - which is how the
  // running step sat on 0.0s for fifteen seconds.
  let now = Date.now();
  let receivedAt = Date.now();
  let timer: ReturnType<typeof setInterval> | undefined;

  $: receivedAt = steps.length ? Date.now() : receivedAt;
  $: running = steps.some((step) => step.state === "running");
  $: if (running) startTicking();
  else stopTicking();

  function startTicking() {
    if (timer === undefined) timer = setInterval(() => (now = Date.now()), 500);
  }

  function stopTicking() {
    if (timer !== undefined) {
      clearInterval(timer);
      timer = undefined;
    }
  }

  onDestroy(stopTicking);

  $: visible = steps.some((step) => step.state !== "pending");
  $: current = steps.find((step) => step.state === "running");
  $: finished = steps.filter((step) => step.state === "done").length;
  $: total = steps.length ? steps[0].total : 0;

  function seconds(step: PatchStep, at: number): number {
    if (step.state !== "running") return step.elapsed;
    return step.elapsed + (at - receivedAt) / 1000;
  }

  function clock(step: PatchStep, at: number): string {
    const value = Math.max(seconds(step, at), 0);
    return value < 10 ? `${value.toFixed(1)}s` : `${Math.round(value)}s`;
  }

  function label(step: PatchStep): string {
    return $t(`step_${step.id}`);
  }
</script>

{#if visible}
  <div class="step-strip" class:complete={!running}>
    <div class="step-summary">
      {#if current}
        <span class="summary-count">{$t("steps_progress", [current.index + 1, total])}</span>
        <span class="summary-current">{label(current)}</span>
      {:else}
        <span class="summary-count">{$t("steps_progress", [finished, total])}</span>
      {/if}
    </div>

    <ol class="step-list">
      {#each steps as step (step.id)}
        <li
          class="step"
          class:running={step.state === "running"}
          class:muted={step.state === "pending" || step.state === "skipped"}
          class:stopped={step.state === "stopped"}
          title={label(step)}
        >
          <span class="marker" class:spinning={step.state === "running"} aria-hidden="true">
            {#if step.state === "done"}
              <Check size={12} strokeWidth={3} />
            {:else if step.state === "running"}
              <Loader size={12} />
            {:else if step.state === "stopped"}
              <X size={12} strokeWidth={3} />
            {:else}
              <Minus size={12} />
            {/if}
          </span>
          <span class="step-label">{label(step)}</span>
          {#if step.state === "running" || step.state === "done"}
            <span class="step-time">{clock(step, now)}</span>
          {/if}
        </li>
      {/each}
    </ol>
  </div>
{/if}

<style>
  .step-strip {
    display: flex;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
    padding: 5px 8px;
    border-bottom: 1px solid var(--border-color);
    background: var(--bg-secondary);
    color: var(--text-primary);
    font-size: 12px;
    flex: 0 0 auto;
  }

  .step-summary {
    display: flex;
    align-items: baseline;
    gap: 6px;
    min-width: 0;
  }

  .summary-count {
    color: var(--text-muted);
    font-size: 11px;
    white-space: nowrap;
  }

  .summary-current {
    font-weight: bold;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .step-list {
    display: flex;
    align-items: center;
    gap: 4px;
    flex-wrap: wrap;
    list-style: none;
    margin: 0;
    padding: 0;
  }

  .step {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 1px 6px 1px 4px;
    border: 1px solid transparent;
    line-height: 1.4;
    white-space: nowrap;
  }

  .step.muted {
    color: var(--text-muted);
  }

  .step.running {
    border-color: var(--accent-ink);
    color: var(--accent-ink);
    font-weight: bold;
  }

  .step.stopped {
    color: var(--log-error);
  }

  .marker {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 14px;
    height: 14px;
  }

  .marker.spinning {
    animation: spin 1s linear infinite;
  }

  @keyframes spin {
    100% {
      transform: rotate(360deg);
    }
  }

  .step-time {
    color: var(--text-muted);
    font-size: 10px;
    font-variant-numeric: tabular-nums;
  }
</style>
