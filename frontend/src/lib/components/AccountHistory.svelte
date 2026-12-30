<!-- The page of one account, among the accounts or among the debts. -->
<script lang="ts">
	import { page } from '$app/state';
	import { getAccountMonths, type AccountMonth } from '#lib/api/index.js';
	import { books } from '#lib/books.svelte.js';
	import AccountForm from '#lib/components/AccountForm.svelte';
	import BalanceForm from '#lib/components/BalanceForm.svelte';
	import HistoryView from '#lib/components/HistoryView.svelte';
	import LoanCalendar from '#lib/components/LoanCalendar.svelte';
	import { formatShortDay, symbolOf, toIsoDate } from '#lib/format.js';
	import { accountChanges } from '#lib/history.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { historyPeriod } from '#lib/period.js';
	import { unwrap } from '#lib/request.js';

	const today = toIsoDate(new Date());
	let id = $derived(Number(page.params.id));
	let account = $derived(books.accountById.get(id));
	let holdsSecurities = $derived(account?.value != null);
	let { period, range, last } = $derived(historyPeriod(page.url, today));

	let loaded = $state.raw<{ id: number; months: AccountMonth[] } | null>(null);
	let problem = $state('');
	let latestRequest = 0;
	async function load() {
		const request = ++latestRequest;
		const asked = id;
		try {
			const months = await unwrap(getAccountMonths({ path: { account_id: asked }, query: { last } }));
			if (request !== latestRequest) return;
			loaded = { id: asked, months };
			problem = '';
		} catch (error) {
			if (request === latestRequest) problem = error instanceof Error ? error.message : String(error);
		}
	}
	$effect(() => {
		if (account) load();
	});

	let changes = $derived(accountChanges((loaded?.months ?? []).filter((row) => row.month >= range.from && row.month <= range.to)));
	let form = $state<'edit' | 'check' | null>(null);
	function saved() {
		form = null;
		books.loadAccounts();
		load();
	}
</script>

{#if !account}
	<p class="py-10 text-center text-muted">{t('notFound')}</p>
{:else if problem}
	<p role="alert" class="mb-4 text-danger">{problem}</p>
	<button type="button" class="button" onclick={load}>{t('retry')}</button>
{:else if !loaded || loaded.id !== id}
	<p class="text-muted">{t('loading')}</p>
{:else}
	<HistoryView
		title={account.name}
		subtitle={[
			account.institution,
			books.personById.get(account.holder_id ?? -1)?.name,
			!holdsSecurities && (account.last_checked ? t('checked', { date: formatShortDay(account.last_checked, i18n.language) }) : t('neverChecked'))
		].filter(Boolean).join(' · ')}
		figures={[{ label: t(holdsSecurities ? 'worthNow' : 'balanceNow'), amount: account.value ?? account.balance }]}
		currency={account.currency}
		chartTitle={t(holdsSecurities ? 'putInByMonths' : 'balanceByMonths', { currency: symbolOf(account.currency) })}
		months={loaded.months.map((row) => ({ month: row.month, amount: row.closing }))}
		{period}
		{range}
		changes={[
			{ label: t('openingBalance'), amount: changes.opening },
			{ label: t('moneyIn'), amount: changes.received, plus: true },
			{ label: t('moneyOut'), amount: changes.sent },
			...(Number(changes.corrections) ? [{ label: t('corrections'), amount: changes.corrections, plus: true }] : []),
			{ label: t('closingBalance'), amount: changes.closing }
		]}
		filter={{ account_id: [id] }}
		allHref="/transactions?account={id}&month=all"
		onchanged={() => { books.loadAccounts(); load(); }}
	>
		{#snippet chart()}
			{#if account.type === 'liability' && account.purpose === 'debt'}<LoanCalendar {account} />{/if}
		{/snippet}
		{#snippet actions()}
			{#if holdsSecurities}
				<a class="link flex min-h-9 items-center text-sm" href="/investments">{t('details')}</a>
			{:else}
				<button type="button" class="link min-h-9 text-sm" onclick={() => (form = 'check')}>{t('check')}</button>
			{/if}
			<button type="button" class="link min-h-9 text-sm" onclick={() => (form = 'edit')}>{t('edit')}</button>
		{/snippet}
	</HistoryView>
{/if}

{#if account && form === 'edit'}
	<AccountForm {account} onclose={() => (form = null)} onsaved={saved} />
{:else if account && form === 'check'}
	<BalanceForm {account} onclose={() => (form = null)} onsaved={saved} onchanged={() => { books.loadAccounts(); load(); }} />
{/if}
