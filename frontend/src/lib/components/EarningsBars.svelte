<script lang="ts">
	import type { MonthEarnings } from '#lib/api/index.js';
	import { view } from '#lib/currency.svelte.js';
	import { formatMoney, isNegative } from '#lib/format.js';
	import { i18n } from '#lib/i18n.svelte.js';
	import { formatPeriod } from '#lib/period.js';

	let { months }: { months: MonthEarnings[] } = $props();

	// Only for drawing, so floats are fine.
	let highest = $derived(Math.max(0, ...months.map((m) => Number(m.total))));
	let lowest = $derived(Math.min(0, ...months.map((m) => Number(m.total))));
	const height = (amount: string) => (Math.abs(Number(amount)) / (highest - lowest || 1)) * 100;
	let zero = $derived((highest / (highest - lowest || 1)) * 100);
	const label = (row: MonthEarnings) =>
		`${formatPeriod(row.month.slice(0, 7), i18n.language)}: ${formatMoney(row.total, view.currency, i18n.language, { whole: true, plus: true })}`;
</script>

<!-- The table below has the same numbers. -->
<div class="relative flex h-40 gap-0.5 sm:gap-1" aria-hidden="true">
	<div class="absolute inset-x-0 border-t border-line" style:top="{zero}%"></div>
	{#each months as row (row.month)}
		<div class="group relative h-full min-w-0 flex-1" title={label(row)}>
			<span
				class={[
					'absolute inset-x-0 mx-auto max-w-8 opacity-80 group-hover:opacity-100',
					isNegative(row.total) ? 'rounded-b bg-danger' : 'rounded-t bg-income'
				]}
				style:height="{height(row.total)}%"
				style:top="{isNegative(row.total) ? zero : zero - height(row.total)}%"
			></span>
		</div>
	{/each}
</div>
