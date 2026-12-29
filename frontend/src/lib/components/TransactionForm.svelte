<script lang="ts">
	import {
		confirmDraft,
		createCounterparty,
		createTransaction,
		deleteDraft,
		deleteTransaction,
		listTransactions,
		updateTransaction,
		type DraftRead,
		type TransactionRead
	} from '#lib/api/index.js';
	import { books } from '#lib/books.svelte.js';
	import AccountSelect from '#lib/components/AccountSelect.svelte';
	import CategorySelect from '#lib/components/CategorySelect.svelte';
	import Dialog from '#lib/components/Dialog.svelte';
	import { formatDay, toIsoDate } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { unwrap } from '#lib/request.js';
	import {
		CORRECTION_SOURCE,
		emptyForm,
		emptyLine,
		formFromTransaction,
		operationFromForm,
		summarize,
		type FormState,
		type Kind
	} from '#lib/transaction.js';

	interface Props {
		transaction?: TransactionRead | null;
		/** Saving a draft records it. */
		draft?: DraftRead;
		onclose: () => void;
		onsaved: () => void;
	}
	let { transaction = null, draft, onclose, onsaved }: Props = $props();

	const LAST_ACCOUNT_KEY = 'skarb.lastAccount';
	const CURRENCIES = ['UAH', 'USD', 'EUR', 'GBP', 'PLN', 'CHF', 'CZK', 'JPY'];
	const KINDS: Kind[] = ['expense', 'income', 'transfer'];

	function initialForm(): FormState | null {
		if (transaction?.source === CORRECTION_SOURCE) return null;
		const entry = draft ?? transaction;
		if (entry) {
			const summary = summarize(entry, books.accountById, books.categoryById);
			const name = books.counterpartyById.get(entry.counterparty_id ?? -1)?.name;
			return formFromTransaction(entry, summary, name ?? draft?.counterparty ?? '');
		}
		const active = books.accounts.filter((a) => !a.archived);
		const last = Number(localStorage.getItem(LAST_ACCOUNT_KEY));
		return emptyForm(toIsoDate(new Date()), active.find((a) => a.id === last) ?? active[0]);
	}

	let form = $state(initialForm());
	let busy = $state(false);
	let confirming = $state(false);
	let problem = $state('');

	let account = $derived(books.accountById.get(form?.accountId ?? -1));
	let target = $derived(books.accountById.get(form?.toAccountId ?? -1));
	let isTransfer = $derived(form?.kind === 'transfer');
	let otherCurrency = $derived(isTransfer ? target?.currency : account?.currency);
	let lineCurrency = $derived(isTransfer ? account?.currency : form?.currency);
	let isExchange = $derived(!!otherCurrency && !!lineCurrency && otherCurrency !== lineCurrency);
	let foreign = $derived(lineCurrency === 'UAH' ? otherCurrency : lineCurrency);
	let hasRate = $derived(!!foreign && foreign !== 'UAH' && (!isExchange || [otherCurrency, lineCurrency].includes('UAH')));
	let operation = $derived(form && operationFromForm(form, books.accountById, null));

	const describe = (entry: TransactionRead) =>
		[
			formatDay(entry.date, i18n.language),
			books.counterpartyById.get(entry.counterparty_id ?? -1)?.name,
			entry.note
		]
			.filter(Boolean)
			.join(' · ');

	function changeKind(kind: Kind) {
		if (!form || form.kind === kind) return;
		form.kind = kind;
		form.lines = kind === 'transfer' ? [form.lines[0]] : form.lines;
		// Income and expense have different categories.
		for (const line of form.lines) line.categoryId = null;
		resetExchange();
	}

	function resetExchange() {
		if (!form) return;
		form.otherAmount = '';
		form.rate = '';
	}

	function changeAccount() {
		if (!form) return;
		if (account) form.currency = account.currency;
		resetExchange();
	}

	async function counterpartyId(name: string): Promise<number | null> {
		name = name.trim().replace(/\s+/g, ' ');
		if (!name) return null;
		const same = (other: string) => other.toLowerCase() === name.toLowerCase();
		const existing = books.counterparties.find((c) => same(c.name));
		if (existing) return existing.id;
		const created = await unwrap(createCounterparty({ body: { name } }));
		await books.loadCounterparties();
		return created.id;
	}

	/** Fill in what was used last time for this shop or client. */
	async function suggestCategory() {
		if (!form || form.kind === 'transfer' || form.lines.length > 1) return;
		const name = form.counterparty.trim().toLowerCase();
		const known = books.counterparties.find((c) => c.name.toLowerCase() === name);
		if (!known || form.lines[0].categoryId !== null) return;
		const { data } = await listTransactions({ query: { counterparty_id: known.id, limit: 1 } });
		if (!data?.items.length) return;
		const summary = summarize(data.items[0], books.accountById, books.categoryById);
		// The user may have changed something while the request was running.
		if (summary.kind === 'transfer' || summary.kind === 'other') return;
		if (summary.kind !== form.kind || form.lines[0].categoryId !== null) return;
		if (form.counterparty.trim().toLowerCase() !== name) return;
		form.lines[0].categoryId = summary.lines[0].account_id;
		const reimbursed = data.items[0].tag_ids.filter((id) => books.tagById.get(id)?.is_reimbursed);
		form.tagIds = [...new Set([...form.tagIds, ...reimbursed])];
	}

	async function run(action: () => Promise<unknown>) {
		busy = true;
		problem = '';
		try {
			await action();
			onsaved();
		} catch (error) {
			problem = error instanceof Error ? error.message : String(error);
		} finally {
			busy = false;
		}
	}

	function save(event: SubmitEvent) {
		event.preventDefault();
		run(async () => {
			if (!form) return;
			const id = await counterpartyId(form.counterparty);
			const body = operationFromForm(form, books.accountById, id);
			if (!body) return;
			if (draft) {
				await unwrap(confirmDraft({ path: { draft_id: draft.id }, body }));
				return;
			}
			await unwrap(
				transaction
					? updateTransaction({ path: { transaction_id: transaction.id }, body })
					: createTransaction({ body })
			);
			localStorage.setItem(LAST_ACCOUNT_KEY, String(form.accountId));
		});
	}

	function remove() {
		if (!confirming) {
			confirming = true;
			return;
		}
		if (draft) {
			const path = { draft_id: draft.id };
			run(() => unwrap(deleteDraft({ path })));
		} else if (transaction) {
			const path = { transaction_id: transaction.id };
			run(() => unwrap(deleteTransaction({ path })));
		}
	}
</script>

<Dialog title={t(draft ? 'draft' : transaction ? 'edit' : 'add')} {onclose}>
	<form onsubmit={save} class="space-y-4">
		{#if draft?.question}<p class="rounded border border-line bg-page p-3">{draft.question}</p>{/if}
		{#if draft?.replaces}<p class="text-sm text-muted">{t('draftReplaces')}</p>{/if}
		{#if draft?.problem}<p class="text-danger">{draft.problem}</p>{/if}
		{#if draft?.similar.length}
			<div>
				<p class="label">{t('draftSimilar')}</p>
				<ul class="card divide-y divide-line px-3 text-sm">
					{#each draft.similar as entry (entry.id)}
						<li class="py-2">{describe(entry)}</li>
					{/each}
				</ul>
			</div>
		{/if}
		{#if form}
			<div class="grid grid-cols-3 gap-1 rounded-lg border border-line p-1">
				{#each KINDS as kind (kind)}
					<button
						type="button"
						aria-pressed={form.kind === kind}
						onclick={() => changeKind(kind)}
						class="min-h-10 cursor-pointer rounded-md text-sm font-medium aria-pressed:bg-accent aria-pressed:text-accent-ink"
					>
						{t(kind)}
					</button>
				{/each}
			</div>

			{#each form.lines as line, index (line)}
				<div class="space-y-2">
					<div class="flex gap-2">
						<!-- svelte-ignore a11y_autofocus -->
						<input
							class="field text-2xl! font-semibold tabular-nums"
							inputmode={form.lines.length > 1 ? 'text' : 'decimal'}
							autocomplete="off"
							placeholder="0,00"
							aria-label={t('amount')}
							autofocus={index === 0 && !transaction && !draft}
							bind:value={line.amount}
						/>
						{#if index === 0 && !isTransfer}
							<select class="field w-24!" aria-label={t('currency')} bind:value={form.currency} onchange={resetExchange}>
								{#each CURRENCIES as currency (currency)}<option>{currency}</option>{/each}
							</select>
						{:else}
							<span class="flex w-24 shrink-0 items-center px-3 text-muted">{lineCurrency}</span>
						{/if}
					</div>
					{#if form.kind !== 'transfer'}
						<div class="flex gap-2">
							<CategorySelect type={form.kind} label={t('category')} empty={t('category')} bind:value={line.categoryId} />
							<select class="field" aria-label={t('forWhom')} bind:value={line.personId}>
								<option value={null}>{t('forWhom')}</option>
								{#each books.people as person (person.id)}<option value={person.id}>{person.name}</option>{/each}
							</select>
							{#if form.lines.length > 1}
								<button type="button" class="button" aria-label={t('removeLine')} onclick={() => form?.lines.splice(index, 1)}>×</button>
							{/if}
						</div>
					{/if}
				</div>
			{/each}
			{#if !isTransfer}
				<button type="button" class="link text-sm" onclick={() => form?.lines.push(emptyLine())}>+ {t('addLine')}</button>
				{#if form.lines.length > 1}<p class="text-sm text-muted">{t('deductedHint')}</p>{/if}
			{/if}

			<div class="grid gap-3 sm:grid-cols-2">
				<div>
					<span class="label">{t(isTransfer ? 'from' : 'account')}</span>
					<AccountSelect label={t(isTransfer ? 'from' : 'account')} bind:value={form.accountId} onchange={changeAccount} />
				</div>
				{#if isTransfer}
					<div>
						<span class="label">{t('to')}</span>
						<AccountSelect label={t('to')} bind:value={form.toAccountId} onchange={resetExchange} />
					</div>
				{/if}
				<label>
					<span class="label">{t('date')}</span>
					<input class="field" type="date" required bind:value={form.date} />
				</label>
				{#if isExchange && otherCurrency}
					<label>
						<span class="label">
							{t(isTransfer ? 'received' : form.kind === 'income' ? 'credited' : 'charged', { currency: otherCurrency })}
						</span>
						<input class="field" inputmode="decimal" autocomplete="off" disabled={!!form.rate} bind:value={form.otherAmount} />
					</label>
				{/if}
				{#if hasRate && foreign}
					<label>
						<span class="label">{t('rate', { currency: foreign })}</span>
						<input
							class="field"
							inputmode="decimal"
							autocomplete="off"
							disabled={!!form.otherAmount}
							placeholder={isExchange ? '' : t('rateOptional')}
							bind:value={form.rate}
						/>
					</label>
				{/if}
			</div>
			{#if isExchange && hasRate}<p class="text-sm text-muted">{t('orRate')}</p>{/if}

			{#if isTransfer}
				<div class="grid gap-3 sm:grid-cols-2">
					<label>
						<span class="label">{t('fee')}{account ? `, ${account.currency}` : ''}</span>
						<input class="field" inputmode="decimal" autocomplete="off" bind:value={form.feeAmount} />
					</label>
					{#if form.feeAmount}
						<div>
							<span class="label">{t('feeCategory')}</span>
							<CategorySelect type="expense" label={t('feeCategory')} bind:value={form.feeCategoryId} />
						</div>
					{/if}
				</div>
			{/if}

			<div class="grid gap-3 sm:grid-cols-2">
				<label>
					<span class="label">{t('counterparty')}</span>
					<input class="field" list="counterparties" autocomplete="off" bind:value={form.counterparty} onchange={suggestCategory} />
					<datalist id="counterparties">
						{#each books.counterparties as entry (entry.id)}<option value={entry.name}></option>{/each}
					</datalist>
				</label>
				<label>
					<span class="label">{t('note')}</span>
					<input class="field" autocomplete="off" bind:value={form.note} />
				</label>
			</div>

			{#if books.tags.length}
				<fieldset>
					<legend class="label">{t('tags')}</legend>
					<div class="flex flex-wrap gap-2">
						{#each books.tags as tag (tag.id)}
							<label class="flex min-h-9 cursor-pointer items-center rounded-full border border-line px-3 text-sm has-checked:border-accent has-checked:text-accent has-focus-visible:outline-2 has-focus-visible:outline-accent">
								<input class="sr-only" type="checkbox" value={tag.id} bind:group={form.tagIds} />
								{tag.name}
							</label>
						{/each}
					</div>
				</fieldset>
			{/if}
		{:else if !draft?.problem}
			<p>{t(transaction?.source === CORRECTION_SOURCE ? 'correctionHelp' : 'readOnly')}</p>
		{/if}

		{#if problem}<p role="alert" class="text-danger">{problem}</p>{/if}
		<div class="flex gap-2 border-t border-line pt-4">
			{#if transaction || draft}
				<button type="button" class="button text-danger!" disabled={busy} onclick={remove}>
					{t(confirming ? 'deleteConfirm' : 'delete')}
				</button>
			{/if}
			{#if form}<button class="button-primary ml-auto min-w-32" disabled={busy || !operation}>{t(draft ? 'confirm' : 'save')}</button>{/if}
		</div>
	</form>
</Dialog>
