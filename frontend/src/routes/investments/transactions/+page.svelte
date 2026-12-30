<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { getPortfolio } from '#lib/api/index.js';
	import EventList from '#lib/components/EventList.svelte';
	import PeriodBar from '#lib/components/PeriodBar.svelte';
	import { toIsoDate } from '#lib/format.js';
	import { historyPeriod } from '#lib/period.js';
	import { unwrap } from '#lib/request.js';

	let { period, range } = $derived(historyPeriod(page.url, toIsoDate(new Date())));
	const setPeriod = (next: string) => goto(`/investments/transactions?month=${next}`, { replace: true, reset: false });

	let names = $state.raw(new Map<number, string>());
	unwrap(getPortfolio()).then(
		({ positions }) => (names = new Map(positions.map((row) => [row.security_id, row.name]))),
		// The list below reports the same problem.
		() => {}
	);
</script>

<PeriodBar {period} onchange={setPeriod} />
<EventList {range} {names} />
