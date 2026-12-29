<script lang="ts">
	import { formatPeriod, shiftPeriod } from '#lib/period.js';
	import { i18n, t } from '#lib/i18n.svelte.js';

	let { period, onchange }: { period: string; onchange: (period: string) => void } = $props();
</script>

<div class="flex items-center gap-2">
	<button type="button" class="button" aria-label={t('previousPeriod')} onclick={() => onchange(shiftPeriod(period, -1))}>←</button>
	<h1 class="text-center text-xl font-semibold sm:min-w-48 sm:text-2xl">{formatPeriod(period, i18n.language)}</h1>
	<button type="button" class="button" aria-label={t('nextPeriod')} onclick={() => onchange(shiftPeriod(period, 1))}>→</button>
</div>
