<script lang="ts">
	import { renamePerson, type EntryRead } from '#lib/api/index.js';
	import Dialog from '#lib/components/Dialog.svelte';
	import { t } from '#lib/i18n.svelte.js';
	import { unwrap } from '#lib/request.js';

	interface Props {
		person: Pick<EntryRead, 'id' | 'name'>;
		onclose: () => void;
		onsaved: () => void;
	}
	let { person, onclose, onsaved }: Props = $props();

	const initial = () => person.name;
	let name = $state(initial());
	let busy = $state(false);
	let problem = $state('');

	async function save(event: SubmitEvent) {
		event.preventDefault();
		busy = true;
		problem = '';
		try {
			await unwrap(renamePerson({ path: { entry_id: person.id }, body: { name } }));
			onsaved();
		} catch (error) {
			problem = error instanceof Error ? error.message : String(error);
		} finally {
			busy = false;
		}
	}
</script>

<Dialog title={t('rename')} {onclose}>
	<form onsubmit={save} class="space-y-4">
		<label class="block">
			<span class="label">{t('name')}</span>
			<input class="field" required autocomplete="off" bind:value={name} />
		</label>
		{#if problem}<p role="alert" class="text-danger">{problem}</p>{/if}
		<div class="flex border-t border-line pt-4">
			<button class="button-primary ml-auto min-w-32" disabled={busy || !name.trim()}>{t('save')}</button>
		</div>
	</form>
</Dialog>
