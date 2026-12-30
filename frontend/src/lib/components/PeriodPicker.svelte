<script lang="ts">
	import { formatPeriod, shiftPeriod } from '#lib/period.js';
	import { i18n, t } from '#lib/i18n.svelte.js';

	interface Props {
		period: string;
		onchange: (period: string) => void;
		/** h2 where the page has a title of its own. */
		heading?: 'h1' | 'h2';
	}
	let { period, onchange, heading = 'h1' }: Props = $props();
</script>

<div class="flex items-center gap-2">
	<button type="button" class="button" aria-label={t('previousPeriod')} onclick={() => onchange(shiftPeriod(period, -1))}>←</button>
	<svelte:element this={heading} class={['text-center font-semibold sm:min-w-48', heading === 'h1' ? 'text-xl sm:text-2xl' : 'text-lg']}>{formatPeriod(period, i18n.language)}</svelte:element>
	<button type="button" class="button" aria-label={t('nextPeriod')} onclick={() => onchange(shiftPeriod(period, 1))}>→</button>
</div>
