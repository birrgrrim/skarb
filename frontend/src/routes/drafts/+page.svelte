<script lang="ts">
	import { confirmDrafts, type DraftRead } from '#lib/api/index.js';
	import { books } from '#lib/books.svelte.js';
	import TransactionForm from '#lib/components/TransactionForm.svelte';
	import TransactionRow from '#lib/components/TransactionRow.svelte';
	import { formatDayWithYear } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { unwrap } from '#lib/request.js';

	let editing = $state.raw<DraftRead | null>(null);
	let busy = $state(false);
	let problem = $state('');

	// The rest need a look one by one.
	let clear = $derived(
		books.drafts.filter((d) => !d.question && !d.problem && !d.similar.length).map((d) => d.id)
	);
	let days = $derived(Object.entries(Object.groupBy(books.drafts, (draft) => draft.date)));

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

	const confirmClear = () =>
		attempt(async () => {
			await unwrap(confirmDrafts({ body: { ids: clear } }));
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
{#if clear.length}
	<button type="button" class="button-primary mb-4" disabled={busy} onclick={confirmClear}>
		{t('draftsConfirmAll', { count: String(clear.length) })}
	</button>
{/if}

{#each days as [date, drafts] (date)}
	<section class="mb-5">
		<h2 class="mb-2 text-sm font-medium text-muted">{formatDayWithYear(date, i18n.language)}</h2>
		<div class="card divide-y divide-line overflow-hidden">
			{#each drafts ?? [] as draft (draft.id)}
				<div>
					<TransactionRow transaction={draft} onclick={() => (editing = draft)} />
					{#if draft.problem || draft.similar.length || draft.question}
						<ul class="space-y-1 px-4 pb-3 text-sm">
							{#if draft.problem}<li class="text-danger">{draft.problem}</li>{/if}
							{#if draft.similar.length}<li class="text-danger">{t('draftIsSimilar')}</li>{/if}
							{#if draft.question}<li>{draft.question}</li>{/if}
						</ul>
					{/if}
				</div>
			{/each}
		</div>
	</section>
{/each}

{#if editing}
	<TransactionForm draft={editing} onclose={() => (editing = null)} onsaved={saved} />
{/if}
