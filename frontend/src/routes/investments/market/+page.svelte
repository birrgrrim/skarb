<script lang="ts">
	import { getIndicator, getMarket, type Indicator, type IndicatorPoint, type Market } from '#lib/api/index.js';
	import { signedBar } from '#lib/bars.js';
	import LineChart from '#lib/components/LineChart.svelte';
	import { view } from '#lib/currency.svelte.js';
	import { formatDayWithYear, formatMoney, formatPercent, isNegative } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { formatIndicator, isMonthly } from '#lib/market.js';
	import { unwrap } from '#lib/request.js';

	let loaded = $state.raw<{ currency: string; market: Market } | null>(null);
	let problem = $state('');
	let latestRequest = 0;
	async function load() {
		const request = ++latestRequest;
		const currency = view.currency;
		try {
			const market = await unwrap(getMarket({ query: { currency } }));
			if (request !== latestRequest) return;
			loaded = { currency, market };
			problem = '';
		} catch (error) {
			if (request === latestRequest) problem = error instanceof Error ? error.message : String(error);
		}
	}
	$effect(() => {
		load();
	});

	let selected = $state<Indicator>('usd');
	let chart = $state.raw<{ indicator: Indicator; points: IndicatorPoint[] } | null>(null);
	async function loadChart(indicator: Indicator) {
		try {
			const points = await unwrap(getIndicator({ path: { indicator } }));
			if (indicator === selected) chart = { indicator, points };
		} catch (error) {
			problem = error instanceof Error ? error.message : String(error);
		}
	}
	$effect(() => {
		loadChart(selected);
	});

	const money = (amount: string, plus = false) => formatMoney(amount, view.currency, i18n.language, { whole: true, plus });
	const day = (date: string) => formatDayWithYear(date, i18n.language);
	let comparison = $derived(loaded?.market.comparison);
	let profits = $derived((comparison?.outcomes ?? []).map((row) => row.profit));
</script>

{#if problem}
	<p role="alert" class="mb-4 text-danger">{problem}</p>
	<button type="button" class="button" onclick={() => { load(); loadChart(selected); }}>{t('retry')}</button>
{:else if !loaded || loaded.currency !== view.currency}
	<p class="text-muted">{t('loading')}</p>
{:else}
	{#if comparison}
		<section class="card mb-4 p-4">
			<h2 class="font-semibold">{t('elsewhere')}</h2>
			<p class="mb-3 text-sm text-muted">{t('elsewhereHint', { date: day(comparison.since), amount: money(comparison.put_in) })}</p>
			<ul class="divide-y divide-line tabular-nums">
				{#each comparison.outcomes as row (row.alternative)}
					<li class={['py-2', row.alternative === 'own' && 'font-semibold']}>
						<div class="flex items-baseline justify-between gap-3">
							<span class="min-w-0">{t(`alt_${row.alternative}`)}</span>
							<span class="shrink-0">{money(row.value)}</span>
						</div>
						<div class="mt-1 flex items-center gap-3 text-xs font-normal">
							<span class="relative h-2 flex-1" aria-hidden="true">
								<span class="absolute -inset-y-1 border-l border-line" style:left="{signedBar('0.00', profits).left}%"></span>
								<span class={['absolute inset-y-0 rounded-sm', isNegative(row.profit) ? 'bg-danger/60' : row.alternative === 'own' ? 'bg-accent' : 'bg-muted/50']} style:left="{signedBar(row.profit, profits).left}%" style:width="{signedBar(row.profit, profits).width}%"></span>
							</span>
							<span class={['w-44 shrink-0 text-right whitespace-nowrap', isNegative(row.profit) ? 'text-danger' : 'text-muted']}>
								{money(row.profit, true)}{row.yearly_return === null ? '' : ` · ${t('perYear', { rate: formatPercent(row.yearly_return, i18n.language) })}`}
							</span>
						</div>
					</li>
				{/each}
			</ul>
			<p class="mt-3 text-xs text-muted">
				{comparison.inflation_until ? t('elsewhereNote', { date: day(comparison.inflation_until) }) : t('elsewhereNoteShort')}
			</p>
		</section>
	{/if}

	{#if loaded.market.readings.length}
		<div class="mb-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
			{#each loaded.market.readings as row (row.indicator)}
				<button type="button" aria-pressed={selected === row.indicator} onclick={() => (selected = row.indicator)} class="card flex cursor-pointer flex-col items-start p-3 text-left tabular-nums aria-pressed:border-accent aria-pressed:ring-1 aria-pressed:ring-accent">
					<span class="block text-sm text-muted">{t(`ind_${row.indicator}`)}</span>
					<span class="block text-lg font-semibold">{formatIndicator(row.indicator, row.value, i18n.language)}</span>
					{#if row.year_ago !== null}
						<span class="block text-xs text-muted">{t('yearAgo', { value: formatIndicator(row.indicator, row.year_ago, i18n.language) })}</span>
					{/if}
					{#if row.indicator === 'key_rate' || isMonthly(row.indicator)}
						<span class="block text-xs text-muted">{t(row.indicator === 'key_rate' ? 'sinceDay' : 'upTo', { date: day(row.date) })}</span>
					{/if}
				</button>
			{/each}
		</div>
		{#if chart}
			<LineChart title={t(`ind_${chart.indicator}`)} points={chart.points} format={(value) => formatIndicator(chart?.indicator ?? selected, value, i18n.language)} note={t(`src_${chart.indicator}`)} />
		{/if}
	{:else}
		<p class="py-10 text-center text-muted">{t('marketLoading')}</p>
	{/if}
{/if}
