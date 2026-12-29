<script lang="ts">
	import { getHealth, type Health } from '#lib/api/index.js';

	async function loadHealth(): Promise<Health> {
		const { data, error } = await getHealth();
		// A 503 response carries the same body as a healthy one.
		const health = data ?? error;
		if (!health?.status) throw new Error('Backend is unreachable');
		return health;
	}
</script>

<main class="mx-auto max-w-md p-8">
	<h1 class="text-3xl font-semibold">Skarb</h1>
	{#await loadHealth()}
		<p class="mt-4 text-stone-600">Checking backend…</p>
	{:then health}
		<dl class="mt-4 grid grid-cols-2 gap-2">
			<dt class="text-stone-600">Backend</dt>
			<dd>{health.status}</dd>
			<dt class="text-stone-600">Database</dt>
			<dd>{health.database}</dd>
			<dt class="text-stone-600">Version</dt>
			<dd>{health.version}</dd>
		</dl>
	{:catch}
		<p class="mt-4 text-red-700">Backend is unreachable</p>
	{/await}
</main>
