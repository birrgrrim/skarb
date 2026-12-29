<script lang="ts">
	import { view } from '#lib/currency.svelte.js';
	import { addMoney, formatMoney, isNegative, negate } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { shareOf, type Spending } from '#lib/overview.js';

	interface Props {
		name: string;
		spending: Spending;
		total: string;
		/** False when there is nothing to compare with. */
		compare: boolean;
		color?: string;
	}
	let { name, spending, total, compare, color }: Props = $props();

	const money = (amount: string, plus = false) =>
		formatMoney(amount, view.currency, i18n.language, { whole: true, plus });
	let change = $derived(addMoney(spending.amount, negate(spending.previous)));
	let percent = $derived(Math.round(shareOf(spending.amount, total)));
</script>

<span class="flex min-w-0 flex-1 items-center gap-3">
	{#if color}<span class="size-3 shrink-0 rounded-sm" style:background={color}></span>{/if}
	<span class="min-w-0 flex-1">
		<span class={['block truncate', color && 'font-medium']}>{name}</span>
		<span class="block text-xs text-muted tabular-nums">{t('times', { count: String(spending.transactions) })}</span>
	</span>
	<span class="shrink-0 text-right tabular-nums">
		<span class={['block', color && 'font-medium']}>
			{money(spending.amount)}
			<span class="inline-block w-10 font-normal text-muted">{percent < 1 ? '<1' : percent}%</span>
		</span>
		{#if compare}
			<span class="block pr-11 text-xs text-muted">
				{Number(spending.previous) === 0 ? t('newSpending') : `${isNegative(change) ? '↓' : '↑'} ${money(change, true)}`}
			</span>
		{/if}
	</span>
</span>
