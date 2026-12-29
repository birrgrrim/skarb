<script lang="ts">
	import { login } from '#lib/api/index.js';
	import { t } from '#lib/i18n.svelte.js';
	import { unwrap } from '#lib/request.js';

	let { onloggedin }: { onloggedin: () => void } = $props();

	let password = $state('');
	let busy = $state(false);
	let problem = $state('');

	async function submit(event: SubmitEvent) {
		event.preventDefault();
		busy = true;
		problem = '';
		try {
			const result = await login({ body: { password } });
			if (result.response?.status === 401) throw new Error(t('wrongPassword'));
			await unwrap(Promise.resolve(result));
			onloggedin();
		} catch (error) {
			problem = error instanceof Error ? error.message : String(error);
			password = '';
		} finally {
			busy = false;
		}
	}
</script>

<form onsubmit={submit} class="card mx-auto mt-10 max-w-sm space-y-4 p-6">
	<!-- Lets password managers save the entry. -->
	<input class="hidden" type="text" name="username" autocomplete="username" value="skarb" readonly />
	<label class="block">
		<span class="label">{t('password')}</span>
		<!-- svelte-ignore a11y_autofocus -->
		<input class="field" type="password" name="password" autocomplete="current-password" required autofocus bind:value={password} />
	</label>
	{#if problem}<p role="alert" class="text-danger">{problem}</p>{/if}
	<button class="button-primary w-full" disabled={busy || !password}>{t('logIn')}</button>
</form>
