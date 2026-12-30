<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { getPortfolio } from '#lib/api/index.js';
	import EventList from '#lib/components/EventList.svelte';
	import TradeForm from '#lib/components/TradeForm.svelte';
	import PeriodBar from '#lib/components/PeriodBar.svelte';
	import { books } from '#lib/books.svelte.js';
	import { toIsoDate } from '#lib/format.js';
	import { t } from '#lib/i18n.svelte.js';
	import { historyPeriod } from '#lib/period.js';
	import { unwrap } from '#lib/request.js';

	let { period, range } = $derived(historyPeriod(page.url, toIsoDate(new Date())));
	const setPeriod = (next: string) => goto(`/investments/transactions?month=${next}`, { replace: true, reset: false });

	let names = $state.raw(new Map<number, string>());
	async function loadNames() {
		try {
			const { positions } = await unwrap(getPortfolio());
			names = new Map(positions.map((row) => [row.security_id, row.name]));
		} catch {
			// The list below reports the same problem.
		}
	}
	loadNames();

	let adding = $state(false);
	/** Makes the list load again. */
	let version = $state(0);
	function added() {
		adding = false;
		version++;
		books.loadAccounts();
		loadNames();
	}
</script>

<PeriodBar {period} onchange={setPeriod} />
<button type="button" class="button-primary mb-4" onclick={() => (adding = true)}>+ {t('addTrade')}</button>
{#key version}<EventList {range} {names} onchanged={loadNames} />{/key}
{#if adding}<TradeForm {names} onclose={() => (adding = false)} onsaved={added} />{/if}
