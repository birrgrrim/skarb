<!-- What happened at the brokers. -->
<script lang="ts">
	import { listInvestmentEvents, type InvestmentEvent } from '#lib/api/index.js';
	import { formatMoney, formatQuantity, formatShortDay, isNegative, absolute } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { unwrap } from '#lib/request.js';

	interface Props {
		range: { from: string; to: string };
		/** Only of one asset. */
		assetId?: number;
		/** Names by id, for the list of all assets. */
		names?: ReadonlyMap<number, string>;
	}
	let { range, assetId, names }: Props = $props();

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
		{#each events as event, index (event.id)}
			<li class={['flex min-h-10 items-center gap-3 px-3 py-1 sm:min-h-8', index && startsDay(index) && 'border-t border-line']}>
				<span class="w-14 shrink-0 whitespace-nowrap text-muted tabular-nums max-sm:text-xs sm:w-16">{startsDay(index) ? formatShortDay(event.date, i18n.language) : ''}</span>
				<span class="min-w-0 flex-1 gap-3 sm:flex">
					<span class="block font-medium sm:w-36 sm:shrink-0">{t(`event_${event.kind}`)}</span>
					{#if names && event.security_id !== null}
						<a class="block truncate text-muted hover:underline sm:w-56 sm:shrink-0" href="/investments/assets/{event.security_id}">{names.get(event.security_id)}</a>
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
