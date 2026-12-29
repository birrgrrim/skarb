<script lang="ts">
	import type { Snippet } from 'svelte';
	import { getBackups, type Backups } from '#lib/api/index.js';
	import { i18n, t } from '#lib/i18n.svelte.js';

	let { children }: { children: Snippet } = $props();

	let status = $state.raw<Backups | null>(null);
	$effect(() => {
		getBackups().then(({ data }) => (status = data ?? null));
	});

	const when = (moment: string | null) =>
		moment
			? new Intl.DateTimeFormat(i18n.language, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(moment))
			: t('never');
</script>

{#if status?.stale}<p role="alert" class="card mb-4 p-3 text-sm font-medium text-danger">{t('backupStale')}</p>{/if}
{@render children()}
<footer class="mt-8 flex flex-wrap justify-between gap-x-6 gap-y-2 text-sm text-muted">
	{#if status}
		<p>
			{t('lastBackup', { date: when(status.last) })}{status.offsite_expected ? `, ${t('lastOffsite', { date: when(status.last_offsite) })}` : ''}
		</p>
	{/if}
	<nav class="flex gap-x-4">
		<a href="/categories" class="underline">{t('categories')}</a>
		<a href="/access" class="underline">{t('access')}</a>
	</nav>
</footer>
