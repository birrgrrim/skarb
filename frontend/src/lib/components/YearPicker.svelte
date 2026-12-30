<script lang="ts">
	import { goto } from '$app/navigation';
	import { t } from '#lib/i18n.svelte.js';
	import { FIRST_YEAR } from '#lib/period.js';

	let { year }: { year: number } = $props();

	const thisYear = new Date().getFullYear();
	const setYear = (next: number) => goto(`?year=${next}`, { replace: true, reset: false });
</script>

<div class="mb-4 flex items-center gap-2">
	<button type="button" class="button" aria-label={t('previousPeriod')} disabled={year <= FIRST_YEAR} onclick={() => setYear(year - 1)}>←</button>
	<h1 class="min-w-24 text-center text-xl font-semibold sm:text-2xl">{year}</h1>
	<button type="button" class="button" aria-label={t('nextPeriod')} disabled={year >= thisYear} onclick={() => setYear(year + 1)}>→</button>
</div>
