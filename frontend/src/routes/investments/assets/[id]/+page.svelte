<script lang="ts">
	import { page } from '$app/state';
	import { getAsset, getInvestmentPeriod, type Asset, type InvestmentPeriod } from '#lib/api/index.js';
	import EventList from '#lib/components/EventList.svelte';
	import HistoryView from '#lib/components/HistoryView.svelte';
	import LineChart from '#lib/components/LineChart.svelte';
	import { view } from '#lib/currency.svelte.js';
	import { formatMoney, formatPercent, formatQuantity, formatShortDay, negate, symbolOf, toIsoDate } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { gainSoFar } from '#lib/assets.js';
	import { historyPeriod } from '#lib/period.js';
	import { unwrap } from '#lib/request.js';

	const today = toIsoDate(new Date());
	let id = $derived(Number(page.params.id));
	let { period, range, last } = $derived(historyPeriod(page.url, today));

	let loaded = $state.raw<{ id: number; currency: string; asset: Asset; report: InvestmentPeriod } | null>(null);
	let problem = $state('');
	let latestRequest = 0;
	async function load() {
		const request = ++latestRequest;
		const currency = view.currency;
		const asked = id;
		try {
			const [asset, report] = await Promise.all([
				unwrap(getAsset({ path: { security_id: asked }, query: { currency } })),
				unwrap(getInvestmentPeriod({ query: { date_from: range.from, date_to: range.to, currency } }))
			]);
			if (request !== latestRequest) return;
			loaded = { id: asked, currency, asset, report };
			problem = '';
		} catch (error) {
			if (request === latestRequest) problem = error instanceof Error ? error.message : String(error);
		}
	}
	$effect(() => {
		load();
	});

	let asset = $derived(loaded?.asset);
	let position = $derived(asset?.position);
	let isHeld = $derived(Number(position?.quantity) > 0);
	let change = $derived(loaded?.report.assets.find((row) => row.security_id === id));
	const percent = (label: string, rate: number | null | undefined, plus = true) =>
		rate == null ? [] : [{ label, text: formatPercent(rate, i18n.language, plus) }];
	const some = (label: string, amount: string | undefined, plus = false) =>
		amount && /[1-9]/.test(amount) ? [{ label, amount, plus }] : [];
</script>

{#if problem}
	<p role="alert" class="mb-4 text-danger">{problem}</p>
	<button type="button" class="button" onclick={load}>{t('retry')}</button>
{:else if !loaded || !asset || !position || loaded.id !== id || loaded.currency !== view.currency}
	<p class="text-muted">{t('loading')}</p>
{:else}
	<HistoryView
		title={position.name}
		subtitle={isHeld && position.price
			? `${formatQuantity(position.quantity, i18n.language)} × ${formatMoney(position.price, position.price_currency, i18n.language)}${position.price_date ? ` · ${t(position.is_quoted ? 'priceOf' : 'priceOfTrade', { date: formatShortDay(position.price_date, i18n.language) })}` : ''}`
			: t('soldOut')}
		figures={[
			...(isHeld ? [{ label: t('worthNow'), amount: position.value }] : []),
			{ label: t('earnedInAll'), amount: position.profit, plus: true },
			...percent(t('returnYearly'), position.yearly_return, false),
			...percent(t('returnSoFar'), gainSoFar(position)),
			...percent(t('return30'), asset.last_30_days),
			...percent(t('return365'), asset.last_365_days),
			...some(t('investmentCost'), position.cost),
			...some(t('investmentIncome'), position.income),
			...some(t('taxWithheld'), position.tax),
			...some(t('gainedOnSales'), position.realized, true)
		]}
		currency={view.currency}
		chartTitle={t('valueByMonths', { currency: symbolOf(view.currency) })}
		months={asset.months.filter((row) => row.month <= last).slice(-12).map((row) => ({ month: row.month, amount: row.value }))}
		{period}
		{range}
		changes={[
			{ label: t('openingBalance'), amount: change?.opening ?? '0.00' },
			...some(t('bought'), change?.bought, true),
			...some(t('soldFor'), change && negate(change.sold)),
			{ label: t('priceChange'), amount: change?.price_change ?? '0.00', plus: true },
			{ label: t('closingBalance'), amount: change?.closing ?? '0.00' },
			...some(t('investmentIncome'), change?.income, true)
		]}
	>
		{#snippet chart()}
			{#if asset.prices.length}<LineChart title={t('priceOfOne')} points={asset.prices.map(({ date, price }) => ({ date, value: price }))} format={(price) => formatMoney(Number(price).toFixed(2), view.currency, i18n.language)} />{/if}
		{/snippet}
		{#snippet list()}<EventList {range} assetId={id} names={new Map([[id, position.name]])} onchanged={load} />{/snippet}
	</HistoryView>
{/if}
