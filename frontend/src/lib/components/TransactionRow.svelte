<script lang="ts">
	import type { PostingRead } from '#lib/api/index.js';
	import { books } from '#lib/books.svelte.js';
	import { absolute, formatMoney } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { CORRECTION_SOURCE, summarize, type Entry } from '#lib/transaction.js';

	interface Props {
		/** Empty on every row of a day but the first. */
		day: string;
		/** A draft has no source, and can name a shop that is not in the directory yet. */
		transaction: Entry & { source?: string; counterparty?: string };
		/** In the list of one account a transfer has a direction. */
		accountId?: number;
		onclick: () => void;
	}
	let { day, transaction, accountId, onclick }: Props = $props();

	let summary = $derived(summarize(transaction, books.accountById, books.categoryById));
	const accountName = (posting?: PostingRead) =>
		books.accountById.get(posting?.account_id ?? -1)?.name ?? t('unknownAccount');

	let title = $derived.by(() => {
		if (transaction.source === CORRECTION_SOURCE) return t('balanceCorrection');
		if (summary.kind === 'transfer') return `${accountName(summary.from)} → ${accountName(summary.to)}`;
		if (summary.kind === 'other') return transaction.note || accountName(summary.money);
		const names = summary.lines.map((line) => books.categoryById.get(line.account_id)?.name);
		return [...new Set(names)].join(', ');
	});
	let details = $derived.by(() => {
		const people =
			'lines' in summary
				? summary.lines.map((line) => books.personById.get(line.person_id ?? -1)?.name)
				: [];
		return [
			books.counterpartyById.get(transaction.counterparty_id ?? -1)?.name ?? transaction.counterparty,
			original && formatMoney(absolute(original.amount), original.currency, i18n.language),
			transaction.note,
			...people,
			...transaction.tag_ids.map((id) => books.tagById.get(id)?.name)
		].filter((text, index, all) => text && text !== title && all.indexOf(text) === index);
	});

	let arrives = $derived(summary.kind === 'transfer' && summary.to.account_id === accountId);
	let hasDirection = $derived(summary.kind === 'transfer' && (arrives || summary.from.account_id === accountId));
	let money = $derived(summary.kind === 'transfer' ? (arrives ? summary.to : summary.from) : summary.money);
	// For a purchase abroad also show the price in its own currency.
	let original = $derived.by(() => {
		if (summary.kind === 'transfer') {
			return summary.to.currency !== summary.from.currency ? (arrives ? summary.from : summary.to) : undefined;
		}
		if (summary.kind === 'other') return undefined;
		return summary.lines.length === 1 && summary.lines[0].currency !== summary.money.currency
			? summary.lines[0]
			: undefined;
	});
</script>

<button
	type="button"
	{onclick}
	class="flex min-h-10 w-full cursor-pointer items-center gap-3 px-3 py-1 text-left text-sm hover:bg-page focus-visible:-outline-offset-2 sm:min-h-8"
>
	<span class="w-14 shrink-0 whitespace-nowrap text-muted tabular-nums max-sm:text-xs sm:w-16">{day}</span>
	<span class="min-w-0 flex-1 gap-3 max-sm:truncate sm:flex">
		<span class={['font-medium sm:truncate', summary.kind === 'transfer' ? 'sm:min-w-44' : 'sm:w-44 sm:shrink-0']}>{title}</span>
		<span class="text-muted sm:min-w-0 sm:flex-1 sm:truncate">{details.join(' · ')}</span>
	</span>
	{#if summary.kind !== 'transfer'}
		<span class="w-40 shrink-0 truncate text-muted max-sm:hidden">{accountName(summary.money)}</span>
	{/if}
	{#if money}
		<span class={['shrink-0 text-right font-medium whitespace-nowrap tabular-nums sm:w-28', summary.kind === 'income' && 'text-income', summary.kind === 'transfer' && 'text-muted']}>
			{formatMoney(
				summary.kind === 'transfer' && !hasDirection ? absolute(money.amount) : money.amount,
				money.currency,
				i18n.language,
				{ plus: summary.kind === 'income' || arrives }
			)}
		</span>
	{/if}
</button>
