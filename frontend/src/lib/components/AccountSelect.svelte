<script lang="ts">
	import { books } from '#lib/books.svelte.js';
	import { t } from '#lib/i18n.svelte.js';

	interface Props {
		value: number | null;
		label: string;
		empty?: string;
		onchange?: () => void;
	}
	let { value = $bindable(), label, empty = t('choose'), onchange }: Props = $props();

	let visible = $derived(books.accounts.filter((a) => !a.archived || a.id === value));
</script>

<select class="field" aria-label={label} bind:value {onchange}>
	<option value={null}>{empty}</option>
	{#each visible as account (account.id)}
		<option value={account.id}>{account.name}, {account.currency}</option>
	{/each}
</select>
