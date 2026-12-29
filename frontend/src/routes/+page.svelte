<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { getMonths, getSummary, type MonthTotal, type ReportSummary } from '#lib/api/index.js';
	import { books } from '#lib/books.svelte.js';
	import CategorySelect from '#lib/components/CategorySelect.svelte';
	import MonthBars from '#lib/components/MonthBars.svelte';
	import PeriodPicker from '#lib/components/PeriodPicker.svelte';
	import SpendingBar from '#lib/components/SpendingBar.svelte';
	import { addMoney, formatMoney, formatShortDay, isNegative, negate, toIsoDate } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { groupSpending, shareOf } from '#lib/overview.js';
	import { comparisonRange, parsePeriod, periodOf, periodRange, type PeriodKind } from '#lib/period.js';
	import { unwrap } from '#lib/request.js';

	const KINDS: PeriodKind[] = ['month', 'quarter', 'year'];
	const today = toIsoDate(new Date());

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

	async function load() {
		const request = ++latestRequest;
		const summary = (dates: { from: string; to: string }) =>
			unwrap(getSummary({ query: { date_from: dates.from, date_to: dates.to, reimbursed } }));
		try {
			const [now, then, trend] = await Promise.all([
				summary(range),
				summary(before),
				unwrap(getMonths({ query: { last: range.to, category_id: trendCategory, reimbursed } }))
			]);
			if (request !== latestRequest) return;
			current = now;
			previous = then;
			months = trend;
			problem = '';
		} catch (error) {
			if (request === latestRequest) problem = error instanceof Error ? error.message : String(error);
		}
	}
	$effect(() => {
		load();
	});

	const money = (amount: string, plus = false) => formatMoney(amount, 'UAH', i18n.language, { whole: true, plus });
	let compare = $derived(!!previous && Number(previous.spent_uah) > 0);
	let groups = $derived(current && previous ? groupSpending(current.categories, previous.categories, books.categoryById) : []);
	let people = $derived((current?.people ?? []).filter((row) => row.person_id !== null));
	let left = $derived(current ? addMoney(current.earned_uah, negate(current.spent_uah)) : '0.00');
	let change = $derived(current && previous ? addMoney(current.spent_uah, negate(previous.spent_uah)) : '0.00');
	const name = (id: number) => books.categoryById.get(id)?.name ?? '';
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
{:else if !current}
	<p class="text-muted">{t('loading')}</p>
{:else}
	<dl class="card mb-4 grid gap-4 p-4 tabular-nums sm:grid-cols-3">
		<div>
			<dt class="text-sm text-muted">{t('spent')}</dt>
			<dd class="text-3xl font-semibold">{money(current.spent_uah)}</dd>
			{#if compare}
				<dd class="text-sm text-muted">
					{isNegative(change) ? '↓' : '↑'}
					{money(change, true)}
					{t(before.partial ? 'versusSameDays' : 'versusPrevious', {
						from: formatShortDay(before.from, i18n.language),
						to: formatShortDay(before.to, i18n.language)
					})}
				</dd>
			{/if}
		</div>
		<div>
			<dt class="text-sm text-muted">{t('earned')}</dt>
			<dd class="text-xl font-semibold text-income">{money(current.earned_uah)}</dd>
		</div>
		<div>
			<dt class="text-sm text-muted">{t('leftOver')}</dt>
			<dd class="text-xl font-semibold">{money(left)}</dd>
		</div>
	</dl>

	<div class="grid items-start gap-4 lg:grid-cols-2">
		<section class="card p-4">
			<h2 class="mb-2 font-semibold">{t('whereItWent')}</h2>
			{#each groups as group (group.id)}
				<SpendingBar name={name(group.id)} spending={group} highest={groups[0].amount} total={current.spent_uah} href={listLink(`category=${group.id}`)} {compare} />
				{#if group.children.length}
					<details class="mb-2">
						<summary class="link min-h-8 text-sm">{t('details')}</summary>
						<div class="border-l border-line pl-4">
							{#each group.children as child (child.id)}
								<SpendingBar small name={child.id === group.id ? t('noSubcategory') : name(child.id)} spending={child} highest={group.amount} total={current.spent_uah} href={listLink(`category=${child.id}`)} {compare} />
							{/each}
						</div>
					</details>
				{/if}
			{:else}
				<p class="py-6 text-center text-muted">{t('noSpending')}</p>
			{/each}
		</section>

		<div class="grid gap-4">
			<section class="card p-4">
				<div class="mb-3 flex items-center justify-between gap-3">
					<h2 class="font-semibold">{t('byMonths')}</h2>
					<div class="w-48"><CategorySelect type="expense" label={t('category')} empty={t('allCategories')} bind:value={trendCategory} /></div>
				</div>
				<MonthBars {months} from={range.from} to={range.to} onselect={setPeriod} />
			</section>
			{#if people.length}
				<section class="card p-4">
					<h2 class="mb-2 font-semibold">{t('forWhom')}</h2>
					{#each people as row (row.person_id)}
						<a href={listLink(`person=${row.person_id}`)} class="flex justify-between gap-3 py-2 hover:opacity-80">
							<span>{books.personById.get(row.person_id!)?.name}</span>
							<span class="tabular-nums">{money(row.spent_uah)} <span class="text-muted">· {Math.round(shareOf(row.spent_uah, current.spent_uah))}%</span></span>
						</a>
					{/each}
				</section>
			{/if}
		</div>
	</div>
{/if}
