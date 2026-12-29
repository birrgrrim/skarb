<script lang="ts">
	import type { CashFlow } from '#lib/api/index.js';
	import { view } from '#lib/currency.svelte.js';
	import { addMoney, formatMoney, formatShortDay, isNegative, negate } from '#lib/format.js';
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

<section class="card mb-4 p-4 tabular-nums">
	<dl class="grid gap-x-4 gap-y-3 sm:grid-cols-5">
		{#each steps as { key, label, amount, step, tone } (key)}
			<div class={['flex items-baseline justify-between gap-3 sm:block', key === 'closing' && 'max-sm:border-t max-sm:border-line max-sm:pt-3']}>
				<dt class="text-sm text-muted">{label}</dt>
				<dd class={['text-xl font-semibold whitespace-nowrap', tone, !step && isNegative(amount) && 'text-danger']}>{money(amount, step)}</dd>
			</div>
		{/each}
	</dl>
	{#if comparison}<p class="mt-3 text-sm text-muted">{t('spent')}: {comparison}</p>{/if}
	{#if others.length}
		<p class="mt-1 text-sm text-muted">
			{t('flowAlso')}
			{others.map(({ label, amount }) => `${label} ${money(amount, true)}`).join(' · ')}
		</p>
	{/if}
</section>
