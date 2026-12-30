<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { books } from '#lib/books.svelte.js';
	import AccountSelect from '#lib/components/AccountSelect.svelte';
	import CategorySelect from '#lib/components/CategorySelect.svelte';
	import PeriodPicker from '#lib/components/PeriodPicker.svelte';
	import TransactionForm from '#lib/components/TransactionForm.svelte';
	import TransactionList from '#lib/components/TransactionList.svelte';
	import { view } from '#lib/currency.svelte.js';
	import { formatMoney, toIsoDate } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { parsePeriod, periodOf, periodRange } from '#lib/period.js';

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

	let range = $derived(month === ALL ? null : periodRange(month));
	let query = $derived({
		date_from: range?.from,
		date_to: range?.to,
		account_id: accountId ? [accountId] : undefined,
		category_id: categoryId,
		person_id: personId,
		reimbursed: !ownOnly,
		text,
		currency: view.currency
	});

	let searchTimer: ReturnType<typeof setTimeout>;
	function search(event: Event & { currentTarget: HTMLInputElement }) {
		const q = event.currentTarget.value;
		clearTimeout(searchTimer);
		searchTimer = setTimeout(() => setFilters({ q }), 300);
	}

	let adding = $state(false);
	let list: TransactionList;
	function added() {
		adding = false;
		list.reload();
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
	<button type="button" class="button-primary ml-auto max-sm:fixed max-sm:right-4 max-sm:bottom-4 max-sm:z-10 max-sm:shadow-lg" onclick={() => (adding = true)}>+ {t('add')}</button>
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

<TransactionList bind:this={list} {query}>
	{#snippet header(result)}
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
	{/snippet}
</TransactionList>

{#if adding}
	<TransactionForm transaction={null} onclose={() => (adding = false)} onsaved={added} />
{/if}
