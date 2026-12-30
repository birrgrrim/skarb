<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { getMonths, getSummary, type MonthTotal, type ReportSummary } from '#lib/api/index.js';
	import { books } from '#lib/books.svelte.js';
	import CategoryForm from '#lib/components/CategoryForm.svelte';
	import HistoryView from '#lib/components/HistoryView.svelte';
	import { view } from '#lib/currency.svelte.js';
	import { addMoney, formatMoney, symbolOf, toIsoDate } from '#lib/format.js';
	import { averageMonth } from '#lib/history.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { shareOf } from '#lib/overview.js';
	import { historyPeriod } from '#lib/period.js';
	import { unwrap } from '#lib/request.js';

	const today = toIsoDate(new Date());
	let id = $derived(Number(page.params.id));
	let category = $derived(books.categoryById.get(id));
	let parent = $derived(books.categoryById.get(category?.parent_id ?? -1));
	let isIncome = $derived(category?.type === 'income');
	let { period, range, last } = $derived(historyPeriod(page.url, today));
	let ownOnly = $derived(page.url.searchParams.has('own'));
	let canHide = $derived(!isIncome && books.tags.some((tag) => tag.is_reimbursed));

	interface Loaded {
		id: number;
		currency: string;
		months: MonthTotal[];
		summary: ReportSummary;
	}
	let loaded = $state.raw<Loaded | null>(null);
	let problem = $state('');
	let latestRequest = 0;
	async function load() {
		const request = ++latestRequest;
		const currency = view.currency;
		const shared = { reimbursed: !ownOnly, currency };
		const asked = id;
		try {
			const [months, summary] = await Promise.all([
				unwrap(getMonths({ query: { ...shared, last, category_id: asked } })),
				unwrap(getSummary({ query: { ...shared, date_from: range.from, date_to: range.to } }))
			]);
			if (request !== latestRequest) return;
			loaded = { id: asked, currency, months, summary };
			problem = '';
		} catch (error) {
			if (request === latestRequest) problem = error instanceof Error ? error.message : String(error);
		}
	}
	$effect(() => {
		if (category) load();
	});

	let months = $derived((loaded?.months ?? []).map((row) => ({ month: row.month, amount: isIncome ? row.earned : row.spent })));
	let parts = $derived((loaded?.summary.categories ?? []).filter((row) => row.category_id === id || books.categoryById.get(row.category_id)?.parent_id === id));
	let total = $derived(parts.map((row) => row.amount).reduce(addMoney, '0.00'));
	let hasParts = $derived(parts.some((row) => row.category_id !== id));

	function setOwn(own: boolean) {
		const url = new URL(page.url.href);
		if (own) url.searchParams.set('own', '1');
		else url.searchParams.delete('own');
		goto(url, { replace: true, reset: false });
	}
	const own = $derived(ownOnly ? '&own=1' : '');
	let editing = $state(false);
</script>

{#snippet part(name: string, amount: string)}
	<span class="w-32 shrink-0 truncate sm:w-40">{name}</span>
	<span class="h-2 min-w-0 flex-1"><span class="block h-full rounded-r bg-accent" style:width="{shareOf(amount, total)}%"></span></span>
	<span class="shrink-0 text-right font-medium">{formatMoney(amount, view.currency, i18n.language, { whole: true })}</span>
{/snippet}

{#if !category}
	<p class="py-10 text-center text-muted">{t('notFound')}</p>
{:else if problem}
	<p role="alert" class="mb-4 text-danger">{problem}</p>
	<button type="button" class="button" onclick={load}>{t('retry')}</button>
{:else if !loaded || loaded.id !== id || loaded.currency !== view.currency}
	<p class="text-muted">{t('loading')}</p>
{:else}
	<HistoryView
		title={category.name}
		subtitle={parent?.name ?? t(isIncome ? 'incomeCategories' : 'expenseCategories')}
		figures={[
			{ label: t('monthlyAverage'), amount: averageMonth(months, today) },
			{ label: t('lastMonths'), amount: months.map((row) => row.amount).reduce(addMoney, '0.00') }
		]}
		currency={view.currency}
		chartTitle={t('byMonths', { currency: symbolOf(view.currency) })}
		{months}
		{period}
		{range}
		changes={[{ label: t(isIncome ? 'earned' : 'spent'), amount: total }]}
		filter={{ category_id: id, reimbursed: !ownOnly }}
		allHref="/transactions?category={id}&month=all{own}"
		onchanged={load}
	>
		{#snippet actions()}
			{#if canHide}
				<label class="flex min-h-9 cursor-pointer items-center gap-2 text-sm">
					<input class="size-4 accent-accent" type="checkbox" bind:checked={() => ownOnly, setOwn} />
					{t('withoutReimbursed')}
				</label>
			{/if}
			<button type="button" class="link min-h-9 text-sm" onclick={() => (editing = true)}>{t('edit')}</button>
		{/snippet}
		{#if hasParts}
			<section class="card mb-3 px-4 py-2 text-sm tabular-nums">
				<h3 class="sr-only">{t('subcategories')}</h3>
				{#each parts as row (row.category_id)}
					{#if row.category_id === id}
						<div class="flex min-h-9 items-center gap-3">{@render part(t('noSubcategory'), row.amount)}</div>
					{:else}
						<a class="flex min-h-9 items-center gap-3 hover:opacity-80" href="/categories/{row.category_id}?month={period}{own}">
							{@render part(books.categoryById.get(row.category_id)?.name ?? '', row.amount)}
						</a>
					{/if}
				{/each}
			</section>
		{/if}
	</HistoryView>
{/if}

{#if editing && category}
	<CategoryForm type={isIncome ? 'income' : 'expense'} {category} onclose={() => (editing = false)} onsaved={() => { editing = false; books.load(); }} />
{/if}
