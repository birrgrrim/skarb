<script lang="ts">
	import type { Snippet } from 'svelte';
	import { listTransactions, type ListTransactionsData, type TransactionPage, type TransactionRead } from '#lib/api/index.js';
	import { books } from '#lib/books.svelte.js';
	import TransactionForm from '#lib/components/TransactionForm.svelte';
	import TransactionRow from '#lib/components/TransactionRow.svelte';
	import { formatShortDay } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { unwrap } from '#lib/request.js';

	interface Props {
		query: NonNullable<ListTransactionsData['query']>;
		/** Totals above the list. */
		header?: Snippet<[TransactionPage]>;
		/** After a transaction was changed or deleted here. */
		onchanged?: () => void;
	}
	let { query, header, onchanged }: Props = $props();

	const PAGE_SIZE = 200;
	let result = $state.raw<TransactionPage | null>(null);
	let problem = $state('');
	let latestRequest = 0;

	async function load(offset = 0) {
		const request = ++latestRequest;
		try {
			const next = await unwrap(listTransactions({ query: { ...query, limit: PAGE_SIZE, offset } }));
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
	export function reload() {
		load();
	}

	let accountId = $derived(query.account_id?.length === 1 ? query.account_id[0] : undefined);
	const startsDay = (index: number) => result?.items[index].date !== result?.items[index - 1]?.date;

	let editing = $state.raw<TransactionRead | null>(null);
	function saved() {
		editing = null;
		load();
		books.loadAccounts();
		onchanged?.();
	}
</script>

{#if problem}
	<p role="alert" class="mb-4 text-danger">{problem}</p>
	<button type="button" class="button" onclick={() => load()}>{t('retry')}</button>
{:else if !result}
	<p class="text-muted">{t('loading')}</p>
{:else}
	{@render header?.(result)}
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
					<TransactionRow day={startsDay(index) ? formatShortDay(transaction.date, i18n.language) : ''} {transaction} {accountId} onclick={() => (editing = transaction)} />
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
	<TransactionForm transaction={editing} onclose={() => (editing = null)} onsaved={saved} />
{/if}
