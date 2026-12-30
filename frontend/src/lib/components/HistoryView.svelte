<!-- The history of one thing: a category, an account, later a debt or an asset. -->
<script lang="ts">
	import type { ComponentProps, Snippet } from 'svelte';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import MonthBars from '#lib/components/MonthBars.svelte';
	import PeriodPicker from '#lib/components/PeriodPicker.svelte';
	import TransactionList from '#lib/components/TransactionList.svelte';
	import { formatMoney } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';

	interface Figure {
		label: string;
		amount?: string;
		/** Instead of an amount. */
		text?: string;
		plus?: boolean;
	}
	interface Props {
		title: string;
		subtitle: string;
		/** Buttons next to the title. */
		actions?: Snippet;
		/** The first one is the largest. */
		figures: Figure[];
		currency: string;
		chartTitle: string;
		months: { month: string; amount: string }[];
		period: string;
		range: { from: string; to: string };
		/** What happened in the chosen period. */
		changes: Figure[];
		/** More about the chosen period. */
		children?: Snippet;
		/** Transactions to list, */
		filter?: ComponentProps<typeof TransactionList>['query'];
		allHref?: string;
		onchanged?: () => void;
		/** or something else instead of them. */
		list?: Snippet;
		/** Another chart, under the one by month. */
		chart?: Snippet;
	}
	let { title, subtitle, actions, figures, currency, chartTitle, months, period, range, changes, children, filter, allHref, onchanged, list, chart }: Props = $props();

	const show = ({ amount, text, plus }: Figure) => text ?? formatMoney(amount ?? '0.00', currency, i18n.language, { whole: true, plus });
	function setPeriod(month: string) {
		const url = new URL(page.url.href);
		url.searchParams.set('month', month);
		goto(url, { replace: true, reset: false });
	}
	let query = $derived({ ...filter, date_from: range.from, date_to: range.to });
</script>

<div class="mb-4 flex flex-wrap items-start justify-between gap-3">
	<div>
		<h1 class="text-xl font-semibold sm:text-2xl">{title}</h1>
		{#if subtitle}<p class="text-sm text-muted">{subtitle}</p>{/if}
	</div>
	<div class="flex flex-wrap items-center gap-x-4">{@render actions?.()}</div>
</div>

<section class="card mb-6 p-4">
	<dl class="mb-5 flex flex-wrap items-end gap-x-8 gap-y-2 tabular-nums">
		{#each figures as figure, index (figure.label)}
			<div>
				<dt class="text-sm text-muted">{figure.label}</dt>
				<dd class={index ? 'text-lg font-medium' : 'text-3xl font-semibold'}>{show(figure)}</dd>
			</div>
		{/each}
	</dl>
	<h2 class="mb-3 text-sm text-muted">{chartTitle}</h2>
	<MonthBars {months} {currency} from={range.from} to={range.to} onselect={setPeriod} />
</section>
{@render chart?.()}

<div class="mb-3"><PeriodPicker {period} heading="h2" onchange={setPeriod} /></div>
<dl class="card mb-3 flex flex-wrap gap-x-8 gap-y-1 px-4 py-3 tabular-nums">
	{#each changes as change (change.label)}
		<div class="max-sm:flex max-sm:w-full max-sm:justify-between">
			<dt class="text-sm text-muted">{change.label}</dt>
			<dd class="font-semibold">{show(change)}</dd>
		</div>
	{/each}
</dl>
{@render children?.()}
{#if filter}<TransactionList {query} {onchanged} />{/if}
{@render list?.()}
{#if allHref}<a class="link inline-flex min-h-11 items-center text-sm" href={allHref}>{t('allHistory')}</a>{/if}
