<script lang="ts">
	import type { Snippet } from 'svelte';
	import { view } from '#lib/currency.svelte.js';
	import { formatMoney, isNegative } from '#lib/format.js';
	import { i18n } from '#lib/i18n.svelte.js';

	interface Step {
		key: string;
		label: string;
		amount: string;
		/** A change, shown with its sign. Otherwise a balance. */
		step: boolean;
		tone: string;
	}
	/** From the opening balance, through the changes, to the one called "closing". */
	let { steps, children }: { steps: Step[]; children?: Snippet } = $props();
</script>

<section class="card mb-4 p-4 tabular-nums">
	<dl class="flex flex-col justify-between gap-x-4 gap-y-3 sm:flex-row sm:flex-wrap">
		{#each steps as { key, label, amount, step, tone } (key)}
			<div class={['flex items-baseline justify-between gap-3 sm:block', key === 'closing' && 'max-sm:border-t max-sm:border-line max-sm:pt-3']}>
				<dt class="text-sm text-muted">{label}</dt>
				<dd class={['text-xl font-semibold whitespace-nowrap', tone, !step && isNegative(amount) && 'text-danger']}>
					{formatMoney(amount, view.currency, i18n.language, { whole: true, plus: step })}
				</dd>
			</div>
		{/each}
	</dl>
	{@render children?.()}
</section>
