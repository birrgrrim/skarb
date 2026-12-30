<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { getDebts, type DebtRead, type DebtReport } from '#lib/api/index.js';
	import { books } from '#lib/books.svelte.js';
	import FlowCard from '#lib/components/FlowCard.svelte';
	import MonthBars from '#lib/components/MonthBars.svelte';
	import PeriodBar from '#lib/components/PeriodBar.svelte';
	import { view } from '#lib/currency.svelte.js';
	import { absolute, addMoney, formatDayWithYear, formatMoney, formatPercent, formatShortDay, isNegative, negate, symbolOf, toIsoDate } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { paidShare } from '#lib/loan.js';
	import { historyPeriod } from '#lib/period.js';
	import { unwrap } from '#lib/request.js';

	const today = toIsoDate(new Date());
	let { period, range, last } = $derived(historyPeriod(page.url, today));
	const setPeriod = (next: string) => goto(`/debts?month=${next}`, { replace: true, reset: false });

	let loaded = $state.raw<{ currency: string; report: DebtReport } | null>(null);
	let problem = $state('');
	let latestRequest = 0;
	async function load() {
		const request = ++latestRequest;
		const currency = view.currency;
		try {
			const report = await unwrap(getDebts({ query: { date_from: range.from, date_to: range.to, last, currency } }));
			if (request !== latestRequest) return;
			loaded = { currency, report };
			problem = '';
		} catch (error) {
			if (request === latestRequest) problem = error instanceof Error ? error.message : String(error);
		}
	}
	$effect(() => {
		load();
	});

	let report = $derived(loaded?.currency === view.currency ? loaded.report : null);
	let mine = $derived(report?.debts.filter((debt) => !debt.owed_to_me) ?? []);
	let toMe = $derived(report?.debts.filter((debt) => debt.owed_to_me) ?? []);
	let cards = $derived(books.accounts.filter((a) => !a.archived && a.purpose === 'everyday' && isNegative(a.balance)));

	const isZero = (amount: string) => !/[1-9]/.test(amount);
	const money = (amount: string, currency: string = view.currency) => formatMoney(amount, currency, i18n.language, { whole: true });
	const day = (date: string) => formatShortDay(date, i18n.language);
	const total = (key: 'opening' | 'paid' | 'borrowed' | 'other' | 'closing' | 'interest') => mine.map((debt) => debt[key]).reduce(addMoney, '0.00');
	let steps = $derived([
		{ key: 'opening', label: t('owedOn', { date: day(range.from) }), amount: total('opening'), step: false, tone: '' },
		{ key: 'paid', label: t('paidOff'), amount: negate(total('paid')), step: true, tone: 'text-income' },
		{ key: 'borrowed', label: t('newDebt'), amount: total('borrowed'), step: true, tone: '' },
		{ key: 'other', label: t('ratesAndChecks'), amount: total('other'), step: true, tone: '' },
		{
			key: 'closing',
			label: today >= range.from && today < range.to ? t('owedNow') : t('owedAfter', { date: day(range.to) }),
			amount: total('closing'),
			step: false,
			tone: ''
		}
	].filter(({ step, amount, key }) => !step || key === 'paid' || !isZero(amount)));

	function details(debt: DebtRead): string {
		const changes = [
			!isZero(debt.paid) && t(debt.owed_to_me ? 'returnedInPeriod' : 'paidInPeriod', { amount: money(debt.paid) }),
			!isZero(debt.borrowed) && t(debt.owed_to_me ? 'lentInPeriod' : 'borrowedInPeriod', { amount: money(debt.borrowed) })
		].filter(Boolean);
		return changes.length ? changes.join(' · ') : t('noChangesInPeriod');
	}
</script>

{#snippet list(title: string, debts: DebtRead[])}
	{#if debts.length}
		<section class="mb-6">
			<h2 class="mb-2 text-sm font-medium text-muted">{title}</h2>
			<ul class="card divide-y divide-line">
				{#each debts as debt (debt.account_id)}
					<li>
						<a class="block px-4 py-3 hover:opacity-80" href="/debts/{debt.account_id}?month={period}">
							<span class="flex items-baseline justify-between gap-4">
								<span class="min-w-0 font-medium">{debt.name}</span>
								<span class="font-medium whitespace-nowrap tabular-nums">{money(debt.left, debt.currency)}</span>
							</span>
							<span class="my-2 block h-2 overflow-hidden rounded-full bg-line">
								<span class="block h-full rounded-full bg-accent" style:width="{paidShare(debt) * 100}%"></span>
							</span>
							<span class="flex flex-wrap justify-between gap-x-4 text-sm text-muted tabular-nums">
								<span>{t(debt.owed_to_me ? 'returnedOf' : 'paidOffOf', { share: formatPercent(paidShare(debt), i18n.language), total: money(debt.peak, debt.currency) })}</span>
								<span>{details(debt)}</span>
							</span>
							{#if debt.next_payment && debt.last_payment}
								<span class="mt-1 block text-sm tabular-nums">
									{t('nextPayment', { date: day(debt.next_payment.date), amount: money(addMoney(addMoney(debt.next_payment.principal, debt.next_payment.interest), debt.next_payment.extra), debt.currency) })}
									· {t('lastPayment', { date: formatDayWithYear(debt.last_payment, i18n.language) })}
								</span>
							{/if}
						</a>
					</li>
				{/each}
			</ul>
		</section>
	{/if}
{/snippet}

<PeriodBar {period} onchange={setPeriod} />

{#if problem}
	<p role="alert" class="mb-4 text-danger">{problem}</p>
	<button type="button" class="button" onclick={load}>{t('retry')}</button>
{:else if !report}
	<p class="text-muted">{t('loading')}</p>
{:else}
	{#if mine.length}
		<FlowCard {steps}>
			{#if !isZero(total('interest'))}<p class="mt-3 text-sm text-muted">{t('interestInPeriod', { amount: money(total('interest')) })}</p>{/if}
		</FlowCard>
		<section class="card mb-6 p-4">
			<h2 class="mb-3 text-sm text-muted">{t('owedByMonths', { currency: symbolOf(view.currency) })}</h2>
			<MonthBars months={report.months.map((row) => ({ month: row.month, amount: row.owed }))} currency={view.currency} from={range.from} to={range.to} onselect={setPeriod} />
		</section>
	{/if}
	{@render list(t('iOwe'), mine)}
	{@render list(t('owedToMe'), toMe)}
	{#if cards.length}
		<section class="mb-6">
			<h2 class="mb-2 text-sm font-medium text-muted">{t('cardsBelowZero')}</h2>
			<ul class="card divide-y divide-line">
				{#each cards as account (account.id)}
					<li>
						<a class="flex justify-between gap-4 px-4 py-3 hover:opacity-80" href="/accounts/{account.id}">
							<span class="font-medium">{account.name}</span>
							<span class="font-medium tabular-nums">{money(absolute(account.balance), account.currency)}</span>
						</a>
					</li>
				{/each}
			</ul>
		</section>
	{/if}
	{#if !report.debts.length && !cards.length}<p class="py-10 text-center text-muted">{t('noDebts')}</p>{/if}
{/if}
