<script lang="ts">
	import type { NetWorth } from '#lib/api/index.js';
	import { signedBar } from '#lib/bars.js';
	import MonthBars from '#lib/components/MonthBars.svelte';
	import { view } from '#lib/currency.svelte.js';
	import { addMoney, formatMoney, formatShortDay, isNegative, negate, symbolOf } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';

	interface Props {
		worth: NetWorth;
		/** The rest of the page leaves out what someone else pays back. Here it always counts. */
		hidesReimbursed: boolean;
		range: { from: string; to: string };
		onselect: (month: string) => void;
	}
	let { worth, hidesReimbursed, range, onselect }: Props = $props();

	const money = (amount: string, plus = false) => formatMoney(amount, view.currency, i18n.language, { whole: true, plus });
	const isZero = (amount: string) => !/[1-9]/.test(amount);
	let change = $derived(addMoney(worth.closing, negate(worth.opening)));
	let reasons = $derived(
		[
			{ label: t('earned'), amount: worth.earned },
			{ label: t(hidesReimbursed ? 'spentWithReimbursed' : 'spent'), amount: negate(worth.spent) },
			{ label: t('gainedOnInvestments'), amount: worth.gained },
			{ label: t('ratesAndChecks'), amount: worth.other }
		].filter(({ amount }) => !isZero(amount))
	);
	let parts = $derived(
		[
			{ label: t('worthMoney'), amount: worth.parts.money, href: '/accounts' },
			{ label: t('worthInvestments'), amount: worth.parts.investments, href: '/investments' },
			{ label: t('owedToMe'), amount: worth.parts.owed_to_me, href: '/debts' },
			{ label: t('iOwe'), amount: worth.parts.owed, href: '/debts' }
		].filter(({ amount }) => !isZero(amount))
	);
	let amounts = $derived(parts.map(({ amount }) => amount));
</script>

<section class="card mb-4 p-4 tabular-nums">
	<h2 class="text-sm text-muted">{t('worthOn', { date: formatShortDay(worth.date_to, i18n.language) })}</h2>
	<p class="flex flex-wrap items-baseline gap-x-3">
		<span class={['text-2xl font-semibold', isNegative(worth.closing) && 'text-danger']}>{money(worth.closing)}</span>
		<span class={['text-sm', isNegative(change) ? 'text-danger' : 'text-income']}>
			{t('worthChange', { amount: money(change, true), date: formatShortDay(worth.date_from, i18n.language) })}
		</span>
	</p>
	<div class="mt-4 grid items-start gap-x-8 gap-y-6 sm:grid-cols-2">
		<div>
			<ul class="text-sm">
				{#each parts as { label, amount, href } (label)}
					<li>
						<a {href} class="block py-1.5 hover:opacity-80">
							<span class="flex justify-between gap-3">
								<span>{label}</span>
								<span class={isNegative(amount) ? 'text-danger' : ''}>{money(amount)}</span>
							</span>
							<span class="relative mt-1 block h-2" aria-hidden="true">
								<span class="absolute -inset-y-1 border-l border-line" style:left="{signedBar('0.00', amounts).left}%"></span>
								<span class={['absolute inset-y-0 rounded-sm', isNegative(amount) ? 'bg-danger/60' : 'bg-accent']} style:left="{signedBar(amount, amounts).left}%" style:width="{signedBar(amount, amounts).width}%"></span>
							</span>
						</a>
					</li>
				{/each}
			</ul>
			{#if reasons.length}
				<h3 class="mt-4 text-sm text-muted">{t('whyChanged')}</h3>
				<dl class="text-sm">
					{#each reasons as { label, amount } (label)}
						<div class="flex justify-between gap-3 py-1">
							<dt>{label}</dt>
							<dd>{money(amount, true)}</dd>
						</div>
					{/each}
				</dl>
			{/if}
		</div>
		<div>
			<h3 class="mb-2 text-sm text-muted">{t('valueByMonths', { currency: symbolOf(view.currency) })}</h3>
			<MonthBars months={worth.months} currency={view.currency} from={range.from} to={range.to} {onselect} />
		</div>
	</div>
	<p class="mt-3 text-xs text-muted">{t('worthNote')}</p>
</section>
