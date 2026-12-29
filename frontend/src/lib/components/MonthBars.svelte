<script lang="ts">
	import type { MonthTotal } from '#lib/api/index.js';
	import { view } from '#lib/currency.svelte.js';
	import { formatMoney } from '#lib/format.js';
	import { i18n } from '#lib/i18n.svelte.js';
	import { shareOf } from '#lib/overview.js';
	import { formatPeriod } from '#lib/period.js';

	interface Props {
		months: MonthTotal[];
		/** Months inside the chosen period stand out. */
		from: string;
		to: string;
		onselect: (month: string) => void;
	}
	let { months, from, to, onselect }: Props = $props();

	let highest = $derived(String(Math.max(...months.map((m) => Number(m.spent)))));
	// In thousands, so that labels of neighbouring bars do not collide.
	const compact = (amount: string) => {
		const thousands = Number(amount) / 1000;
		const maximumFractionDigits = thousands < 10 ? 1 : 0;
		return new Intl.NumberFormat(i18n.language, { maximumFractionDigits }).format(thousands);
	};
	const shortName = (month: string) =>
		new Intl.DateTimeFormat(i18n.language, { month: 'short' })
			.format(new Date(Number(month.slice(0, 4)), Number(month.slice(5, 7)) - 1, 1))
			.replace('.', '')
			.slice(0, 3);
	let bars = $derived(
		months.map((row) => ({
			...row,
			label: `${formatPeriod(row.month.slice(0, 7), i18n.language)}: ${formatMoney(row.spent, view.currency, i18n.language, { whole: true })}`,
			selected: row.month >= from && row.month <= to
		}))
	);
</script>

<ol class="flex gap-0.5 sm:gap-1">
	{#each bars as { month, spent, label, selected } (month)}
		<li class="min-w-0 flex-1">
			<button
				type="button"
				title={label}
				aria-label={label}
				aria-current={selected || undefined}
				onclick={() => onselect(month.slice(0, 7))}
				class="group flex w-full cursor-pointer flex-col items-center"
			>
				<span class="flex h-36 w-full flex-col items-center justify-end border-b border-line">
					{#if Number(spent) > 0}
						<span class={['text-xs tabular-nums', selected ? 'font-semibold text-ink' : 'text-muted']}>{compact(spent)}</span>
						<span
							class={['w-full max-w-6 rounded-t group-hover:opacity-100', selected ? 'bg-accent' : 'bg-accent opacity-40']}
							style:height="{shareOf(spent, highest) * 0.85}%"
						></span>
					{/if}
				</span>
				<span class={['pt-1 text-xs', selected ? 'font-semibold text-ink' : 'text-muted']}>{shortName(month)}</span>
			</button>
		</li>
	{/each}
</ol>
