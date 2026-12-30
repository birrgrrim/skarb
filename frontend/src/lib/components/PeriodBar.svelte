<script lang="ts">
	import PeriodPicker from '#lib/components/PeriodPicker.svelte';
	import { toIsoDate } from '#lib/format.js';
	import { t } from '#lib/i18n.svelte.js';
	import { parsePeriod, periodOf, periodRange, type PeriodKind } from '#lib/period.js';

	interface Props {
		period: string;
		onchange: (period: string) => void;
		/** Where any dates are allowed: the chosen ones, or null while a whole period is shown. */
		dates?: { from: string; to: string } | null;
		ondates?: (dates: { from: string; to: string }) => void;
	}
	let { period, onchange, dates = null, ondates }: Props = $props();

	const KINDS: PeriodKind[] = ['month', 'quarter', 'year'];
	const today = toIsoDate(new Date());
	let kind = $derived(dates ? null : parsePeriod(period)?.kind);
	// Changing the length keeps the place: today if it is inside, otherwise the last month.
	function setKind(next: PeriodKind) {
		const { from, to } = periodRange(period);
		onchange(periodOf(next, today >= from && today <= to ? today : to));
	}
</script>

<div class="mb-4 flex flex-wrap items-center justify-between gap-3">
	{#if dates}
		<div class="flex items-center gap-2 max-sm:w-full">
			<input class="field" type="date" required aria-label={t('firstDay')} max={dates.to} value={dates.from} onchange={(event) => event.currentTarget.value && ondates?.({ from: event.currentTarget.value, to: dates.to })} />
			–
			<input class="field" type="date" required aria-label={t('lastDay')} min={dates.from} value={dates.to} onchange={(event) => event.currentTarget.value && ondates?.({ from: dates.from, to: event.currentTarget.value })} />
		</div>
	{:else}
		<PeriodPicker {period} {onchange} />
	{/if}
	<div class="grid auto-cols-fr grid-flow-col gap-1 rounded-lg border border-line bg-card p-1 max-sm:w-full">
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
		{#if ondates}
			<button
				type="button"
				aria-pressed={!!dates}
				onclick={() => ondates(periodRange(period))}
				class="min-h-9 cursor-pointer rounded-md px-3 text-sm font-medium whitespace-nowrap aria-pressed:bg-accent aria-pressed:text-accent-ink"
			>
				{t('ownDates')}
			</button>
		{/if}
	</div>
</div>
