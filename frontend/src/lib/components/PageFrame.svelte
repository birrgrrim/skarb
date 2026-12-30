<script lang="ts">
	import type { Snippet } from 'svelte';
	import { getBackups, logout, type Backups } from '#lib/api/index.js';
	import LanguageSwitch from '#lib/components/LanguageSwitch.svelte';
	import { i18n, t } from '#lib/i18n.svelte.js';

	let { children }: { children: Snippet } = $props();

	let status = $state.raw<Backups | null>(null);
	$effect(() => {
		getBackups().then(({ data }) => (status = data ?? null));
	});

	async function logOut() {
		const { response } = await logout();
		// Reload, so that nothing stays in memory.
		if (response?.ok) location.assign('/');
	}

	const when = (moment: string | null) =>
		moment
			? new Intl.DateTimeFormat(i18n.language, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(moment))
			: t('never');
</script>

{#if status?.stale}<p role="alert" class="card mb-4 p-3 text-sm font-medium text-danger print:hidden">{t('backupStale')}</p>{/if}
{@render children()}
<footer class="print:hidden mt-8 flex flex-wrap items-center justify-between gap-x-6 gap-y-2 text-sm text-muted">
	{#if status}
		<p>
			{t('lastBackup', { date: when(status.last) })}{status.offsite_expected ? `, ${t('lastOffsite', { date: when(status.last_offsite) })}` : ''}
		</p>
	{/if}
	<div class="ml-auto flex items-center gap-x-3">
		<LanguageSwitch />
		<a href="/access" class="underline">{t('access')}</a>
		<button type="button" class="min-h-11 cursor-pointer underline" onclick={logOut}>{t('logOut')}</button>
	</div>
</footer>
