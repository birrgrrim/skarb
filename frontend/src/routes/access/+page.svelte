<script lang="ts">
	import {
		createAccessToken,
		listAccessTokens,
		revokeAccessToken,
		type AccessTokenCreated,
		type AccessTokenRead
	} from '#lib/api/index.js';
	import { formatDayWithYear } from '#lib/format.js';
	import { i18n, t } from '#lib/i18n.svelte.js';
	import { unwrap } from '#lib/request.js';

	let keys = $state.raw<AccessTokenRead[]>([]);
	let created = $state.raw<AccessTokenCreated | null>(null);
	let name = $state('');
	let problem = $state('');
	let copied = $state(false);
	let revoking = $state<number | null>(null);

	let command = $derived(
		created &&
			`claude mcp add --transport http skarb ${location.origin}/mcp --header "Authorization: Bearer ${created.key}"`
	);

	async function attempt(action: () => Promise<unknown>) {
		problem = '';
		try {
			await action();
			keys = await unwrap(listAccessTokens());
		} catch (error) {
			problem = error instanceof Error ? error.message : String(error);
		}
	}
	$effect(() => {
		attempt(async () => {});
	});

	function create(event: SubmitEvent) {
		event.preventDefault();
		attempt(async () => {
			created = await unwrap(createAccessToken({ body: { name } }));
			copied = false;
			name = '';
		});
	}

	function revoke(id: number) {
		if (revoking !== id) {
			revoking = id;
			return;
		}
		attempt(async () => {
			await unwrap(revokeAccessToken({ path: { token_id: id } }));
			if (created?.id === id) created = null;
			revoking = null;
		});
	}

	const copy = () =>
		attempt(async () => {
			await navigator.clipboard.writeText(command ?? '');
			copied = true;
		});
</script>

<h1 class="mb-2 text-xl font-semibold sm:text-2xl">{t('access')}</h1>
<p class="mb-4 text-muted">{t('accessHint')}</p>

{#if problem}<p role="alert" class="mb-4 text-danger">{problem}</p>{/if}

{#if created}
	<section class="card mb-4 space-y-3 p-4">
		<p>{t('accessCommand')}</p>
		<code class="block rounded border border-line bg-page p-3 text-sm break-all">{command}</code>
		<button type="button" class="button-primary" onclick={copy}>{copied ? t('copied') : t('copy')}</button>
	</section>
{/if}

<form onsubmit={create} class="card mb-4 flex flex-wrap items-end gap-3 p-4">
	<label class="min-w-48 flex-1">
		<span class="label">{t('accessName')}</span>
		<input class="field" required maxlength="100" bind:value={name} />
	</label>
	<button class="button-primary" disabled={!name.trim()}>{t('accessCreate')}</button>
</form>

{#if keys.length}
	<ul class="card divide-y divide-line">
		{#each keys as key (key.id)}
			<li class="flex items-center justify-between gap-3 px-4 py-2">
				<div>
					<p class="font-medium">{key.name}</p>
					<p class="text-sm text-muted">{formatDayWithYear(key.created, i18n.language)}</p>
				</div>
				<button type="button" class="button text-danger" onclick={() => revoke(key.id)}>
					{revoking === key.id ? t('accessRevokeConfirm') : t('accessRevoke')}
				</button>
			</li>
		{/each}
	</ul>
{/if}
