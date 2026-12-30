<script lang="ts">
	import { formatMoney, isNegative } from '#lib/format.js';
	import { i18n } from '#lib/i18n.svelte.js';
	import { formatPeriod } from '#lib/period.js';

	interface Props {
		/** The first day of a month, and an amount that can be negative. */
		months: { month: string; amount: string }[];
		currency: string;
		/** Months inside the chosen period stand out. */
		from: string;
		to: string;
		onselect: (month: string) => void;
	}
	let { months, currency, from, to, onselect }: Props = $props();

	// Only for drawing, so floats are fine.
	let highest = $derived(Math.max(0, ...months.map((m) => Number(m.amount))));
	let lowest = $derived(Math.min(0, ...months.map((m) => Number(m.amount))));
	// Labels need room above the bars, and below them when some are negative.
	const HEIGHT = 144;
	const LABEL = 18;
	let scale = $derived((HEIGHT - (highest ? LABEL : 0) - (lowest ? LABEL : 0)) / (highest - lowest || 1));
	let above = $derived(highest ? highest * scale + LABEL : 0);
	// In thousands, so that labels of neighbouring bars do not collide.
	const compact = (amount: string) => {
		const thousands = Number(amount) / 1000;
		const maximumFractionDigits = Math.abs(thousands) < 10 ? 1 : 0;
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
			label: `${formatPeriod(row.month.slice(0, 7), i18n.language)}: ${formatMoney(row.amount, currency, i18n.language, { whole: true })}`,
			selected: row.month >= from && row.month <= to
		}))
	);
</script>

<ol class="flex gap-0.5 sm:gap-1">
	{#each bars as { month, amount, label, selected } (month)}
		<li class="min-w-0 flex-1">
			<button
				type="button"
				title={label}
				aria-label={label}
				aria-current={selected || undefined}
				onclick={() => onselect(month.slice(0, 7))}
				class="group flex w-full cursor-pointer flex-col items-center"
			>
				<span class="relative block w-full" style:height="{HEIGHT}px">
					<span class="absolute inset-x-0 border-t border-line" style:top="{lowest ? above : HEIGHT}px"></span>
					{#if /[1-9]/.test(amount)}
						<span
							class={['absolute inset-x-0 flex items-center', isNegative(amount) ? 'flex-col-reverse' : 'flex-col']}
							style:top={isNegative(amount) ? `${above}px` : undefined}
							style:bottom={isNegative(amount) ? undefined : `${HEIGHT - (lowest ? above : HEIGHT)}px`}
						>
							<!-- On a phone, long labels of neighbours would collide. -->
							<span class={['text-xs whitespace-nowrap tabular-nums', selected ? 'font-semibold text-ink' : 'text-muted', !selected && compact(amount).length > 3 && 'max-sm:invisible']}>{compact(amount)}</span>
							<span
								class={[
									'w-full max-w-6 group-hover:opacity-100',
									isNegative(amount) ? 'rounded-b bg-danger' : 'rounded-t bg-accent',
									!selected && 'opacity-40'
								]}
								style:height="{Math.abs(Number(amount)) * scale}px"
							></span>
						</span>
					{/if}
				</span>
				<span class={['pt-1 text-xs', selected ? 'font-semibold text-ink' : 'text-muted']}>{shortName(month)}</span>
			</button>
		</li>
	{/each}
</ol>
