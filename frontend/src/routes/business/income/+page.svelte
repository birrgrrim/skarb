<script lang="ts">
	import { page } from '$app/state';
	import { getTaxes, type TaxIncome, type TaxYear } from '#lib/api/index.js';
	import YearPicker from '#lib/components/YearPicker.svelte';
	import { addMoney, formatMoney, formatShortDay } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { formatPeriod, yearOf } from '#lib/period.js';
	import { unwrap } from '#lib/request.js';

	let year = $derived(yearOf(page.url));
	let report = $state.raw<TaxYear | null>(null);
	let problem = $state('');
	let latestRequest = 0;

	async function load(year: number) {
		const request = ++latestRequest;
		try {
			const next = await unwrap(getTaxes({ path: { year } }));
			if (request !== latestRequest) return;
			report = next;
			problem = '';
		} catch (error) {
			if (request === latestRequest) problem = error instanceof Error ? error.message : String(error);
		}
	}
	$effect(() => {
		load(year);
	});

	/** Newest first, like the quarters. */
	function byMonth(incomes: TaxIncome[]) {
		const months = Map.groupBy([...incomes].reverse(), (row) => row.date.slice(0, 7));
		return [...months].map(([month, rows]) => ({ month, rows, total: rows.map((r) => r.amount_uah).reduce(addMoney, '0.00') }));
	}
	let quarters = $derived([...(report?.quarters ?? [])].reverse());

	const money = (amount: string, currency = 'UAH') => formatMoney(amount, currency, i18n.language);
	const rate = (row: TaxIncome) =>
		new Intl.NumberFormat(i18n.language, { minimumFractionDigits: 4, maximumFractionDigits: 4 }).format(Number(row.amount_uah) / Number(row.amount));
</script>

<YearPicker {year} />

{#if problem}
	<p role="alert" class="mb-4 text-danger">{problem}</p>
	<button type="button" class="button" onclick={() => load(year)}>{t('retry')}</button>
{:else if !report}
	<p class="text-muted">{t('loading')}</p>
{:else if !quarters.length}
	<p class="py-10 text-center text-muted">{t('noBusinessIncome')}</p>
{:else}
	<p class="text-sm text-muted">{t('receivedInYear', { year: String(year) })}</p>
	<p class="mb-6 text-3xl font-semibold tabular-nums">{money(quarters[0].income_year_uah)}</p>

	{#each quarters as quarter (quarter.number)}
		<section class="card mb-6 overflow-hidden">
			<h2 class="flex flex-wrap justify-between gap-x-4 border-b-2 border-accent px-4 py-3 text-lg font-semibold">
				<span>{t('quarterName', { number: String(quarter.number), year: String(year) })}</span>
				<span class="tabular-nums">{money(quarter.income_uah)}</span>
			</h2>
			{#each byMonth(quarter.incomes) as { month, rows, total } (month)}
				<h3 class="flex justify-between gap-4 bg-page px-4 py-1.5 text-sm font-medium text-muted">
					<span>{formatPeriod(month, i18n.language)}</span>
					<span class="tabular-nums">{money(total)}</span>
				</h3>
				<ul class="divide-y divide-line text-sm tabular-nums">
					{#each rows as row (row.transaction_id)}
						<li class="flex items-baseline gap-x-4 px-4 py-2">
							<span class="w-14 shrink-0 whitespace-nowrap text-muted">{formatShortDay(row.date, i18n.language)}</span>
							<span class="min-w-0 flex-1 sm:flex sm:gap-x-4">
								<span class="block sm:w-40" title={row.account}>{row.bank ?? row.account}</span>
								<span class="block min-w-0 text-muted sm:flex-1 sm:truncate" title={row.client}>{row.client ?? row.note}</span>
							</span>
							<span class="text-right sm:flex sm:gap-x-4">
								{#if row.currency !== 'UAH'}
									<span class="block whitespace-nowrap text-muted max-sm:order-2">{money(row.amount, row.currency)} × {rate(row)}</span>
								{/if}
								<span class="block whitespace-nowrap font-medium sm:w-28">{money(row.amount_uah)}</span>
							</span>
						</li>
					{/each}
				</ul>
			{:else}
				<p class="px-4 py-3 text-muted">{t('nothingFound')}</p>
			{/each}
		</section>
	{/each}
{/if}
