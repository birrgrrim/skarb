<script lang="ts">
	import { formatMoney, isNegative, addMoney, negate } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { shareOf, type Spending } from '#lib/overview.js';

	interface Props {
		name: string;
		spending: Spending;
		highest: string;
		total: string;
		href: string;
		/** False when there is nothing to compare with. */
		compare: boolean;
		small?: boolean;
	}
	let { name, spending, highest, total, href, compare, small = false }: Props = $props();

	const money = (amount: string, plus = false) =>
		formatMoney(amount, 'UAH', i18n.language, { whole: true, plus });
	let change = $derived(addMoney(spending.amount, negate(spending.previous)));
	let percent = $derived(Math.round(shareOf(spending.amount, total)));
</script>

<a {href} class="block py-2 hover:opacity-80">
	<span class="flex items-baseline justify-between gap-3">
		<span class={['truncate', !small && 'font-medium']}>{name}</span>
		<span class={['shrink-0 tabular-nums', !small && 'font-medium']}>{money(spending.amount)}</span>
	</span>
	<span class={['my-1 block rounded-r bg-line/50', small ? 'h-1.5' : 'h-2.5']}>
		<span class="block h-full rounded-r bg-accent" style:width="{shareOf(spending.amount, highest)}%"></span>
	</span>
	<span class="flex justify-between gap-3 text-xs text-muted tabular-nums">
		<span>{percent < 1 ? '<1' : percent}% · {t('times', { count: String(spending.transactions) })}</span>
		{#if compare}
			<span>{Number(spending.previous) === 0 ? t('newSpending') : `${isNegative(change) ? '↓' : '↑'} ${money(change, true)}`}</span>
		{/if}
	</span>
</a>
