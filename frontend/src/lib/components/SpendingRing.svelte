<script lang="ts">
	import { formatMoney } from '#lib/format.js';
	import { view } from '#lib/currency.svelte.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import type { Slice } from '#lib/overview.js';

	interface Props {
		/** What the whole ring is. */
		label: string;
		slices: Slice[];
		total: string;
		name: (id: number) => string;
		/** The group under the pointer, here or in the list. */
		active: number | null | undefined;
		onselect: (id: number) => void;
	}
	let { label, slices, total, name, active = $bindable(), onselect }: Props = $props();

	const GAP = 0.6;
	const title = (slice: Slice) => (slice.id === null ? t('otherCategories') : name(slice.id));
	const money = (amount: string) => formatMoney(amount, view.currency, i18n.language, { whole: true });
	let shown = $derived(active === undefined ? undefined : slices.find((slice) => slice.id === active));
</script>

<div class="relative mx-auto w-full max-w-72">
	<svg viewBox="0 0 100 100" class="-rotate-90" role="img" aria-label={label}>
		{#each slices as slice (slice.id)}
			<!-- The list below does the same for the keyboard. -->
			<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
			<circle
				cx="50"
				cy="50"
				r="41"
				fill="none"
				pathLength="100"
				stroke={slice.color}
				stroke-width={active === slice.id ? 16 : 13}
				stroke-dasharray="{slices.length > 1 ? Math.max(0.3, slice.share - GAP) : 100} 100"
				stroke-dashoffset={-slice.start}
				opacity={shown && shown !== slice ? 0.4 : 1}
				class={['transition-opacity', slice.id !== null && 'cursor-pointer']}
				pointer-events="stroke"
				onpointerenter={() => (active = slice.id)}
				onpointerleave={() => (active = undefined)}
				onclick={() => slice.id !== null && onselect(slice.id)}
			/>
		{/each}
	</svg>
	<div class="pointer-events-none absolute inset-0 flex flex-col items-center justify-center px-14 text-center">
		<span class="text-sm leading-tight text-muted">{shown ? title(shown) : label}</span>
		<span class="text-xl font-semibold tabular-nums">{money(shown?.amount ?? total)}</span>
		{#if shown}<span class="text-sm text-muted tabular-nums">{Math.round(shown.share)}%</span>{/if}
	</div>
</div>
