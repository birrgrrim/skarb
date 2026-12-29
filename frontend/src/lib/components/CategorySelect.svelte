<script lang="ts">
	import { books } from '#lib/books.svelte.js';
	import { t } from '#lib/i18n.svelte.js';

	interface Props {
		type?: 'income' | 'expense';
		value: number | null;
		label: string;
		empty?: string;
		onchange?: () => void;
	}
	let { type, value = $bindable(), label, empty = t('choose'), onchange }: Props = $props();

	// Keep the chosen category visible even if it has been archived.
	let visible = $derived(
		books.categories.filter(
			(c) => (!type || c.type === type) && (!c.archived || c.id === value)
		)
	);
	let groups = $derived(visible.filter((c) => c.parent_id === null));
	const childrenOf = (id: number) => visible.filter((c) => c.parent_id === id);
</script>

<select class="field" aria-label={label} bind:value {onchange}>
	<option value={null}>{empty}</option>
	{#each groups as group (group.id)}
		<option value={group.id}>{group.name}</option>
		{#each childrenOf(group.id) as child (child.id)}
			<option value={child.id}>&nbsp;&nbsp;&nbsp;{child.name}</option>
		{/each}
	{/each}
</select>
