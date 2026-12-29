<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { listTransactions, type TransactionPage, type TransactionRead } from '#lib/api/index.js';
	import { books } from '#lib/books.svelte.js';
	import AccountSelect from '#lib/components/AccountSelect.svelte';
	import CategorySelect from '#lib/components/CategorySelect.svelte';
	import PeriodPicker from '#lib/components/PeriodPicker.svelte';
	import TransactionForm from '#lib/components/TransactionForm.svelte';
	import TransactionRow from '#lib/components/TransactionRow.svelte';
	import { view } from '#lib/currency.svelte.js';
	import { formatMoney, formatShortDay, toIsoDate } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { parsePeriod, periodOf, periodRange } from '#lib/period.js';
	import { unwrap } from '#lib/request.js';

	const PAGE_SIZE = 200;
	const ALL = 'all';

	// Filters live in the address, so they survive a reload and the back button.
	const numberParam = (name: string) => Number(page.url.searchParams.get(name)) || null;
	// A month, quarter or year.
	let month = $derived.by(() => {
		const asked = page.url.searchParams.get('month') ?? '';
		return asked === ALL || parsePeriod(asked) ? asked : periodOf('month', toIsoDate(new Date()));
	});
	let accountId = $derived(numberParam('account'));
	let categoryId = $derived(numberParam('category'));
	let personId = $derived(numberParam('person'));
	let text = $derived(page.url.searchParams.get('q') ?? '');
	let ownOnly = $derived(page.url.searchParams.has('own'));
	let filtered = $derived(!!(ownOnly || accountId || categoryId || personId || text));

	function setFilters(changes: Record<string, string | number | null>) {
		const url = new URL(page.url.href);
		for (const [name, value] of Object.entries(changes)) {
			if (value) url.searchParams.set(name, String(value));
			else url.searchParams.delete(name);
		}
		goto(url, { replace: true, reset: false });
	}

	let result = $state.raw<TransactionPage | null>(null);
	let problem = $state('');
	let latestRequest = 0;

	async function load(offset = 0) {
		const request = ++latestRequest;
		const range = month === ALL ? null : periodRange(month);
		const query = {
			date_from: range?.from,
			date_to: range?.to,
			account_id: accountId ? [accountId] : undefined,
			category_id: categoryId,
			person_id: personId,
			reimbursed: !ownOnly,
			text,
			currency: view.currency,
			limit: PAGE_SIZE,
			offset
		};
		try {
			const next = await unwrap(listTransactions({ query }));
			// A slow answer must not replace the one to a newer question.
			if (request !== latestRequest) return;
			result = offset && result ? { ...next, items: [...result.items, ...next.items] } : next;
			problem = '';
		} catch (error) {
			if (request === latestRequest) problem = error instanceof Error ? error.message : String(error);
		}
	}
	$effect(() => {
		load();
	});

	const startsDay = (index: number) => result?.items[index].date !== result?.items[index - 1]?.date;

	let searchTimer: ReturnType<typeof setTimeout>;
	function search(event: Event & { currentTarget: HTMLInputElement }) {
		const q = event.currentTarget.value;
		clearTimeout(searchTimer);
		searchTimer = setTimeout(() => setFilters({ q }), 300);
	}

	let editing = $state.raw<TransactionRead | 'new' | null>(null);
	function saved() {
		editing = null;
		load();
		books.loadAccounts();
	}
</script>

<div class="mb-4 flex flex-wrap items-center gap-2">
	{#if month === ALL}
		<h1 class="text-2xl font-semibold">{t('allTime')}</h1>
		<button type="button" class="link ml-2 min-h-11" onclick={() => setFilters({ month: null })}>{t('byMonth')}</button>
	{:else}
		<PeriodPicker period={month} onchange={(next) => setFilters({ month: next })} />
		<button type="button" class="link min-h-11 whitespace-nowrap sm:ml-2" onclick={() => setFilters({ month: ALL })}>{t('allTime')}</button>
	{/if}
	<button type="button" class="button-primary ml-auto max-sm:fixed max-sm:right-4 max-sm:bottom-4 max-sm:z-10 max-sm:shadow-lg" onclick={() => (editing = 'new')}>+ {t('add')}</button>
</div>

<div class="mb-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
	<input class="field max-sm:col-span-2" type="search" placeholder={t('search')} aria-label={t('search')} value={text} oninput={search} />
	<CategorySelect label={t('category')} empty={t('allCategories')} bind:value={() => categoryId, (category) => setFilters({ category })} />
	<AccountSelect label={t('account')} empty={t('allAccounts')} bind:value={() => accountId, (account) => setFilters({ account })} />
	<select class="field max-sm:col-span-2" aria-label={t('forWhom')} bind:value={() => personId, (person) => setFilters({ person })}>
		<option value={null}>{t('everyone')}</option>
		{#each books.people as person (person.id)}<option value={person.id}>{person.name}</option>{/each}
	</select>
</div>

{#if ownOnly}<p class="mb-4 text-sm text-muted">{t('withoutReimbursed')}</p>{/if}

{#if problem}
	<p role="alert" class="mb-4 text-danger">{problem}</p>
	<button type="button" class="button" onclick={() => load()}>{t('retry')}</button>
{:else if !result}
	<p class="text-muted">{t('loading')}</p>
{:else}
	<dl class="card mb-3 flex flex-wrap items-baseline gap-x-6 gap-y-1 px-3 py-2 tabular-nums">
		<div class="flex items-baseline gap-2">
			<dt class="text-sm text-muted">{t('spent')}</dt>
			<dd class="font-semibold">{formatMoney(result.spent, result.currency, i18n.language, { whole: true })}</dd>
		</div>
		<div class="flex items-baseline gap-2">
			<dt class="text-sm text-muted">{t('earned')}</dt>
			<dd class="font-semibold text-income">{formatMoney(result.earned, result.currency, i18n.language, { whole: true })}</dd>
		</div>
		<div class="flex items-baseline gap-2">
			<dt class="text-sm text-muted">{t('count')}</dt>
			<dd class="font-semibold">{result.total}</dd>
		</div>
		{#if filtered}
			<button type="button" class="link ml-auto text-sm" onclick={() => setFilters({ q: null, account: null, category: null, person: null, own: null })}>{t('clearFilters')}</button>
		{/if}
	</dl>

	{#if result.items.length}
		<div class="card mb-5 overflow-hidden">
			<div class="flex gap-3 border-b border-line px-3 py-1.5 text-xs text-muted max-sm:hidden" aria-hidden="true">
				<span class="w-16">{t('date')}</span>
				<span class="w-44">{t('category')}</span>
				<span class="flex-1">{t('details')}</span>
				<span class="w-40">{t('account')}</span>
				<span class="w-28 text-right">{t('amount')}</span>
			</div>
			{#each result.items as transaction, index (transaction.id)}
				<div class={index && startsDay(index) ? 'border-t border-line' : ''}>
					<TransactionRow day={startsDay(index) ? formatShortDay(transaction.date, i18n.language) : ''} {transaction} onclick={() => (editing = transaction)} />
				</div>
			{/each}
		</div>
	{:else}
		<p class="py-10 text-center text-muted">{t('nothingFound')}</p>
	{/if}
	{#if result.items.length < result.total}
		<button type="button" class="button w-full" onclick={() => load(result?.items.length)}>{t('showMore')}</button>
	{/if}
{/if}

{#if editing}
	<TransactionForm transaction={editing === 'new' ? null : editing} onclose={() => (editing = null)} onsaved={saved} />
{/if}
