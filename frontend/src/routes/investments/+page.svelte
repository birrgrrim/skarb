<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { getInvestmentPeriod, getPortfolio, type InvestmentPeriod, type Portfolio } from '#lib/api/index.js';
	import { BONDS, CASH, groupAssets, type AssetGroup } from '#lib/assets.js';
	import FlowCard from '#lib/components/FlowCard.svelte';
	import MonthBars from '#lib/components/MonthBars.svelte';
	import PeriodBar from '#lib/components/PeriodBar.svelte';
	import SpendingRing from '#lib/components/SpendingRing.svelte';
	import { view } from '#lib/currency.svelte.js';
	import { addMoney, formatMoney, formatPercent, formatShortDay, isNegative, negate, symbolOf, toIsoDate } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { OTHER_COLOR, ringSlices, shareOf } from '#lib/overview.js';
	import { historyPeriod } from '#lib/period.js';
	import { unwrap } from '#lib/request.js';

	const today = toIsoDate(new Date());
	let { period, range, last } = $derived(historyPeriod(page.url, today));
	const setPeriod = (next: string) => goto(`/investments?month=${next}`, { replace: true, reset: false });

	let loaded = $state.raw<{ currency: string; report: InvestmentPeriod; portfolio: Portfolio } | null>(null);
	let problem = $state('');
	let latestRequest = 0;
	async function load() {
		const request = ++latestRequest;
		const currency = view.currency;
		try {
			const [report, portfolio] = await Promise.all([
				unwrap(getInvestmentPeriod({ query: { date_from: range.from, date_to: range.to, currency } })),
				unwrap(getPortfolio({ query: { currency } }))
			]);
			if (request !== latestRequest) return;
			loaded = { currency, report, portfolio };
			problem = '';
		} catch (error) {
			if (request === latestRequest) problem = error instanceof Error ? error.message : String(error);
		}
	}
	$effect(() => {
		load();
	});

	const money = (amount: string, plus = false) => formatMoney(amount, view.currency, i18n.language, { whole: true, plus });
	const day = (date: string) => formatShortDay(date, i18n.language);
	const tone = (amount: string) => (isNegative(amount) ? 'text-danger' : 'text-income');

	let report = $derived(loaded?.report);
	let ongoing = $derived(today >= range.from && today < range.to);
	let steps = $derived(
		report
			? [
					{ key: 'opening', label: t('flowOpening', { date: day(range.from) }), amount: report.opening, step: false, tone: '' },
					{ key: 'put_in', label: t('putInPeriod'), amount: report.put_in, step: true, tone: '' },
					...(Number(report.taken_out) ? [{ key: 'taken_out', label: t('takenOut'), amount: negate(report.taken_out), step: true, tone: '' }] : []),
					{ key: 'earned', label: t('investmentsEarned'), amount: report.earned, step: true, tone: tone(report.earned) },
					{ key: 'closing', label: ongoing ? t('worthNow') : t('flowClosing', { date: day(range.to) }), amount: report.closing, step: false, tone: '' }
				]
			: []
	);
	let income = $derived((report?.assets ?? []).map((row) => row.income).reduce(addMoney, '0.00'));
	let priceChange = $derived((report?.assets ?? []).map((row) => row.price_change).reduce(addMoney, '0.00'));

	let groups = $derived(report ? groupAssets(report.assets, report.cash) : []);
	let names = $derived(new Map(loaded?.portfolio.positions.map((row) => [row.security_id, row.name])));
	const name = (id: number) => (id === BONDS ? t('bonds') : id === CASH ? t('cashAtBroker') : (names.get(id) ?? ''));
	// In the order they were first bought, so that colours stay the same.
	let order = $derived([...[...names.keys()].sort((a, b) => a - b), BONDS, CASH]);
	let slices = $derived(ringSlices(groups, order));
	const colorOf = (id: number) => slices.find((slice) => slice.id === id)?.color ?? OTHER_COLOR;
	let active = $state<number | null | undefined>();
	function select(id: number) {
		if (id > 0) goto(`/investments/assets/${id}?month=${period}`);
	}
	let months = $derived(
		(loaded?.portfolio.months ?? []).filter((row) => row.month <= last).slice(-12).map((row) => ({ month: row.month, amount: row.total }))
	);
</script>

{#snippet figures(label: string, amount: string, earned: string)}
	<span class="min-w-0 flex-1 truncate">{label}</span>
	<span class="shrink-0 text-right tabular-nums">
		<span class="block">
			{money(amount)}
			<span class="inline-block w-10 text-muted">{Math.round(shareOf(amount, report?.closing ?? '0'))}%</span>
		</span>
		<span class={['block pr-11 text-xs', Number(earned) ? tone(earned) : 'text-muted']}>{money(earned, true)}</span>
	</span>
{/snippet}
{#snippet groupRow(group: AssetGroup)}
	<span class="size-3 shrink-0 rounded-sm" style:background={colorOf(group.id)}></span>
	{@render figures(name(group.id), group.amount, group.earned)}
{/snippet}

<PeriodBar {period} onchange={setPeriod} />

{#if problem}
	<p role="alert" class="mb-4 text-danger">{problem}</p>
	<button type="button" class="button" onclick={load}>{t('retry')}</button>
{:else if !loaded || !report || loaded.currency !== view.currency}
	<p class="text-muted">{t('loading')}</p>
{:else if !loaded.portfolio.positions.length}
	<p class="py-10 text-center text-muted">{t('noInvestments')}</p>
{:else}
	<FlowCard {steps}>
		<p class="mt-3 text-sm text-muted">{t('investmentsEarned')}: {t('ofIt', { income: money(income, true), price: money(priceChange, true) })}</p>
	</FlowCard>

	<div class="grid items-start gap-4 lg:grid-cols-2">
		<section class="card p-4">
			<h2 class="mb-3 font-semibold">{t('assetsNow')}</h2>
			{#if groups.length}
				<SpendingRing label={ongoing ? t('worthNow') : t('closingBalance')} {slices} total={report.closing} {name} bind:active onselect={select} />
				<div class="mt-4 divide-y divide-line border-t border-line">
					{#each groups as group (group.id)}
						{#if group.children.length}
							<details class="group">
								<summary class="flex min-h-14 cursor-pointer list-none items-center gap-3 py-2 font-medium [&::-webkit-details-marker]:hidden">
									{@render groupRow(group)}
									<span class="text-muted transition-transform group-open:rotate-90" aria-hidden="true">›</span>
								</summary>
								<div class="mb-3 border-l border-line pl-4">
									{#each group.children as child (child.security_id)}
										<a class="flex py-2 hover:opacity-80" href="/investments/assets/{child.security_id}?month={period}">{@render figures(child.name, child.closing, child.earned)}</a>
									{/each}
								</div>
							</details>
						{:else if group.id > 0}
							<a class="flex min-h-14 items-center gap-3 py-2 font-medium hover:opacity-80" href="/investments/assets/{group.id}?month={period}">
								{@render groupRow(group)}
								<span class="text-muted" aria-hidden="true">›</span>
							</a>
						{:else}
							<div class="flex min-h-14 items-center gap-3 py-2 pr-5 font-medium">{@render groupRow(group)}</div>
						{/if}
					{/each}
				</div>
			{:else}
				<p class="py-6 text-center text-muted">{t('nothingFound')}</p>
			{/if}
		</section>

		<div class="grid gap-4">
			<section class="card p-4">
				<h2 class="mb-3 font-semibold">{t('earnedByMonths', { currency: symbolOf(view.currency) })}</h2>
				<MonthBars {months} currency={view.currency} from={range.from} to={range.to} onselect={setPeriod} />
			</section>
			<section class="card p-4 tabular-nums">
				<h2 class="text-sm text-muted">{t('allTimeEarned')}</h2>
				<p>
					<span class={['text-xl font-semibold', tone(loaded.portfolio.profit)]}>{money(loaded.portfolio.profit, true)}</span>
					{#if loaded.portfolio.yearly_return !== null}
						<span class="text-muted">· {t('perYear', { rate: formatPercent(loaded.portfolio.yearly_return, i18n.language) })}</span>
					{/if}
				</p>
			</section>
		</div>
	</div>
{/if}
