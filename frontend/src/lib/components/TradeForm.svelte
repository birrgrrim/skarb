<!-- An operation with a security: a new one, a recorded one or a draft. -->
<script lang="ts">
	import {
		confirmDraft,
		createInvestmentEvent,
		deleteDraft,
		deleteInvestmentEvent,
		updateInvestmentEvent,
		type DraftRead,
		type InvestmentEvent
	} from '#lib/api/index.js';
	import { books } from '#lib/books.svelte.js';
	import Dialog from '#lib/components/Dialog.svelte';
	import { absolute, formatShortDay, toIsoDate } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { unwrap } from '#lib/request.js';
	import { hasQuantity, TRADE_KINDS, tradeFromForm, type TradeFormState } from '#lib/trade.js';

	interface Props {
		event?: InvestmentEvent;
		/** Saving a draft records it. */
		draft?: DraftRead;
		/** Of known securities, by id. */
		names?: ReadonlyMap<number, string>;
		onclose: () => void;
		onsaved: () => void;
	}
	let { event, draft, names = new Map(), onclose, onsaved }: Props = $props();

	function initial(): TradeFormState {
		const trade = draft?.trade;
		const isTrade = TRADE_KINDS.find((kind) => kind === (trade ?? event)?.kind);
		const quantity = trade?.quantity ?? event?.quantity ?? '';
		return {
			kind: isTrade ?? 'buy',
			date: trade?.date ?? event?.date ?? toIsoDate(new Date()),
			accountId: trade?.account_id ?? event?.account_id ?? brokers()[0]?.id ?? null,
			security: trade?.security ?? names.get(event?.security_id ?? -1) ?? '',
			quantity: /[1-9]/.test(String(quantity)) ? absolute(String(quantity)) : '',
			amount: absolute(String(trade?.amount ?? event?.amount ?? ''))
		};
	}
	const brokers = () => books.accounts.filter((account) => account.holds_securities && !account.archived);
	let accounts = $derived(books.accounts.filter((a) => a.holds_securities && (!a.archived || a.id === form.accountId)));
	let form = $state(initial());
	let trade = $derived(tradeFromForm(form));
	let busy = $state(false);
	let confirming = $state(false);
	let problem = $state('');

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

	function save(submit: SubmitEvent) {
		submit.preventDefault();
		const body = trade;
		if (!body) return;
		run(async () => {
			if (draft) await unwrap(confirmDraft({ path: { draft_id: draft.id }, body }));
			else if (event?.id) await unwrap(updateInvestmentEvent({ path: { event_id: event.id }, body }));
			else await unwrap(createInvestmentEvent({ body }));
		});
	}

	function remove() {
		if (!confirming) {
			confirming = true;
			return;
		}
		run(async () => {
			if (draft) await unwrap(deleteDraft({ path: { draft_id: draft.id } }));
			else if (event?.id) await unwrap(deleteInvestmentEvent({ path: { event_id: event.id } }));
		});
	}
</script>

<Dialog title={t(draft ? 'draft' : event ? 'edit' : 'addTrade')} {onclose}>
	{#if !accounts.length}
		<p>{t('noBroker')}</p>
	{:else}
		<form onsubmit={save} class="space-y-4">
			{#if draft?.question}<p class="rounded border border-line bg-page p-3">{draft.question}</p>{/if}
			{#if draft?.problem}<p class="text-danger">{draft.problem}</p>{/if}
			{#if draft?.similar_trades.length}
				<p class="text-danger">{t('draftIsSimilar')}: {draft.similar_trades.map((row) => formatShortDay(row.date, i18n.language)).join(', ')}</p>
			{/if}
			<div class="grid grid-cols-3 gap-1 rounded-lg border border-line p-1">
				{#each TRADE_KINDS as kind (kind)}
					<button
						type="button"
						aria-pressed={form.kind === kind}
						onclick={() => (form.kind = kind)}
						class="min-h-10 cursor-pointer rounded-md text-sm font-medium aria-pressed:bg-accent aria-pressed:text-accent-ink"
					>
						{t(`event_${kind}`)}
					</button>
				{/each}
			</div>
			<label class="block">
				<span class="label">{t('security')}</span>
				<input class="field" list="securities" autocomplete="off" required bind:value={form.security} />
				<datalist id="securities">
					{#each names as [id, name] (id)}<option value={name}></option>{/each}
				</datalist>
			</label>
			<p class="text-sm text-muted">{t('securityHint')}</p>
			<div class="grid gap-3 sm:grid-cols-2">
				{#if hasQuantity(form.kind)}
					<label>
						<span class="label">{t('quantity')}</span>
						<input class="field" inputmode="decimal" autocomplete="off" bind:value={form.quantity} />
					</label>
				{/if}
				{#if form.kind !== 'gift'}
					<label>
						<span class="label">{t(hasQuantity(form.kind) ? 'tradeTotal' : 'amount')}, ₴</span>
						<input class="field" inputmode="decimal" autocomplete="off" bind:value={form.amount} />
					</label>
				{/if}
				<label>
					<span class="label">{t('date')}</span>
					<input class="field" type="date" required bind:value={form.date} />
				</label>
				<label>
					<span class="label">{t('account')}</span>
					<select class="field" bind:value={form.accountId}>
						{#each accounts as account (account.id)}<option value={account.id}>{account.name}</option>{/each}
					</select>
				</label>
			</div>
			{#if !event && !draft}<p class="text-sm text-muted">{t('topUpHint')}</p>{/if}
			{#if problem}<p role="alert" class="text-danger">{problem}</p>{/if}
			<div class="flex gap-2 border-t border-line pt-4">
				{#if event || draft}
					<button type="button" class="button text-danger!" disabled={busy} onclick={remove}>{t(confirming ? 'deleteConfirm' : 'delete')}</button>
				{/if}
				<button class="button-primary ml-auto min-w-32" disabled={busy || !trade}>{t(draft ? 'confirm' : 'save')}</button>
			</div>
		</form>
	{/if}
</Dialog>
