<script lang="ts">
	import type { CashFlow } from '#lib/api/index.js';
	import FlowCard from '#lib/components/FlowCard.svelte';
	import { view } from '#lib/currency.svelte.js';
	import { addMoney, formatMoney, formatShortDay, negate } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';

	interface Props {
		flow: CashFlow;
		/** Otherwise reimbursed expenses have a line of their own. */
		withReimbursed: boolean;
		range: { from: string; to: string };
		/** The period has not ended. */
		ongoing: boolean;
		/** How spending compares with the previous period. */
		comparison: string;
	}
	let { flow, withReimbursed, range, ongoing, comparison }: Props = $props();

	const money = (amount: string, plus = false) =>
		formatMoney(amount, view.currency, i18n.language, { whole: true, plus });
	const isZero = (amount: string) => /^-?0\.00$/.test(amount);
	const day = (date: string) => formatShortDay(date, i18n.language);

	let spent = $derived(withReimbursed ? addMoney(flow.spent, flow.reimbursed) : flow.spent);
	let steps = $derived([
		{ key: 'opening', label: t('flowOpening', { date: day(range.from) }), amount: flow.opening, step: false, tone: '' },
		{ key: 'earned', label: t('earned'), amount: flow.earned, step: true, tone: 'text-income' },
		{ key: 'spent', label: t('spent'), amount: negate(spent), step: true, tone: '' },
		{ key: 'invested', label: t('invested'), amount: negate(flow.invested), step: true, tone: '' },
		{
			key: 'closing',
			label: ongoing ? t('flowNow') : t('flowClosing', { date: day(range.to) }),
			amount: flow.closing,
			step: false,
			tone: ''
		}
	]);
	let others = $derived(
		[
			{ label: t('flowDebts'), amount: negate(flow.debts) },
			{ label: t('flowReimbursed'), amount: withReimbursed ? '0.00' : negate(flow.reimbursed) },
			{ label: t('flowOther'), amount: flow.other }
		].filter(({ amount }) => !isZero(amount))
	);
</script>

<FlowCard {steps}>
	{#if comparison}<p class="mt-3 text-sm text-muted">{t('spent')}: {comparison}</p>{/if}
	{#if others.length}
		<p class="mt-1 text-sm text-muted">
			{t('flowAlso')}
			{others.map(({ label, amount }) => `${label} ${money(amount, true)}`).join(' · ')}
		</p>
	{/if}
</FlowCard>
