<script lang="ts">
	import PeriodPicker from '#lib/components/PeriodPicker.svelte';
	import { toIsoDate } from '#lib/format.js';
	import { t } from '#lib/i18n.svelte.js';
	import { parsePeriod, periodOf, periodRange, type PeriodKind } from '#lib/period.js';

	let { period, onchange }: { period: string; onchange: (period: string) => void } = $props();

	const KINDS: PeriodKind[] = ['month', 'quarter', 'year'];
	const today = toIsoDate(new Date());
	let kind = $derived(parsePeriod(period)?.kind);
	// Changing the length keeps the place: today if it is inside, otherwise the last month.
	function setKind(next: PeriodKind) {
		const { from, to } = periodRange(period);
		onchange(periodOf(next, today >= from && today <= to ? today : to));
	}
</script>

<div class="mb-4 flex flex-wrap items-center justify-between gap-3">
	<PeriodPicker {period} {onchange} />
	<div class="grid grid-cols-3 gap-1 rounded-lg border border-line bg-card p-1 max-sm:w-full">
		{#each KINDS as option (option)}
			<button
				type="button"
				aria-pressed={kind === option}
				onclick={() => setKind(option)}
				class="min-h-9 cursor-pointer rounded-md px-3 text-sm font-medium aria-pressed:bg-accent aria-pressed:text-accent-ink"
			>
				{t(option)}
			</button>
		{/each}
	</div>
</div>
