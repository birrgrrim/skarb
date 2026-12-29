<script lang="ts">
	import { createCategory, updateCategory, type CategoryRead } from '#lib/api/index.js';
	import { books } from '#lib/books.svelte.js';
	import Dialog from '#lib/components/Dialog.svelte';
	import { t } from '#lib/i18n.svelte.js';
	import { unwrap } from '#lib/request.js';

	interface Props {
		type: 'income' | 'expense';
		/** Null for a new one. */
		category: CategoryRead | null;
		onclose: () => void;
		onsaved: () => void;
	}
	let { type, category, onclose, onsaved }: Props = $props();

	const initial = () => ({ name: category?.name ?? '', parent_id: category?.parent_id ?? null });
	let form = $state(initial());
	let busy = $state(false);
	let problem = $state('');
	// The tree has two levels, so a group with subcategories cannot move into another one.
	let isGroup = $derived(books.categories.some((c) => c.parent_id === category?.id));
	let parents = $derived(
		books.categories.filter(
			(c) => c.type === type && c.parent_id === null && c.id !== category?.id && (!c.archived || c.id === form.parent_id)
		)
	);

	async function save(event: SubmitEvent) {
		event.preventDefault();
		busy = true;
		problem = '';
		try {
			await unwrap(
				category
					? updateCategory({ path: { category_id: category.id }, body: form })
					: createCategory({ body: { type, ...form } })
			);
			onsaved();
		} catch (error) {
			problem = error instanceof Error ? error.message : String(error);
		} finally {
			busy = false;
		}
	}
</script>

<Dialog title={t(category ? 'editCategory' : 'addCategory')} {onclose}>
	<form onsubmit={save} class="space-y-4">
		<label class="block">
			<span class="label">{t('name')}</span>
			<input class="field" required autocomplete="off" bind:value={form.name} />
		</label>
		{#if !isGroup}
			<label class="block">
				<span class="label">{t('parentCategory')}</span>
				<select class="field" bind:value={form.parent_id}>
					<option value={null}>{t('topLevel')}</option>
					{#each parents as { id, name } (id)}<option value={id}>{name}</option>{/each}
				</select>
			</label>
		{/if}
		{#if problem}<p role="alert" class="text-danger">{problem}</p>{/if}
		<div class="flex border-t border-line pt-4">
			<button class="button-primary ml-auto min-w-32" disabled={busy || !form.name.trim()}>{t('save')}</button>
		</div>
	</form>
</Dialog>
