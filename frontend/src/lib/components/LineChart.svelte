<script lang="ts">
	import { formatDayWithYear, toIsoDate } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';

	interface Point {
		date: string;
		value: string;
	}
	interface Props {
		title: string;
		/** Oldest first. */
		points: Point[];
		format: (value: string) => string;
		/** Under the chart. */
		note?: string;
	}
	let { title, points, format, note }: Props = $props();

	const SPANS = [
		[3, 'lastMonth3'],
		[12, 'year'],
		[0, 'allTime']
	] as const;
	let span = $state(12);
	let since = $derived.by(() => {
		const now = new Date();
		return span ? toIsoDate(new Date(now.getFullYear(), now.getMonth() - span, now.getDate())) : '';
	});
	let shown = $derived(points.filter((point) => point.date >= since));

	// Only for drawing, so floats are fine.
	const day = (date: string) => Date.parse(date);
	let values = $derived(shown.map((point) => Number(point.value)));
	let low = $derived(Math.min(...values));
	let high = $derived(Math.max(...values));
	let first = $derived(day(shown[0]?.date));
	let length = $derived(day(shown.at(-1)?.date ?? '') - first || 1);
	const x = (point: Point) => ((day(point.date) - first) / length) * 100;
	const y = (point: Point) => 100 - ((Number(point.value) - low) / (high - low || 1)) * 100;
	let line = $derived(shown.map((point) => `${x(point).toFixed(2)},${y(point).toFixed(2)}`).join(' '));

	let pointed = $state.raw<Point | null>(null);
	function point(event: PointerEvent & { currentTarget: HTMLElement }) {
		const box = event.currentTarget.getBoundingClientRect();
		const place = ((event.clientX - box.left) / box.width) * 100;
		pointed = shown.reduce((best, next) => (Math.abs(x(next) - place) < Math.abs(x(best) - place) ? next : best));
	}
	let last = $derived(pointed ?? shown.at(-1));
</script>

<section class="card mb-6 p-4">
	<div class="mb-3 flex flex-wrap items-center justify-between gap-2">
		<div>
			<h2 class="text-sm text-muted">{title}{last ? `, ${formatDayWithYear(last.date, i18n.language)}` : ''}</h2>
			{#if last}<p class="text-lg font-medium tabular-nums">{format(last.value)}</p>{/if}
		</div>
		<div class="flex gap-1" role="group">
			{#each SPANS as [months, name] (months)}
				<button type="button" aria-pressed={span === months} onclick={() => { span = months; pointed = null; }} class="min-h-9 cursor-pointer rounded-md px-2 text-sm text-muted aria-pressed:bg-page aria-pressed:font-semibold aria-pressed:text-ink">{t(name)}</button>
			{/each}
		</div>
	</div>
	{#if shown.length > 1}
		<div class="flex gap-2">
			<div class="relative h-36 flex-1 touch-pan-y" role="img" aria-label="{title}: {format(String(low))} – {format(String(high))}" onpointermove={point} onpointerleave={() => (pointed = null)}>
				<svg viewBox="0 0 100 100" preserveAspectRatio="none" class="absolute inset-0 size-full overflow-visible">
					<line x1="0" x2="100" y1="0" y2="0" class="stroke-line" vector-effect="non-scaling-stroke" />
					<line x1="0" x2="100" y1="100" y2="100" class="stroke-line" vector-effect="non-scaling-stroke" />
					<polyline points={line} fill="none" class="stroke-accent" stroke-width="2" stroke-linejoin="round" vector-effect="non-scaling-stroke" />
				</svg>
				{#if pointed}
					<span class="pointer-events-none absolute inset-y-0 border-l border-muted" style:left="{x(pointed)}%"></span>
					<span class="pointer-events-none absolute size-2.5 -translate-1/2 rounded-full border-2 border-card bg-accent" style:left="{x(pointed)}%" style:top="{y(pointed)}%"></span>
				{/if}
			</div>
			<div class="flex flex-col justify-between text-right text-xs text-muted tabular-nums" aria-hidden="true">
				<span class="-mt-2">{format(String(high))}</span>
				<span class="-mb-2">{format(String(low))}</span>
			</div>
		</div>
	{:else}
		<p class="py-6 text-center text-muted">{t('nothingFound')}</p>
	{/if}
	{#if note}<p class="mt-3 text-xs text-muted">{note}</p>{/if}
</section>
