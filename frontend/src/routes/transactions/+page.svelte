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
	import { formatDay, formatDayWithYear, formatMoney, toIsoDate } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { parsePeriod, periodOf, periodRange } from '#lib/period.js';
	import { unwrap } from '#lib/request.js';

	const PAGE_SIZE = 100;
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

	let days = $derived(Object.entries(Object.groupBy(result?.items ?? [], (item) => item.date)));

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
	<dl class="card mb-6 flex flex-wrap gap-x-10 gap-y-2 p-4 tabular-nums">
		<div>
			<dt class="text-sm text-muted">{t('spent')}</dt>
			<dd class="text-xl font-semibold">{formatMoney(result.spent, result.currency, i18n.language, { whole: true })}</dd>
		</div>
		<div>
			<dt class="text-sm text-muted">{t('earned')}</dt>
			<dd class="text-xl font-semibold text-income">{formatMoney(result.earned, result.currency, i18n.language, { whole: true })}</dd>
		</div>
		<div>
			<dt class="text-sm text-muted">{t('count')}</dt>
			<dd class="text-xl font-semibold">{result.total}</dd>
		</div>
		{#if filtered}
			<button type="button" class="link ml-auto min-h-11" onclick={() => setFilters({ q: null, account: null, category: null, person: null, own: null })}>{t('clearFilters')}</button>
		{/if}
	</dl>

	{#each days as [date, items] (date)}
		<section class="mb-5">
			<h2 class="mb-2 text-sm font-medium text-muted">
				{month === ALL ? formatDayWithYear(date, i18n.language) : formatDay(date, i18n.language)}
			</h2>
			<div class="card divide-y divide-line overflow-hidden">
				{#each items ?? [] as transaction (transaction.id)}
					<TransactionRow {transaction} onclick={() => (editing = transaction)} />
				{/each}
			</div>
		</section>
	{:else}
		<p class="py-10 text-center text-muted">{t('nothingFound')}</p>
	{/each}
	{#if result.items.length < result.total}
		<button type="button" class="button w-full" onclick={() => load(result?.items.length)}>{t('showMore')}</button>
	{/if}
{/if}

{#if editing}
	<TransactionForm transaction={editing === 'new' ? null : editing} onclose={() => (editing = null)} onsaved={saved} />
{/if}
