<script lang="ts">
	import type { PostingRead } from '#lib/api/index.js';
	import { books } from '#lib/books.svelte.js';
	import { absolute, formatMoney } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { CORRECTION_SOURCE, summarize, type Entry } from '#lib/transaction.js';

	interface Props {
		/** A draft has no source, and can name a shop that is not in the directory yet. */
		transaction: Entry & { source?: string; counterparty?: string };
		onclick: () => void;
	}
	let { transaction, onclick }: Props = $props();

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
			transaction.note,
			...people,
			...transaction.tag_ids.map((id) => books.tagById.get(id)?.name),
			summary.kind === 'transfer' ? undefined : accountName(summary.money)
		].filter((text, index, all) => text && text !== title && all.indexOf(text) === index);
	});

	let money = $derived(summary.kind === 'transfer' ? summary.from : summary.money);
	// For a purchase abroad also show the price in its own currency.
	let original = $derived.by(() => {
		if (summary.kind === 'transfer') {
			return summary.to.currency !== summary.from.currency ? summary.to : undefined;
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
	class="flex w-full cursor-pointer items-center gap-4 px-4 py-3 text-left hover:bg-page focus-visible:-outline-offset-2"
>
	<span class="min-w-0 flex-1">
		<span class="block truncate font-medium">{title}</span>
		<span class="block truncate text-sm text-muted">{details.join(' · ')}</span>
	</span>
	{#if money}
		<span class="shrink-0 text-right tabular-nums">
			<span class={['block font-medium', summary.kind === 'income' && 'text-income', summary.kind === 'transfer' && 'text-muted']}>
				{formatMoney(
					summary.kind === 'transfer' ? absolute(money.amount) : money.amount,
					money.currency,
					i18n.language,
					{ plus: summary.kind === 'income' }
				)}
			</span>
			{#if original}
				<span class="block text-sm text-muted">{formatMoney(absolute(original.amount), original.currency, i18n.language)}</span>
			{/if}
		</span>
	{/if}
</button>
