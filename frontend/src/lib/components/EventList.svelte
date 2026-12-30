<!-- What happened at the brokers. A click opens the operation. -->
<script lang="ts">
	import { getTransaction, listInvestmentEvents, type InvestmentEvent, type TransactionRead } from '#lib/api/index.js';
	import { books } from '#lib/books.svelte.js';
	import TradeForm from '#lib/components/TradeForm.svelte';
	import TransactionForm from '#lib/components/TransactionForm.svelte';
	import { formatMoney, formatQuantity, formatShortDay, isNegative, absolute } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { unwrap } from '#lib/request.js';

	interface Props {
		range: { from: string; to: string };
		/** Only of one asset. */
		assetId?: number;
		/** Of the assets, by id. */
		names: ReadonlyMap<number, string>;
		/** After an operation was changed or deleted. */
		onchanged: () => void;
	}
	let { range, assetId, names, onchanged }: Props = $props();

	let events = $state.raw<InvestmentEvent[] | null>(null);
	let problem = $state('');
	let latestRequest = 0;
	async function load() {
		const request = ++latestRequest;
		const query = { date_from: range.from, date_to: range.to, security_id: assetId };
		try {
			const next = await unwrap(listInvestmentEvents({ query }));
			if (request !== latestRequest) return;
			events = next;
			problem = '';
		} catch (error) {
			if (request === latestRequest) problem = error instanceof Error ? error.message : String(error);
		}
	}
	$effect(() => {
		load();
	});

	let editing = $state.raw<InvestmentEvent | null>(null);
	let transfer = $state.raw<TransactionRead | null>(null);
	async function open(event: InvestmentEvent) {
		if (event.transaction_id === null) {
			editing = event;
			return;
		}
		try {
			transfer = await unwrap(getTransaction({ path: { transaction_id: event.transaction_id } }));
		} catch (error) {
			problem = error instanceof Error ? error.message : String(error);
		}
	}
	function close() {
		editing = null;
		transfer = null;
	}
	function saved() {
		close();
		load();
		// The value of the account is different now.
		books.loadAccounts();
		onchanged();
	}

	const startsDay = (index: number) => events?.[index].date !== events?.[index - 1]?.date;
	function pieces({ quantity, amount, currency }: InvestmentEvent): string {
		if (!/[1-9]/.test(quantity)) return '';
		const count = formatQuantity(absolute(quantity), i18n.language);
		if (!/[1-9]/.test(amount)) return count;
		const price = Math.abs(Number(amount) / Number(quantity)).toFixed(2);
		return `${count} × ${formatMoney(price, currency, i18n.language)}`;
	}
</script>

{#if problem}
	<p role="alert" class="mb-4 text-danger">{problem}</p>
	<button type="button" class="button" onclick={load}>{t('retry')}</button>
{:else if !events}
	<p class="text-muted">{t('loading')}</p>
{:else if events.length}
	<ul class="card mb-5 text-sm">
		{#each events as event, index (`${event.id}-${event.transaction_id}-${event.kind}`)}
			<li class={['relative flex min-h-10 hover:bg-page items-center gap-3 px-3 py-1 sm:min-h-8', index && startsDay(index) && 'border-t border-line']}>
				<span class="w-14 shrink-0 whitespace-nowrap text-muted tabular-nums max-sm:text-xs sm:w-16">{startsDay(index) ? formatShortDay(event.date, i18n.language) : ''}</span>
				<span class="min-w-0 flex-1 gap-3 sm:flex">
					<button type="button" class="block cursor-pointer text-left font-medium after:absolute after:inset-0 sm:w-36 sm:shrink-0" onclick={() => open(event)}>{t(`event_${event.kind}`)}</button>
					{#if assetId === undefined && event.security_id !== null}
						<a class="relative z-10 block truncate text-muted hover:underline sm:w-56 sm:shrink-0" href="/investments/assets/{event.security_id}">{names.get(event.security_id)}</a>
					{/if}
					<span class="block text-muted tabular-nums">{pieces(event)}</span>
				</span>
				<span class={['shrink-0 text-right font-medium whitespace-nowrap tabular-nums', !isNegative(event.amount) && event.kind !== 'sell' && event.kind !== 'gift' && 'text-income']}>
					{formatMoney(event.amount, event.currency, i18n.language, { plus: true })}
				</span>
			</li>
		{/each}
	</ul>
{:else}
	<p class="py-10 text-center text-muted">{t('nothingFound')}</p>
{/if}

{#if editing}<TradeForm event={editing} {names} onclose={close} onsaved={saved} />{/if}
{#if transfer}<TransactionForm transaction={transfer} onclose={close} onsaved={saved} />{/if}
