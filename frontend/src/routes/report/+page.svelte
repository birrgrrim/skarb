<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import {
		getCashFlow, getDebts, getInvestmentPeriod, getLargestExpenses, getMarket, getNetWorth, getSummary, getTaxes,
		type CashFlow, type DebtReport, type InvestmentPeriod, type LargeExpense, type Market, type NetWorth, type ReportSummary
	} from '#lib/api/index.js';
	import { BONDS, CASH, groupAssets } from '#lib/assets.js';
	import { books } from '#lib/books.svelte.js';
	import MonthBars from '#lib/components/MonthBars.svelte';
	import PeriodBar from '#lib/components/PeriodBar.svelte';
	import SpendingRing from '#lib/components/SpendingRing.svelte';
	import { view } from '#lib/currency.svelte.js';
	import { addMoney, formatDayWithYear, formatMoney, formatPercent, formatShortDay, isNegative, negate, symbolOf, toIsoDate } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { paidShare } from '#lib/loan.js';
	import { groupSpending, OTHER_COLOR, ringSlices, shareOf } from '#lib/overview.js';
	import { formatPeriod } from '#lib/period.js';
	import { mainChanges, rangeBefore, rangeOf, reportPeriod, savedShare, spendingChanges, taxSummary, taxYears, type Dates, type TaxSummary } from '#lib/report.js';
	import { unwrap } from '#lib/request.js';

	const today = toIsoDate(new Date());
	let asked = $derived(reportPeriod(page.url.searchParams, today));
	let range = $derived(rangeOf(asked));
	let before = $derived(rangeBefore(asked, today));
	const setPeriod = (period: string) => goto(`/report?period=${period}`, { replace: true, reset: false });
	const setDates = ({ from, to }: Dates) => goto(`/report?from=${from}&to=${to}`, { replace: true, reset: false });

	interface Figures {
		flow: CashFlow;
		summary: ReportSummary;
		worth: NetWorth | null;
		invested: InvestmentPeriod;
		debts: DebtReport;
		largest: LargeExpense[];
		market: Market | null;
		taxes: TaxSummary | null;
		/** Null when the books do not cover all of that time. */
		previous: { flow: CashFlow; summary: ReportSummary; invested: InvestmentPeriod } | null;
	}
	let figures = $state.raw<Figures | null>(null);
	let shown = $state('');
	let problem = $state('');
	let latestRequest = 0;
	let key = $derived(`${range.from} ${range.to} ${view.currency}`);

	async function load() {
		const request = ++latestRequest;
		const wanted = key;
		const { currency } = view;
		const days = range;
		const query = (dates: Dates) => ({ date_from: dates.from, date_to: dates.to, currency });
		const main = (dates: Dates) =>
			Promise.all([
				unwrap(getCashFlow({ query: query(dates) })),
				unwrap(getSummary({ query: { ...query(dates), reimbursed: false } })),
				unwrap(getInvestmentPeriod({ query: query(dates) })),
				unwrap(getNetWorth({ query: query(dates) }))
			]);
		// Yearly returns are only known as of today, so they do not belong in an old report.
		const isRecent = Date.now() - new Date(days.to).getTime() < 45 * 86_400_000;
		try {
			const [now, then, debts, largest, market, years] = await Promise.all([
				main(days),
				main(before),
				unwrap(getDebts({ query: { ...query(days), last: days.to } })),
				unwrap(getLargestExpenses({ query: query(days) })),
				isRecent ? unwrap(getMarket({ query: { currency } })) : null,
				Promise.all(taxYears(days, today).map((year) => unwrap(getTaxes({ path: { year } }))))
			]);
			if (request !== latestRequest) return;
			const covered = then[3]?.date_from === before.from;
			figures = {
				flow: now[0], summary: now[1], invested: now[2], worth: now[3], debts, largest, market,
				taxes: taxSummary(years, days),
				previous: covered ? { flow: then[0], summary: then[1], invested: then[2] } : null
			};
			shown = wanted;
			problem = '';
		} catch (error) {
			if (request === latestRequest) problem = error instanceof Error ? error.message : String(error);
		}
	}
	$effect(() => {
		load();
	});

	const money = (amount: string, plus = false) => formatMoney(amount, view.currency, i18n.language, { whole: true, plus });
	const uah = (amount: string) => formatMoney(amount, 'UAH', i18n.language, { whole: true });
	const day = (date: string) => formatShortDay(date, i18n.language);
	const percent = (rate: number, plus = false) => formatPercent(rate, i18n.language, plus);
	const isZero = (amount: string) => !/[1-9]/.test(amount);
	const category = (id: number) => books.categoryById.get(id)?.name ?? '';
	const asset = (id: number) =>
		id === BONDS ? t('bonds') : id === CASH ? t('cashAtBroker') : (figures?.invested.assets.find((row) => row.security_id === id)?.name ?? '');

	let title = $derived(
		asked.dates
			? `${formatDayWithYear(range.from, i18n.language)} – ${formatDayWithYear(range.to, i18n.language)}`
			: formatPeriod(asked.period, i18n.language)
	);
	let isOngoing = $derived(today >= range.from && today < range.to);
	let stats = $derived.by(() => {
		if (!figures) return [];
		const { flow, invested, previous } = figures;
		return [
			{ label: t('earned'), amount: flow.earned, before: previous?.flow.earned },
			{ label: t('spent'), amount: flow.spent, before: previous?.flow.spent },
			{ label: t('invested'), amount: flow.invested, before: previous?.flow.invested },
			{ label: t('investmentGain'), amount: invested.earned, before: previous?.invested.earned }
		];
	});
	// Income is known for longer than spending, so the share needs books that cover it all.
	let saved = $derived(figures?.worth?.date_from === range.from ? savedShare(figures.flow.earned, figures.flow.spent) : null);
	let sentences = $derived.by(() => {
		if (!figures?.previous) return [];
		const change = addMoney(figures.flow.spent, negate(figures.previous.flow.spent));
		if (isZero(change)) return [];
		const { grew, fell } = mainChanges(spendingChanges(figures.summary.categories, figures.previous.summary.categories, books.categoryById));
		const list = (rows: typeof grew) => rows.map((row) => `${category(row.id)} ${money(row.change, true)}`).join(', ');
		const less = isNegative(change);
		const details = [grew.length ? t('grewMost', { list: list(grew) }) : '', fell.length ? t('fellMost', { list: list(fell) }) : ''];
		return [
			t(less ? 'spentLess' : 'spentMore', { amount: money(less ? negate(change) : change), from: day(before.from), to: day(before.to) }),
			...(less ? details.reverse() : details)
		].filter(Boolean);
	});
	let groups = $derived(figures ? groupSpending(figures.summary.categories, figures.previous?.summary.categories ?? [], books.categoryById) : []);
	let groupIds = $derived(books.categories.filter((c) => c.type === 'expense' && c.parent_id === null).map((c) => c.id).sort((a, b) => a - b));
	let slices = $derived(ringSlices(groups, groupIds));
	let active = $state<number | null | undefined>();
	let debts = $derived((figures?.debts.debts ?? []).filter((debt) => !isZero(debt.closing) || !isZero(debt.paid)));
	let assets = $derived(figures ? groupAssets(figures.invested.assets, figures.invested.cash) : []);
	let returns = $derived(
		(figures?.market?.comparison?.outcomes ?? []).filter((row) => ['own', 'inflation', 'deposit', 'usd'].includes(row.alternative) && row.yearly_return !== null)
	);

	function print() {
		// The browser offers the title as the name of the file.
		const { title: siteTitle } = document;
		document.title = `Skarb – ${title}`;
		window.print();
		document.title = siteTitle;
	}
</script>

<div class="print:hidden">
	<PeriodBar period={asked.period} dates={asked.dates} onchange={setPeriod} ondates={setDates} />
</div>

{#if problem}
	<p role="alert" class="mb-4 text-danger">{problem}</p>
	<button type="button" class="button" onclick={load}>{t('retry')}</button>
{:else if !figures || shown !== key}
	<p class="text-muted">{t('loading')}</p>
{:else}
	{const { worth, taxes, largest, invested } = $derived(figures)}
	<article class="space-y-4 tabular-nums print:space-y-3">
		<header class="flex flex-wrap items-center justify-between gap-3">
			<div>
				<h1 class="hidden text-2xl font-semibold print:block">{t('reportFor', { period: title })}</h1>
				{#if isOngoing}<p class="text-sm text-muted">{t('stillGoingOn')}</p>{/if}
			</div>
			<button type="button" class="button-primary ml-auto print:hidden" onclick={print}>{t('savePdf')}</button>
		</header>

		{#if worth}
			{const change = $derived(addMoney(worth.closing, negate(worth.opening)))}
			<section class="card grid items-end gap-6 p-5 print:p-4 sm:grid-cols-[2fr_3fr]">
				<div class="self-center">
					<h2 class="text-sm text-muted">{t('worthOn', { date: day(worth.date_to) })}</h2>
					<p class={['text-4xl font-semibold', isNegative(worth.closing) && 'text-danger']}>{money(worth.closing)}</p>
					<p class={['mt-1', isNegative(change) ? 'text-danger' : 'text-income']}>{t('worthChange', { amount: money(change, true), date: day(worth.date_from) })}</p>
				</div>
				<div>
					<h3 class="mb-2 text-sm text-muted">{t('valueByMonths', { currency: symbolOf(view.currency) })}</h3>
					<MonthBars months={worth.months} currency={view.currency} from={`${range.from.slice(0, 7)}-01`} to={range.to} onselect={setPeriod} />
				</div>
			</section>
		{/if}

		<section class="card p-5 print:p-4">
			<dl class="grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-4">
				{#each stats as { label, amount, before: earlier } (label)}
					<div>
						<dt class="text-sm text-muted">{label}</dt>
						<dd class="text-xl font-semibold whitespace-nowrap">{money(amount)}</dd>
						{#if earlier}<dd class="text-xs text-muted">{t('before', { amount: money(earlier) })}</dd>{/if}
					</div>
				{/each}
			</dl>
			{#if saved !== null}
				<p class="mt-5 font-medium">{t('savedShare', { share: percent(Math.round(saved * 100) / 100) })}</p>
				<div class="mt-2 h-2.5 overflow-hidden rounded-full bg-line" aria-hidden="true">
					<div class="h-full rounded-full bg-income" style:width="{saved * 100}%"></div>
				</div>
			{/if}
		</section>

		{#if sentences.length}
			<section class="card p-5 print:p-4">
				<h2 class="mb-2 font-semibold">{t('inShort')}</h2>
				{#each sentences as sentence (sentence)}<p class="py-0.5">{sentence}</p>{/each}
			</section>
		{/if}

		{#if assets.length}
			<section class="card break-inside-avoid p-5 print:p-4">
				<h2 class="mb-1 font-semibold">{t('investments')}</h2>
				<table class="w-full text-right text-sm">
					<thead class="text-muted">
						<tr class="border-b border-line">
							<th></th>
							<th class="py-1.5 font-normal">{t('valueAtEnd')}</th>
							<th class="py-1.5 pl-3 font-normal">{t('earnedShort')}</th>
						</tr>
					</thead>
					<tbody>
						{#each assets as row (row.id)}
							<tr class="border-b border-line">
								<td class="w-full py-1.5 text-left">{asset(row.id)}</td>
								<td class="py-1.5 whitespace-nowrap">{money(row.amount)}</td>
								<td class="py-1.5 pl-3 whitespace-nowrap">{isZero(row.earned) ? '' : money(row.earned, true)}</td>
							</tr>
						{/each}
						<tr class="font-medium">
							<td class="py-1.5 text-left">{t('netWorth')}</td>
							<td class="py-1.5 whitespace-nowrap">{money(invested.closing)}</td>
							<td class="py-1.5 pl-3 whitespace-nowrap">{money(invested.earned, true)}</td>
						</tr>
					</tbody>
				</table>
				{#if returns.length}
					<p class="mt-2 text-sm text-muted">
						{t('sinceFirstPurchase')}
						{returns.map((row) => `${t(row.alternative === 'inflation' ? 'ind_inflation_short' : `alt_${row.alternative}`)} ${percent(row.yearly_return ?? 0)}`).join(' · ')}
					</p>
				{/if}
			</section>
		{/if}

		{#if debts.length}
			<section class="card break-inside-avoid p-5 print:p-4">
				<h2 class="mb-2 font-semibold">{t('debts')}</h2>
				<div class="grid gap-x-8 gap-y-4 sm:grid-cols-2">
					{#each debts as debt (debt.account_id)}
						{const share = $derived(paidShare({ left: debt.held, peak: debt.peak }))}
						<div>
							<p class="flex justify-between gap-3"><span>{debt.name}</span><span class="font-medium whitespace-nowrap">{money(debt.closing)}</span></p>
							<div class="my-1.5 h-2 overflow-hidden rounded-full bg-line" aria-hidden="true">
								<div class="h-full rounded-full bg-income" style:width="{share * 100}%"></div>
							</div>
							<p class="flex justify-between gap-3 text-xs text-muted">
								<span>{t(debt.owed_to_me ? 'returnedOf' : 'paidOffOf', { share: percent(share), total: formatMoney(debt.peak, debt.currency, i18n.language, { whole: true }) })}</span>
								{#if !isZero(debt.paid)}<span>{t(debt.owed_to_me ? 'returnedInPeriod' : 'paidInPeriod', { amount: money(debt.paid) })}</span>{/if}
							</p>
						</div>
					{/each}
				</div>
			</section>
		{/if}

		{#if groups.length}
			<section class="card break-before-page p-5 print:p-4">
				<h2 class="mb-3 font-semibold">{t('whereItWent')}</h2>
				<div class="grid items-center gap-6 sm:grid-cols-[2fr_3fr]">
					<SpendingRing label={t('spent')} {slices} total={figures.summary.spent} name={category} bind:active onselect={() => {}} />
					<table class="w-full text-sm">
						<tbody>
							{#each groups as group (group.id)}
								{const change = $derived(addMoney(group.amount, negate(group.previous)))}
								<tr class="border-b border-line last:border-0">
									<td class="w-5 py-1.5"><span class="block size-3 rounded-sm" style:background={slices.find((slice) => slice.id === group.id)?.color ?? OTHER_COLOR}></span></td>
									<td class="py-1.5">{category(group.id)}</td>
									<td class="py-1.5 text-right whitespace-nowrap">{money(group.amount)}</td>
									<td class="w-12 py-1.5 text-right text-muted">{Math.round(shareOf(group.amount, figures.summary.spent))}%</td>
									{#if figures.previous}<td class="py-1.5 pl-3 text-right whitespace-nowrap text-muted max-sm:hidden">{money(change, true)}</td>{/if}
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
			</section>
		{/if}

		{#if largest.length}
			<section class="card break-inside-avoid p-5 print:p-4">
				<h2 class="mb-1 font-semibold">{t('largestExpenses')}</h2>
				<table class="w-full text-sm">
					<tbody>
						{#each largest as row (row.transaction_id)}
							<tr class="border-b border-line last:border-0">
								<td class="py-1.5 pr-3 whitespace-nowrap text-muted">{day(row.date)}</td>
								<td class="w-full py-1.5">{category(row.category_id)}{#if row.counterparty ?? row.note}<span class="text-muted">{` · ${row.counterparty ?? row.note}`}</span>{/if}</td>
								<td class="py-1.5 pl-3 text-right whitespace-nowrap">{money(row.amount)}</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</section>
		{/if}

		{#if taxes}
			<section class="card break-inside-avoid p-5 print:p-4">
				<h2 class="mb-1 font-semibold">{t('taxes')}</h2>
				{#if taxes.totals.length}
					<table class="w-full text-right text-sm">
						<thead class="text-muted">
							<tr class="border-b border-line">
								<th class="py-1.5 text-left font-normal">{t('income')} {uah(taxes.income)}</th>
								<th class="py-1.5 pl-3 font-normal">{t('accrued')}</th>
								<th class="py-1.5 pl-3 font-normal">{t('paid')}</th>
								<th class="py-1.5 pl-3 font-normal">{t('remaining')}</th>
							</tr>
						</thead>
						<tbody>
							{#each taxes.totals as row (row.kind)}
								<tr class="border-b border-line last:border-0">
									<td class="py-1.5 text-left">{t(`tax_${row.kind}`)}</td>
									<td class="py-1.5 pl-3 whitespace-nowrap">{uah(row.accrued)}</td>
									<td class="py-1.5 pl-3 whitespace-nowrap">{uah(row.paid)}</td>
									<td class="py-1.5 pl-3 whitespace-nowrap">{uah(row.remaining)}</td>
								</tr>
							{/each}
						</tbody>
					</table>
				{:else}
					<p class="text-sm">{t('taxesOfIncome', { income: uah(taxes.income), tax: uah(taxes.estimate.toFixed(2)) })}</p>
				{/if}
			</section>
		{/if}
		<p class="hidden text-xs text-muted print:block">Skarb · {t('madeOn', { date: formatDayWithYear(today, i18n.language) })}</p>
	</article>
{/if}
