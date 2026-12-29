<script lang="ts">
	import { getBackups, type Backups } from '#lib/api/index.js';
	import { i18n, t } from '#lib/i18n.svelte.js';

	let status = $state.raw<Backups | null>(null);
	$effect(() => {
		getBackups().then(({ data }) => (status = data ?? null));
	});

	const when = (moment: string | null) =>
		moment
			? new Intl.DateTimeFormat(i18n.language, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(moment))
			: t('never');
</script>

{#if status}
	<footer class="mt-8 text-sm text-muted">
		{#if status.stale}<p role="alert" class="mb-1 font-medium text-danger">{t('backupStale')}</p>{/if}
		<p>
			{t('lastBackup', { date: when(status.last) })}{status.offsite_expected ? `, ${t('lastOffsite', { date: when(status.last_offsite) })}` : ''}
		</p>
	</footer>
{/if}
