<script lang="ts">
	import { getPortfolio, importStatement, type Portfolio, type Position } from '#lib/api/index.js';
	import { books } from '#lib/books.svelte.js';
	import EarningsBars from '#lib/components/EarningsBars.svelte';
	import { view, type ViewCurrency } from '#lib/currency.svelte.js';
	import { formatMoney, formatShortDay, isNegative } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { formatPeriod } from '#lib/period.js';
	import { unwrap } from '#lib/request.js';

	let report = $state.raw<Portfolio | null>(null);
	let problem = $state('');
	let result = $state('');
	let busy = $state(false);
	let latestRequest = 0;

	async function load(currency: ViewCurrency) {
		const request = ++latestRequest;
		try {
			const next = await unwrap(getPortfolio({ query: { currency } }));
			if (request === latestRequest) report = next;
		} catch (error) {
			if (request === latestRequest) problem = error instanceof Error ? error.message : String(error);
		}
	}
	$effect(() => {
		load(view.currency);
	});

	let accounts = $derived(
		books.accounts.filter((a) => !a.archived && a.type === 'asset' && a.purpose === 'investment' && a.currency === 'UAH')
	);
	let chosen = $state<number | null>(null);
	// An account that already has a statement is the likely one.
	let accountId = $derived(chosen ?? accounts.find((a) => a.value !== null)?.id ?? null);

	async function upload(event: Event & { currentTarget: HTMLInputElement }) {
		const input = event.currentTarget;
		const file = input.files?.[0];
		if (!file || accountId === null) return;
		busy = true;
		problem = result = '';
		try {
			const { added, known } = await unwrap(importStatement({ path: { account_id: accountId }, body: file }));
			result = t('statementLoaded', { added: String(added), known: String(known) });
			await Promise.all([load(view.currency), books.loadAccounts()]);
		} catch (error) {
			problem = error instanceof Error ? error.message : String(error);
		} finally {
			busy = false;
			// The same file can be chosen again.
			input.value = '';
		}
	}

	const money = (amount: string, plus = false) => formatMoney(amount, view.currency, i18n.language, { whole: true, plus });
	const percent = (rate: number) =>
		new Intl.NumberFormat(i18n.language, { style: 'percent', maximumFractionDigits: 1 }).format(rate).replace('-', '−');
	const number = (value: string) =>
		new Intl.NumberFormat(i18n.language, { maximumFractionDigits: 4 }).format(value as Intl.StringNumericLiteral);
	const shortMonth = (month: string) => `${month.slice(5, 7)}.${month.slice(0, 4)}`;
	const tone = (amount: string) => (isNegative(amount) ? 'text-danger' : 'text-income');

	let held = $derived(report?.positions.filter((p) => Number(p.quantity) > 0) ?? []);
	let sold = $derived(report?.positions.filter((p) => Number(p.quantity) === 0) ?? []);
	let months = $derived([...(report?.months ?? [])].reverse());
</script>

{#snippet positionRow(position: Position)}
	<details class="group">
		<summary class="flex cursor-pointer items-center gap-4 px-4 py-3">
			<span class="min-w-0 flex-1">
				<span class="block font-medium">{position.name}</span>
				<span class="block text-sm text-muted tabular-nums">
					{#if Number(position.quantity) > 0 && position.price}
						{number(position.quantity)} × {formatMoney(position.price, position.price_currency, i18n.language)}
					{:else}
						{t('soldOut')}
					{/if}
				</span>
			</span>
			<span class="text-right tabular-nums">
				{#if Number(position.quantity) > 0}<span class="block font-medium">{money(position.value)}</span>{/if}
				<span class={['block text-sm', tone(position.profit)]}>
					{money(position.profit, true)}{#if position.yearly_return !== null}&nbsp;· {t('perYear', { rate: percent(position.yearly_return) })}{/if}
				</span>
			</span>
		</summary>
		<dl class="grid grid-cols-2 gap-x-6 gap-y-1 px-4 pb-4 text-sm tabular-nums sm:grid-cols-4">
			<div><dt class="text-muted">{t('investmentCost')}</dt><dd>{money(position.cost)}</dd></div>
			<div><dt class="text-muted">{t('investmentIncome')}</dt><dd>{money(position.income)}</dd></div>
			<div><dt class="text-muted">{t('taxWithheld')}</dt><dd>{money(position.tax)}</dd></div>
			<div><dt class="text-muted">{t('gainedOnSales')}</dt><dd>{money(position.realized)}</dd></div>
			{#if position.price_date}
				<div class="col-span-full mt-1 text-muted">
					{t(position.is_quoted ? 'priceOf' : 'priceOfTrade', { date: formatShortDay(position.price_date, i18n.language) })}
				</div>
			{/if}
		</dl>
	</details>
{/snippet}

<h1 class="text-sm text-muted">{t('portfolioValue')}</h1>
{#if report}
	<p class="text-3xl font-semibold tabular-nums">{money(report.value)}</p>
	{#if report.positions.length}
		<p class="mt-1 mb-6 tabular-nums">
			<span class={tone(report.profit)}>{t('earnedTotal', { amount: money(report.profit, true) })}</span>
			<span class="text-muted">
				{#if report.yearly_return !== null}· {t('perYear', { rate: percent(report.yearly_return) })}{/if}
				· {t('investmentCost')}: {money(report.cost)}
			</span>
		</p>

		<section class="card mb-6 divide-y divide-line">
			{#each held as position (position.security_id)}{@render positionRow(position)}{/each}
		</section>

		<section class="card mb-6 p-4">
			<h2 class="mb-3 font-semibold">{t('earningsByMonth')}</h2>
			<EarningsBars months={report.months} />
			<table class="mt-4 w-full text-sm tabular-nums">
				<thead class="text-muted">
					<tr>
						<th class="py-1 text-left font-normal">{t('month')}</th>
						<th class="py-1 pl-3 text-right font-normal">{t('incomeAfterTax')}</th>
						<th class="py-1 pl-3 text-right font-normal">{t('priceChange')}</th>
						<th class="py-1 pl-3 text-right font-normal">{t('total')}</th>
					</tr>
				</thead>
				<tbody class="divide-y divide-line">
					{#each months as row (row.month)}
						<tr>
							<td class="py-1.5">
								<span class="max-sm:hidden">{formatPeriod(row.month.slice(0, 7), i18n.language)}</span>
								<span class="sm:hidden">{shortMonth(row.month)}</span>
							</td>
							<td class="py-1.5 pl-3 text-right whitespace-nowrap">{money(row.income)}</td>
							<td class="py-1.5 pl-3 text-right whitespace-nowrap">{money(row.price_change)}</td>
							<td class={['py-1.5 pl-3 text-right font-medium whitespace-nowrap', tone(row.total)]}>{money(row.total, true)}</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</section>

		{#if sold.length}
			<h2 class="mb-2 text-sm font-medium text-muted">{t('soldInvestments')}</h2>
			<section class="card mb-6 divide-y divide-line">
				{#each sold as position (position.security_id)}{@render positionRow(position)}{/each}
			</section>
		{/if}
	{/if}
{:else if !problem}
	<p class="text-muted">{t('loading')}</p>
{/if}

<section class="card p-4">
	<h2 class="mb-1 font-semibold">{t('loadStatement')}</h2>
	<p class="mb-3 text-sm text-muted">{t('statementHint')}</p>
	<div class="flex flex-wrap items-end gap-3">
		<label class="min-w-48 flex-1">
			<span class="label">{t('account')}</span>
			<select class="field" bind:value={() => accountId, (id) => (chosen = id)}>
				<option value={null} disabled>{t('choose')}</option>
				{#each accounts as account (account.id)}<option value={account.id}>{account.name}</option>{/each}
			</select>
		</label>
		<label class={['button flex items-center focus-within:outline-2 focus-within:outline-accent', (busy || accountId === null) && 'opacity-50']}>
			{busy ? t('loading') : t('chooseFile')}
			<input type="file" accept=".xlsx" class="sr-only" disabled={busy || accountId === null} onchange={upload} />
		</label>
	</div>
	{#if result}<p role="status" class="mt-3 text-income">{result}</p>{/if}
	{#if problem}<p role="alert" class="mt-3 text-danger">{problem}</p>{/if}
</section>
