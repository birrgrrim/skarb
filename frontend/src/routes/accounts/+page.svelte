<script lang="ts">
	import type { AccountRead } from '#lib/api/index.js';
	import { books } from '#lib/books.svelte.js';
	import AccountForm from '#lib/components/AccountForm.svelte';
	import { formatMoney, isNegative } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';

	let active = $derived(books.accounts.filter((account) => !account.archived));
	const byBank = (a: AccountRead, b: AccountRead) =>
		(a.institution ?? '\uffff').localeCompare(b.institution ?? '\uffff', i18n.language) || a.id - b.id;
	const heldBy = (id: number | null) => active.filter((a) => a.holder_id === id).sort(byBank);
	let groups = $derived(
		[
			...books.people.map(({ id, name }) => ({ id, name, accounts: heldBy(id) })),
			{ id: null, name: t('noHolder'), accounts: heldBy(null) }
		].filter((group) => group.accounts.length)
	);

	/** Exact sum of amounts that all have two decimal places. */
	function total(accounts: AccountRead[]): string {
		const cents = accounts.reduce((sum, a) => sum + BigInt((a.balance_uah ?? '0.00').replace('.', '')), 0n);
		const digits = String(cents < 0n ? -cents : cents).padStart(3, '0');
		return `${cents < 0n ? '-' : ''}${digits.slice(0, -2)}.${digits.slice(-2)}`;
	}

	let editing = $state.raw<AccountRead | 'new' | null>(null);
	function saved() {
		editing = null;
		books.loadAccounts();
	}
</script>

<div class="mb-6 flex items-end justify-between gap-4">
	<div>
		<h1 class="text-sm text-muted">{t('netWorth')}</h1>
		<p class="text-3xl font-semibold tabular-nums">{formatMoney(total(active), 'UAH', i18n.language, { whole: true })}</p>
	</div>
	<button type="button" class="button-primary" onclick={() => (editing = 'new')}>+ {t('addAccount')}</button>
</div>

{#each groups as { id, name, accounts } (id)}
		<section class="mb-6">
			<h2 class="mb-2 flex justify-between text-sm font-medium text-muted">
				<span>{name}</span>
				<span class="tabular-nums">{formatMoney(total(accounts), 'UAH', i18n.language, { whole: true })}</span>
			</h2>
			<ul class="card divide-y divide-line">
				{#each accounts as account (account.id)}
					<li class="flex items-center gap-4 px-4 py-3">
						<div class="min-w-0 flex-1">
							<a class="font-medium hover:underline" href="/?account={account.id}&month=all">{account.name}</a>
							<p class="text-sm text-muted">
								{[account.institution, account.is_business && t('business'), account.type === 'liability' && t('debt')].filter(Boolean).join(' · ')}
							</p>
						</div>
						<div class="text-right tabular-nums">
							<p class={['font-medium', isNegative(account.balance) && 'text-danger']}>{formatMoney(account.balance, account.currency, i18n.language)}</p>
							{#if account.currency !== 'UAH'}
								<p class="text-sm text-muted">
									{account.balance_uah === null ? t('noRate') : formatMoney(account.balance_uah, 'UAH', i18n.language, { whole: true })}
								</p>
							{/if}
						</div>
						<button type="button" class="link min-h-11 text-sm" aria-label="{t('edit')}: {account.name}" onclick={() => (editing = account)}>{t('edit')}</button>
					</li>
				{/each}
			</ul>
		</section>
{/each}
{#if !active.length}<p class="py-10 text-center text-muted">{t('noAccounts')}</p>{/if}

{#if editing}
	<AccountForm account={editing === 'new' ? null : editing} onclose={() => (editing = null)} onsaved={saved} />
{/if}
