<script lang="ts">
	import { confirmDrafts, type DraftRead } from '#lib/api/index.js';
	import { books } from '#lib/books.svelte.js';
	import TradeForm from '#lib/components/TradeForm.svelte';
	import TransactionForm from '#lib/components/TransactionForm.svelte';
	import TransactionRow from '#lib/components/TransactionRow.svelte';
	import { formatMoney, formatQuantity, formatShortDay } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import type { Entry } from '#lib/transaction.js';
	import { unwrap } from '#lib/request.js';

	let editing = $state.raw<DraftRead | null>(null);
	let busy = $state(false);
	let problem = $state('');

	// The rest need a look one by one.
	let clear = $derived(books.drafts.filter((d) => !d.question && !d.problem && !d.similar.length && !d.similar_trades.length));
	// Changing what is recorded is a decision of its own.
	let batches = $derived(
		[
			{ key: 'draftsConfirmAll' as const, ids: clear.filter((d) => !d.replaces).map((d) => d.id) },
			{ key: 'draftsConfirmChanges' as const, ids: clear.filter((d) => d.replaces).map((d) => d.id) }
		].filter(({ ids }) => ids.length)
	);

	/** Everything that a correction can change. */
	function describe(entry: Entry & { counterparty?: string }): string {
		const name = (id: number) => books.accountById.get(id)?.name ?? books.categoryById.get(id)?.name;
		return [
			formatShortDay(entry.date, i18n.language),
			...entry.postings.map((p) =>
				[name(p.account_id), formatMoney(p.amount, p.currency, i18n.language), p.person_id && `(${books.personById.get(p.person_id)?.name})`]
					.filter(Boolean)
					.join(' ')
			),
			books.counterpartyById.get(entry.counterparty_id ?? -1)?.name ?? entry.counterparty,
			entry.note,
			...entry.tag_ids.map((id) => books.tagById.get(id)?.name)
		]
			.filter(Boolean)
			.join(' · ');
	}

	async function attempt(action: () => Promise<unknown>) {
		busy = true;
		problem = '';
		try {
			await action();
		} catch (error) {
			problem = error instanceof Error ? error.message : String(error);
		} finally {
			busy = false;
		}
	}
	const reload = () =>
		Promise.all([books.loadDrafts(), books.loadAccounts(), books.loadCounterparties()]);

	// An assistant may have added some since the page was opened.
	$effect(() => {
		attempt(() => books.loadDrafts());
	});

	const confirm = (ids: number[]) =>
		attempt(async () => {
			await unwrap(confirmDrafts({ body: { ids } }));
			await reload();
		});

	function saved() {
		editing = null;
		attempt(reload);
	}
</script>

<h1 class="mb-2 text-xl font-semibold sm:text-2xl">{t('drafts')}</h1>
<p class="mb-4 text-muted">{t(books.drafts.length ? 'draftsHint' : 'draftsEmpty')}</p>

{#if problem}<p role="alert" class="mb-4 text-danger">{problem}</p>{/if}
{#if batches.length}
	<div class="mb-4 flex flex-wrap gap-2">
		{#each batches as { key, ids } (key)}
			<button type="button" class="button-primary" disabled={busy} onclick={() => confirm(ids)}>{t(key, { count: String(ids.length) })}</button>
		{/each}
	</div>
{/if}

{#if books.drafts.length}
	<div class="card divide-y divide-line overflow-hidden">
		{#each books.drafts as draft (draft.id)}
			<div>
				{#if draft.trade}
					<button type="button" onclick={() => (editing = draft)} class="flex min-h-10 w-full cursor-pointer items-center gap-3 px-3 py-1 text-left text-sm hover:bg-page focus-visible:-outline-offset-2 sm:min-h-8">
						<span class="w-14 shrink-0 whitespace-nowrap text-muted tabular-nums max-sm:text-xs sm:w-16">{formatShortDay(draft.date, i18n.language)}</span>
						<span class="min-w-0 flex-1 gap-3 max-sm:truncate sm:flex">
							<span class="font-medium sm:w-44 sm:shrink-0">{t(`event_${draft.trade.kind}`)}</span>
							<span class="text-muted">{draft.trade.security}{Number(draft.trade.quantity) ? ` · ${formatQuantity(String(draft.trade.quantity), i18n.language)}` : ''}</span>
						</span>
						<span class="shrink-0 font-medium whitespace-nowrap tabular-nums">{formatMoney(String(draft.trade.amount), 'UAH', i18n.language)}</span>
					</button>
				{:else}
					<TransactionRow day={formatShortDay(draft.date, i18n.language)} transaction={draft} onclick={() => (editing = draft)} />
				{/if}
				{#if draft.replaces || draft.problem || draft.similar.length || draft.similar_trades.length || draft.question}
					<ul class="space-y-1 px-3 pb-2 text-sm sm:pl-22">
						{#if draft.replaces}
							<li class="text-muted">{t('draftBefore')} {describe(draft.replaces)}</li>
							{#if !draft.problem}<li>{t('draftAfter')} {describe(draft)}</li>{/if}
						{/if}
						{#if draft.problem}<li class="text-danger">{draft.problem}</li>{/if}
						{#if draft.similar.length || draft.similar_trades.length}<li class="text-danger">{t('draftIsSimilar')}</li>{/if}
						{#if draft.question}<li>{draft.question}</li>{/if}
					</ul>
				{/if}
			</div>
		{/each}
	</div>
{/if}

{#if editing?.trade}
	<TradeForm draft={editing} onclose={() => (editing = null)} onsaved={saved} />
{:else if editing}
	<TransactionForm draft={editing} onclose={() => (editing = null)} onsaved={saved} />
{/if}
