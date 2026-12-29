<script lang="ts">
	import { page } from '$app/state';
	import type { AccountRead, EntryRead } from '#lib/api/index.js';
	import { books } from '#lib/books.svelte.js';
	import AccountForm from '#lib/components/AccountForm.svelte';
	import BalanceForm from '#lib/components/BalanceForm.svelte';
	import PersonForm from '#lib/components/PersonForm.svelte';
	import { checkIsDue } from '#lib/checks.js';
	import { view } from '#lib/currency.svelte.js';
	import { formatMoney, formatShortDay, isNegative, toIsoDate } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';

	let active = $derived(books.accounts.filter((account) => !account.archived));
	const isDue = (account: AccountRead) => checkIsDue(account, toIsoDate(new Date()));
	let due = $derived(active.filter(isDue));
	// Leave the list by itself once everything has been checked.
	let wantsDue = $state(page.url.searchParams.has('due'));
	let onlyDue = $derived(wantsDue && due.length > 0);
	const byBank = (a: AccountRead, b: AccountRead) =>
		(a.institution ?? '\uffff').localeCompare(b.institution ?? '\uffff', i18n.language) || a.id - b.id;
	const heldBy = (id: number | null) => active.filter((a) => a.holder_id === id).sort(byBank);
	let groups = $derived(
		[
			...books.people.map(({ id, name }) => ({ id, name, accounts: heldBy(id) })),
			{ id: null, name: t('noHolder'), accounts: heldBy(null) }
		].filter((group) => (onlyDue ? group.accounts.some(isDue) : group.accounts.length))
	);

	const valueOf = (account: AccountRead) =>
		view.currency === 'USD' ? account.balance_usd : account.balance_uah;

	/** Exact sum of amounts that all have two decimal places. */
	function total(accounts: AccountRead[]): string {
		const cents = accounts.reduce((sum, a) => sum + BigInt((valueOf(a) ?? '0.00').replace('.', '')), 0n);
		const digits = String(cents < 0n ? -cents : cents).padStart(3, '0');
		return `${cents < 0n ? '-' : ''}${digits.slice(0, -2)}.${digits.slice(-2)}`;
	}

	let editing = $state.raw<AccountRead | 'new' | null>(null);
	let renaming = $state.raw<EntryRead | null>(null);
	let checking = $state.raw<AccountRead | null>(null);
	function saved() {
		editing = null;
		checking = null;
		books.loadAccounts();
	}
</script>

<div class="mb-6 flex items-end justify-between gap-4">
	<div>
		<h1 class="text-sm text-muted">{t('netWorth')}</h1>
		<p class="text-3xl font-semibold tabular-nums">{formatMoney(total(active), view.currency, i18n.language, { whole: true })}</p>
		{#if due.length}
			<button type="button" class="link min-h-9 text-sm" aria-pressed={onlyDue} onclick={() => (wantsDue = !onlyDue)}>
				{onlyDue ? t('showAllAccounts') : t('checksDue', { count: String(due.length) })}
			</button>
		{/if}
	</div>
	<button type="button" class="button-primary" onclick={() => (editing = 'new')}>+ {t('addAccount')}</button>
</div>

{#each groups as { id, name, accounts } (id)}
		<section class="mb-6">
			<h2 class="mb-2 flex justify-between text-sm font-medium text-muted">
				{#if id === null}
					<span>{name}</span>
				{:else}
					<button type="button" class="cursor-pointer hover:underline" aria-label="{t('rename')}: {name}" onclick={() => (renaming = { id, name })}>{name} ✎</button>
				{/if}
				<span class="tabular-nums">{formatMoney(total(accounts), view.currency, i18n.language, { whole: true })}</span>
			</h2>
			<ul class="card divide-y divide-line">
				{#each onlyDue ? accounts.filter(isDue) : accounts as account (account.id)}
					<li class="flex items-center gap-4 px-4 py-3">
						<div class="min-w-0 flex-1">
							<a class="font-medium hover:underline" href="/transactions?account={account.id}&month=all">{account.name}</a>
							<p class="text-sm text-muted">
								{[
									account.institution,
									account.is_business && t('business'),
									account.purpose === 'everyday' && account.type === 'liability' && t('debt'),
									account.purpose !== 'everyday' && t(`purpose_${account.purpose}`)
								]
									.filter(Boolean)
									.join(' · ')}
							</p>
							<p class={['text-sm', isDue(account) ? 'font-medium text-danger' : 'text-muted']}>
								{#if account.value !== null}
									{t('putIn', { amount: formatMoney(account.balance, account.currency, i18n.language, { whole: true }) })}
								{:else if account.last_checked}
									{t('checked', { date: formatShortDay(account.last_checked, i18n.language) })}
								{:else}
									{t('neverChecked')}
								{/if}
							</p>
						</div>
						<div class="text-right tabular-nums">
							<p class={['font-medium', isNegative(account.balance) && 'text-danger']}>{formatMoney(account.value ?? account.balance, account.currency, i18n.language)}</p>
							{#if account.currency !== view.currency}
								<p class="text-sm text-muted">
									{valueOf(account) === null ? t('noRate') : formatMoney(valueOf(account)!, view.currency, i18n.language, { whole: true })}
								</p>
							{/if}
						</div>
						<div class="flex flex-col items-end sm:flex-row sm:gap-4">
							{#if account.value === null}
								<button type="button" class="link min-h-9 text-sm sm:min-h-11" aria-label="{t('check')}: {account.name}" onclick={() => (checking = account)}>{t('check')}</button>
							{:else}
								<a class="link flex min-h-9 items-center text-sm sm:min-h-11" href="/investments" aria-label="{t('details')}: {account.name}">{t('details')}</a>
							{/if}
							<button type="button" class="link min-h-9 text-sm sm:min-h-11" aria-label="{t('edit')}: {account.name}" onclick={() => (editing = account)}>{t('edit')}</button>
						</div>
					</li>
				{/each}
			</ul>
		</section>
{/each}
{#if !active.length}<p class="py-10 text-center text-muted">{t('noAccounts')}</p>{/if}

{#if editing}
	<AccountForm account={editing === 'new' ? null : editing} onclose={() => (editing = null)} onsaved={saved} />
{/if}
{#if checking}
	<BalanceForm account={checking} onclose={() => (checking = null)} onsaved={saved} onchanged={() => books.loadAccounts()} />
{/if}
{#if renaming}
	<PersonForm person={renaming} onclose={() => (renaming = null)} onsaved={() => { renaming = null; books.load(); }} />
{/if}
