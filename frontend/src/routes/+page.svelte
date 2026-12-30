<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { getCashFlow, getMonths, getSummary, type CashFlow, type MonthTotal, type ReportSummary } from '#lib/api/index.js';
	import { books } from '#lib/books.svelte.js';
	import { checkIsDue } from '#lib/checks.js';
	import CashFlowCard from '#lib/components/CashFlowCard.svelte';
	import CategorySelect from '#lib/components/CategorySelect.svelte';
	import MonthBars from '#lib/components/MonthBars.svelte';
	import PeriodPicker from '#lib/components/PeriodPicker.svelte';
	import SpendingRing from '#lib/components/SpendingRing.svelte';
	import SpendingRow from '#lib/components/SpendingRow.svelte';
	import { view } from '#lib/currency.svelte.js';
	import { addMoney, formatMoney, formatShortDay, isNegative, negate, toIsoDate } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { groupSpending, OTHER_COLOR, ringSlices, shareOf } from '#lib/overview.js';
	import { comparisonRange, parsePeriod, periodOf, periodRange, type PeriodKind } from '#lib/period.js';
	import { unwrap } from '#lib/request.js';

	const KINDS: PeriodKind[] = ['month', 'quarter', 'year'];
	const today = toIsoDate(new Date());
	let checksDue = $derived(books.accounts.filter((account) => checkIsDue(account, today)).length);

	let period = $derived.by(() => {
		const asked = page.url.searchParams.get('period') ?? '';
		return parsePeriod(asked) ? asked : periodOf('month', today);
	});
	let kind = $derived(parsePeriod(period)!.kind);
	let range = $derived(periodRange(period));
	let before = $derived(comparisonRange(period, today));

	const setPeriod = (next: string) => goto(`/?period=${next}`, { replace: true, reset: false });
	// Changing the length keeps the place: today if it is inside, otherwise the last month.
	const setKind = (next: PeriodKind) =>
		setPeriod(periodOf(next, today >= range.from && today <= range.to ? today : range.to));

	let flow = $state.raw<CashFlow | null>(null);
	let current = $state.raw<ReportSummary | null>(null);
	let previous = $state.raw<ReportSummary | null>(null);
	let months = $state.raw<MonthTotal[]>([]);
	const REIMBURSED_KEY = 'skarb.showReimbursed';
	// Without such a tag there is nothing to hide, and no switch to show.
	let canHide = $derived(books.tags.some((tag) => tag.is_reimbursed));
	let showReimbursed = $state(localStorage.getItem(REIMBURSED_KEY) === 'yes');
	let reimbursed = $derived(!canHide || showReimbursed);
	let trendCategory = $state<number | null>(null);
	let problem = $state('');
	let latestRequest = 0;
	// Old amounts must not get a new sign while the answer is on its way.
	let shownCurrency = $state(view.currency);

	async function load() {
		const request = ++latestRequest;
		const currency = view.currency;
		const summary = (dates: { from: string; to: string }) =>
			unwrap(getSummary({ query: { date_from: dates.from, date_to: dates.to, reimbursed, currency } }));
		try {
			const [now, then, trend, money] = await Promise.all([
				summary(range),
				summary(before),
				unwrap(getMonths({ query: { last: range.to, category_id: trendCategory, reimbursed, currency } })),
				unwrap(getCashFlow({ query: { date_from: range.from, date_to: range.to, currency } }))
			]);
			if (request !== latestRequest) return;
			current = now;
			previous = then;
			months = trend;
			flow = money;
			shownCurrency = currency;
			problem = '';
		} catch (error) {
			if (request === latestRequest) problem = error instanceof Error ? error.message : String(error);
		}
	}
	$effect(() => {
		load();
	});

	const money = (amount: string, plus = false) => formatMoney(amount, view.currency, i18n.language, { whole: true, plus });
	let compare = $derived(!!previous && Number(previous.spent) > 0);
	let groups = $derived(current && previous ? groupSpending(current.categories, previous.categories, books.categoryById) : []);
	let people = $derived((current?.people ?? []).filter((row) => row.person_id !== null));
	let change = $derived(current && previous ? addMoney(current.spent, negate(previous.spent)) : '0.00');
	const name = (id: number) => books.categoryById.get(id)?.name ?? '';
	let comparison = $derived(
		compare
			? `${isNegative(change) ? '↓' : '↑'} ${money(change, true)} ${t(before.partial ? 'versusSameDays' : 'versusPrevious', {
					from: formatShortDay(before.from, i18n.language),
					to: formatShortDay(before.to, i18n.language)
				})}`
			: ''
	);
	let groupIds = $derived(
		books.categories.filter((c) => c.type === 'expense' && c.parent_id === null).map((c) => c.id).sort((a, b) => a - b)
	);
	let slices = $derived(ringSlices(groups, groupIds));
	const colorOf = (id: number) => slices.find((slice) => slice.id === id)?.color ?? OTHER_COLOR;
	let active = $state<number | null | undefined>();
	let open = $state<Record<number, boolean>>({});
	function reveal(id: number) {
		open[id] = true;
		document.getElementById(`group-${id}`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
	}
	const historyLink = (id: number) => `/categories/${id}?month=${period}${reimbursed ? '' : '&own=1'}`;
	const listLink = (filter: string) => `/transactions?month=${period}&${filter}${reimbursed ? '' : '&own=1'}`;
</script>

<div class="mb-4 flex flex-wrap items-center justify-between gap-3">
	<PeriodPicker {period} onchange={setPeriod} />
	<div class="grid grid-cols-3 gap-1 rounded-lg border border-line bg-card p-1 max-sm:w-full">
		{#each KINDS as option (option)}
			<button
				type="button"
				aria-pressed={kind === option}
				onclick={() => setKind(option)}
				class="min-h-9 cursor-pointer rounded-md px-3 text-sm font-medium aria-pressed:bg-accent aria-pressed:text-accent-ink"
			>
				{t(option)}
			</button>
		{/each}
	</div>
</div>

{#if canHide}
	<label class="mb-4 flex min-h-9 w-fit cursor-pointer items-center gap-2 text-sm">
		<input
			class="size-4 accent-accent"
			type="checkbox"
			bind:checked={() => !showReimbursed, (hide) => { showReimbursed = !hide; localStorage.setItem(REIMBURSED_KEY, hide ? 'no' : 'yes'); }}
		/>
		{t('withoutReimbursed')}
	</label>
{/if}

{#if problem}
	<p role="alert" class="mb-4 text-danger">{problem}</p>
	<button type="button" class="button" onclick={load}>{t('retry')}</button>
{:else if !current || !flow || shownCurrency !== view.currency}
	<p class="text-muted">{t('loading')}</p>
{:else}
	{#if checksDue}
		<a href="/accounts?due" class="link mb-3 inline-block text-sm">{t('checksDue', { count: String(checksDue) })}</a>
	{/if}
	<CashFlowCard {flow} {range} {comparison} withReimbursed={reimbursed} ongoing={today >= range.from && today < range.to} />

	<div class="grid items-start gap-4 lg:grid-cols-2">
		<section class="card p-4">
			<h2 class="mb-3 font-semibold">{t('whereItWent')}</h2>
			{#if groups.length}
				<SpendingRing {slices} total={current.spent} {name} bind:active onselect={reveal} />
				<div class="mt-4 divide-y divide-line border-t border-line">
					{#each groups as group (group.id)}
						<!-- svelte-ignore a11y_no_static_element_interactions -->
						<details
							id="group-{group.id}"
							class="group"
							bind:open={() => open[group.id] ?? false, (value) => (open[group.id] = value)}
							onpointerenter={() => (active = slices.some((s) => s.id === group.id) ? group.id : null)}
							onpointerleave={() => (active = undefined)}
						>
							<summary class="flex min-h-14 cursor-pointer list-none items-center gap-2 py-2 [&::-webkit-details-marker]:hidden">
								<SpendingRow name={name(group.id)} spending={group} total={current.spent} {compare} color={colorOf(group.id)} />
								<span class="text-muted transition-transform group-open:rotate-90" aria-hidden="true">›</span>
							</summary>
							<div class="mb-3 border-l border-line pl-4">
								{#each group.children as child (child.id)}
									{#if child.id === group.id}
										<div class="flex py-2"><SpendingRow name={t('noSubcategory')} spending={child} total={current.spent} {compare} /></div>
									{:else}
										<a class="flex py-2 hover:opacity-80" href={historyLink(child.id)}><SpendingRow name={name(child.id)} spending={child} total={current.spent} {compare} /></a>
									{/if}
								{/each}
								<a class="link inline-flex min-h-9 items-center text-sm" href={historyLink(group.id)}>{t('history')}</a>
							</div>
						</details>
					{/each}
				</div>
			{:else}
				<p class="py-6 text-center text-muted">{t('noSpending')}</p>
			{/if}
		</section>

		<div class="grid gap-4">
			<section class="card p-4">
				<div class="mb-3 flex items-center justify-between gap-3">
					<h2 class="font-semibold">{t('byMonths', { currency: view.currency === 'UAH' ? '₴' : '$' })}</h2>
					<div class="w-48"><CategorySelect type="expense" label={t('category')} empty={t('allCategories')} bind:value={trendCategory} /></div>
				</div>
				<MonthBars months={months.map((row) => ({ month: row.month, amount: row.spent }))} currency={view.currency} from={range.from} to={range.to} onselect={setPeriod} />
			</section>
			{#if people.length}
				<section class="card p-4">
					<h2 class="mb-2 font-semibold">{t('forWhom')}</h2>
					{#each people as row (row.person_id)}
						<a href={listLink(`person=${row.person_id}`)} class="flex justify-between gap-3 py-2 hover:opacity-80">
							<span>{books.personById.get(row.person_id!)?.name}</span>
							<span class="tabular-nums">{money(row.spent)} <span class="text-muted">· {Math.round(shareOf(row.spent, current.spent))}%</span></span>
						</a>
					{/each}
				</section>
			{/if}
		</div>
	</div>
{/if}
