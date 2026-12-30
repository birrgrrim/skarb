<!-- Payments of a loan that are still to come. -->
<script lang="ts">
	import { getLoan, type AccountRead, type LoanRead } from '#lib/api/index.js';
	import LoanForm from '#lib/components/LoanForm.svelte';
	import { addMoney, formatDayWithYear, formatMoney } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { unwrap } from '#lib/request.js';

	/** Loaded again whenever the account changes, for example after a payment. */
	let { account }: { account: AccountRead } = $props();

	const SHORT = 6;
	let loaded = $state.raw<{ id: number; loan: LoanRead } | null>(null);
	let problem = $state('');
	let editing = $state(false);
	let all = $state(false);
	let latestRequest = 0;
	async function load(id: number) {
		const request = ++latestRequest;
		try {
			const loan = await unwrap(getLoan({ path: { account_id: id } }));
			if (request !== latestRequest) return;
			loaded = { id, loan };
			problem = '';
		} catch (error) {
			if (request === latestRequest) problem = error instanceof Error ? error.message : String(error);
		}
	}
	$effect(() => {
		load(account.id);
	});

	let loan = $derived(loaded?.id === account.id ? loaded.loan : null);
	let payments = $derived(loan?.payments ?? []);
	const sum = (key: 'interest' | 'extra') => payments.map((row) => row[key]).reduce(addMoney, '0.00');
	const isZero = (amount: string) => !/[1-9]/.test(amount);
	const money = (amount: string, whole = false) => formatMoney(amount, account.currency, i18n.language, { whole });
	let hasExtra = $derived(!isZero(sum('extra')));
	let facts = $derived(
		payments.length
			? [
					{ label: t('payoffDate'), text: formatDayWithYear(payments.at(-1)!.date, i18n.language) },
					{ label: t('paymentsLeft'), text: String(payments.length) },
					{ label: t('interestLeft'), text: money(sum('interest'), true) },
					...(hasExtra ? [{ label: t('yearlyCostLeft'), text: money(sum('extra'), true) }] : [])
				]
			: []
	);
</script>

{#if problem}
	<p role="alert" class="mb-4 text-danger">{problem}</p>
{:else if loan}
	<section class="card mb-6 p-4">
		<div class="mb-3 flex items-center justify-between gap-3">
			<h2 class="font-semibold">{t('paymentCalendar')}</h2>
			<button type="button" class="link min-h-9 text-sm" onclick={() => (editing = true)}>{t(loan.terms ? 'edit' : 'addCalendar')}</button>
		</div>
		{#if payments.length}
			<dl class="mb-4 flex flex-wrap gap-x-8 gap-y-2 tabular-nums">
				{#each facts as { label, text } (label)}
					<div>
						<dt class="text-sm text-muted">{label}</dt>
						<dd class="font-semibold">{text}</dd>
					</div>
				{/each}
			</dl>
			<table class="w-full text-right text-sm tabular-nums">
				<thead class="text-muted">
					<tr class="border-b border-line">
						<th class="py-1 text-left font-normal">{t('date')}</th>
						<th class="font-normal">{t('payment')}</th>
						<th class="font-normal max-sm:hidden">{t('interest')}</th>
						<th class="font-normal">{t('leftAfter')}</th>
					</tr>
				</thead>
				<tbody>
					{#each all ? payments : payments.slice(0, SHORT) as row (row.date)}
						<tr class="border-b border-line last:border-0">
							<td class="py-2 text-left">{formatDayWithYear(row.date, i18n.language)}</td>
							<td>
								{money(addMoney(row.principal, row.interest))}
								{#if !isZero(row.extra)}<span class="block text-muted">+ {money(row.extra)}</span>{/if}
							</td>
							<td class="text-muted max-sm:hidden">{money(row.interest)}</td>
							<td>{money(row.left, true)}</td>
						</tr>
					{/each}
				</tbody>
			</table>
			{#if payments.length > SHORT}
				<button type="button" class="link min-h-11 text-sm" aria-expanded={all} onclick={() => (all = !all)}>
					{all ? t('showLess') : t('showAllPayments', { count: String(payments.length) })}
				</button>
			{/if}
			{#if hasExtra}<p class="text-sm text-muted">{t('yearlyCostNote')}</p>{/if}
		{:else}
			<p class="text-muted">{t(loan.terms ? 'nothingOwed' : 'noCalendar')}</p>
		{/if}
	</section>
	{#if editing}
		<LoanForm accountId={account.id} currency={account.currency} terms={loan.terms} onclose={() => (editing = false)} onsaved={() => { editing = false; load(account.id); }} />
	{/if}
{/if}
