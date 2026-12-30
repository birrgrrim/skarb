<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { getTaxes, settleTaxes, type TaxDue, type TaxQuarter, type TaxYear } from '#lib/api/index.js';
	import { addMoney, formatDayWithYear, formatMoney, formatShortDay, negate, toIsoDate } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { shareOf } from '#lib/overview.js';
	import { unwrap } from '#lib/request.js';

	const FIRST_YEAR = 2026;
	const today = toIsoDate(new Date());
	const thisYear = Number(today.slice(0, 4));

	let year = $derived.by(() => {
		const asked = Number(page.url.searchParams.get('year'));
		return asked >= FIRST_YEAR && asked <= thisYear ? asked : thisYear;
	});
	const setYear = (next: number) => goto(`/business/taxes?year=${next}`, { replace: true, reset: false });

	let report = $state.raw<TaxYear | null>(null);
	let problem = $state('');
	let latestRequest = 0;

	async function load() {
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
		load();
	});

	async function settle(until: string | null) {
		try {
			await unwrap(settleTaxes({ body: { until } }));
			await load();
		} catch (error) {
			problem = error instanceof Error ? error.message : String(error);
		}
	}

	let quarters = $derived([...(report?.quarters ?? [])].reverse());
	let yearIncome = $derived(quarters[0]?.income_year_uah ?? '0.00');
	const isOpen = (quarter: TaxQuarter) => quarter.end >= today;
	const sum = (amounts: string[]) => amounts.reduce(addMoney, '0.00');
	// The quarter still going on is shown, but is not owed yet.
	let owed = $derived(sum(quarters.filter((q) => !isOpen(q)).flatMap((q) => q.dues.map((d) => d.remaining_uah))));

	const money = (amount: string, currency = 'UAH') => formatMoney(amount, currency, i18n.language);
	const taxName = (due: { kind: TaxDue['kind']; rate?: string | null }) => {
		const percent = due.rate ? ` ${Number(due.rate) * 100}%` : '';
		return t(`tax_${due.kind}`) + percent;
	};
	const beforeQuarter = (total: string, own: string) => addMoney(total, negate(own));
	const rate = (uah: string, amount: string) =>
		new Intl.NumberFormat(i18n.language, { minimumFractionDigits: 4, maximumFractionDigits: 4 }).format(Number(uah) / Number(amount));
</script>

<div class="mb-4 flex items-center gap-2">
	<button type="button" class="button" aria-label={t('previousPeriod')} disabled={year <= FIRST_YEAR} onclick={() => setYear(year - 1)}>←</button>
	<h1 class="min-w-24 text-center text-xl font-semibold sm:text-2xl">{year}</h1>
	<button type="button" class="button" aria-label={t('nextPeriod')} disabled={year >= thisYear} onclick={() => setYear(year + 1)}>→</button>
</div>

{#if problem}
	<p role="alert" class="mb-4 text-danger">{problem}</p>
	<button type="button" class="button" onclick={load}>{t('retry')}</button>
{:else if !report}
	<p class="text-muted">{t('loading')}</p>
{:else if !quarters.length}
	<p class="py-10 text-center text-muted">{t('noBusinessIncome')}</p>
{:else}
	<dl class="card mb-4 grid gap-4 p-4 tabular-nums sm:grid-cols-2">
		<div>
			<dt class="text-sm text-muted">{t('taxOwed')}</dt>
			<dd class="text-3xl font-semibold">{money(owed)}</dd>
			{#each report.prepaid as row (row.kind)}
				<dd class="text-sm text-muted">{t('prepaid')}: {taxName(row)} {money(row.amount_uah)}</dd>
			{/each}
		</div>
		<div>
			<dt class="text-sm text-muted">{t('incomeOfLimit')}</dt>
			<dd class="text-xl font-semibold">{money(yearIncome)}</dd>
			<dd class="my-1 h-2 rounded-r bg-line/50"><span class="block h-full rounded-r bg-accent" style:width="{shareOf(yearIncome, report.income_limit_uah)}%"></span></dd>
			<dd class="text-sm text-muted">{Math.round(shareOf(yearIncome, report.income_limit_uah))}% · {t('limit')} {money(report.income_limit_uah)}</dd>
		</div>
	</dl>

	<label class="mb-4 flex flex-wrap items-center gap-x-3 gap-y-1">
		<span class="text-sm text-muted">{t('settledUntil')}</span>
		<select class="field w-auto!" value={report.settled_until ?? ''} onchange={(event) => settle(event.currentTarget.value || null)}>
			<option value="">{t('nothingSettled')}</option>
			{#if report.settled_until && !quarters.some((q) => q.end === report?.settled_until)}
				<option value={report.settled_until}>{formatDayWithYear(report.settled_until, i18n.language)}</option>
			{/if}
			{#each quarters.filter((q) => !isOpen(q)) as quarter (quarter.number)}
				<option value={quarter.end}>{t('quarterName', { number: String(quarter.number), year: String(year) })}</option>
			{/each}
		</select>
	</label>
	{#if !report.rates_verified}<p class="mb-4 text-sm text-danger">{t('ratesNotVerified')}</p>{/if}

	{#each quarters as quarter (quarter.number)}
		<section class="card mb-4 p-4">
			<h2 class="text-lg font-semibold">{t('quarterName', { number: String(quarter.number), year: String(year) })}</h2>
			<p class="mb-3 text-sm text-muted">
				{isOpen(quarter) ? `${t('quarterOpen')} · ` : ''}{t('declarationBy', { date: formatDayWithYear(quarter.declaration_deadline, i18n.language) })}
			</p>

			<div class="overflow-x-auto">
				<table class="w-full text-right text-sm tabular-nums">
					<caption class="sr-only">{t('forDeclaration')}</caption>
					<thead class="text-muted">
						<tr class="border-b border-line">
							<th class="py-2 text-left font-normal">{t('forDeclaration')}</th>
							<th class="py-2 pl-3 font-normal">{t('thisQuarter')}</th>
							<th class="py-2 pl-3 font-normal">{t('earlierQuarters')}</th>
							<th class="py-2 pl-3 font-normal">{t('yearToDate')}</th>
						</tr>
					</thead>
					<tbody>
						<tr class="border-b border-line font-medium">
							<th class="py-2 text-left font-medium">{t('income')}</th>
							<td class="py-2 pl-3 whitespace-nowrap">{money(quarter.income_uah)}</td>
							<td class="py-2 pl-3 whitespace-nowrap">{money(beforeQuarter(quarter.income_year_uah, quarter.income_uah))}</td>
							<td class="py-2 pl-3 whitespace-nowrap">{money(quarter.income_year_uah)}</td>
						</tr>
						{#each quarter.dues.filter((row) => row.rate) as due (due.kind)}
							<tr class="border-b border-line">
								<th class="py-2 text-left font-normal">{taxName(due)}</th>
								<td class="py-2 pl-3 whitespace-nowrap">{money(due.accrued_uah)}</td>
								<td class="py-2 pl-3 whitespace-nowrap">{money(beforeQuarter(due.accrued_year_uah, due.accrued_uah))}</td>
								<td class="py-2 pl-3 whitespace-nowrap">{money(due.accrued_year_uah)}</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>

			<div class="mt-4 overflow-x-auto">
				<table class="w-full text-right text-sm tabular-nums">
					<caption class="sr-only">{t('toPay')}</caption>
					<thead class="text-muted">
						<tr class="border-b border-line">
							<th class="py-2 text-left font-normal">{t('toPay')}</th>
							<th class="py-2 pl-3 font-normal">{t('payBy')}</th>
							<th class="py-2 pl-3 font-normal">{t('accrued')}</th>
							<th class="py-2 pl-3 font-normal">{t('paid')}</th>
							<th class="py-2 pl-3 font-normal">{t('remaining')}</th>
						</tr>
					</thead>
					<tbody>
						{#each quarter.dues as due (due.kind)}
							<tr class="border-b border-line">
								<th class="py-2 text-left font-normal">{taxName(due)}</th>
								<td class="py-2 pl-3 whitespace-nowrap">{formatShortDay(due.deadline, i18n.language)}</td>
								<td class="py-2 pl-3 whitespace-nowrap">{money(due.accrued_uah)}</td>
								<td class="py-2 pl-3 whitespace-nowrap">{money(due.paid_uah)}</td>
								<td class="py-2 pl-3 font-semibold whitespace-nowrap">{Number(due.remaining_uah) === 0 ? '✓' : money(due.remaining_uah)}</td>
							</tr>
						{/each}
						<tr class="font-medium">
							<th class="py-2 text-left font-medium" colspan="2">{t('netWorth')}</th>
							<td class="py-2 pl-3 whitespace-nowrap">{money(sum(quarter.dues.map((d) => d.accrued_uah)))}</td>
							<td class="py-2 pl-3 whitespace-nowrap">{money(sum(quarter.dues.map((d) => d.paid_uah)))}</td>
							<td class="py-2 pl-3 font-semibold whitespace-nowrap">{money(sum(quarter.dues.map((d) => d.remaining_uah)))}</td>
						</tr>
					</tbody>
				</table>
			</div>

			{#if quarter.incomes.length}
				<details class="mt-3">
					<summary class="link min-h-8 text-sm">{t('incomesList', { count: String(quarter.incomes.length) })}</summary>
					<table class="w-full text-right text-sm tabular-nums">
						<tbody>
							{#each quarter.incomes as row, index (index)}
								<tr class="border-b border-line">
									<td class="py-2 text-left">{formatShortDay(row.date, i18n.language)}</td>
									<td class="py-2 pl-3 whitespace-nowrap">{row.currency === 'UAH' ? '' : money(row.amount, row.currency)}</td>
									<td class="py-2 pl-3 text-muted">{row.currency === 'UAH' ? '' : rate(row.amount_uah, row.amount)}</td>
									<td class="py-2 pl-3 whitespace-nowrap">{money(row.amount_uah)}</td>
								</tr>
							{/each}
						</tbody>
					</table>
				</details>
			{/if}
		</section>
	{/each}
{/if}
