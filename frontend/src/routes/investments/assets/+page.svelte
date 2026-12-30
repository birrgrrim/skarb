<script lang="ts">
	import { getPortfolio, type Portfolio, type Position } from '#lib/api/index.js';
	import { gainSoFar } from '#lib/assets.js';
	import { view, type ViewCurrency } from '#lib/currency.svelte.js';
	import { formatMoney, formatPercent, formatQuantity, isNegative } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { unwrap } from '#lib/request.js';

	let report = $state.raw<Portfolio | null>(null);
	let problem = $state('');
	let latestRequest = 0;
	async function load(currency: ViewCurrency) {
		const request = ++latestRequest;
		try {
			const next = await unwrap(getPortfolio({ query: { currency } }));
			if (request !== latestRequest) return;
			report = next;
			problem = '';
		} catch (error) {
			if (request === latestRequest) problem = error instanceof Error ? error.message : String(error);
		}
	}
	$effect(() => {
		load(view.currency);
	});

	const money = (amount: string, plus = false) => formatMoney(amount, view.currency, i18n.language, { whole: true, plus });
	const isHeld = (position: Position) => Number(position.quantity) > 0;
	let sections = $derived(
		[
			{ title: t('funds'), rows: report?.positions.filter((row) => isHeld(row) && row.kind === 'fund') ?? [] },
			{ title: t('bonds'), rows: report?.positions.filter((row) => isHeld(row) && row.kind === 'bond') ?? [] },
			{ title: t('soldInvestments'), rows: report?.positions.filter((row) => !isHeld(row)) ?? [] }
		].filter(({ rows }) => rows.length)
	);
</script>

<h1 class="mb-4 text-2xl font-semibold">{t('assets')}</h1>
{#if problem}
	<p role="alert" class="mb-4 text-danger">{problem}</p>
	<button type="button" class="button" onclick={() => load(view.currency)}>{t('retry')}</button>
{:else if !report}
	<p class="text-muted">{t('loading')}</p>
{:else}
	{#each sections as { title, rows } (title)}
		<section class="mb-6">
			<h2 class="mb-2 text-sm font-medium text-muted">{title}</h2>
			<ul class="card divide-y divide-line">
				{#each rows as position (position.security_id)}
					<li>
						<a class="flex items-center gap-4 px-4 py-3 hover:opacity-80" href="/investments/assets/{position.security_id}">
							<span class="min-w-0 flex-1">
								<span class="block font-medium">{position.name}</span>
								{#if isHeld(position) && position.price}
									<span class="block text-sm text-muted tabular-nums">
										{formatQuantity(position.quantity, i18n.language)} × {formatMoney(position.price, position.price_currency, i18n.language)}
									</span>
								{/if}
							</span>
							<span class="text-right tabular-nums">
								{#if isHeld(position)}<span class="block font-medium">{money(position.value)}</span>{/if}
								<span class={['block text-sm', isNegative(position.profit) ? 'text-danger' : 'text-income']}>
									{money(position.profit, true)}{#if position.yearly_return !== null}&nbsp;· {t('perYear', { rate: formatPercent(position.yearly_return, i18n.language) })}{:else if gainSoFar(position) !== null}&nbsp;· {t('sinceBought', { rate: formatPercent(gainSoFar(position) ?? 0, i18n.language, true) })}{/if}
								</span>
							</span>
							<span class="text-muted" aria-hidden="true">›</span>
						</a>
					</li>
				{/each}
			</ul>
		</section>
	{:else}
		<p class="py-10 text-center text-muted">{t('noInvestments')}</p>
	{/each}
{/if}
