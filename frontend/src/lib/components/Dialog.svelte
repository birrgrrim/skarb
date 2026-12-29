<script lang="ts">
	import type { Snippet } from 'svelte';

	interface Props {
		title: string;
		onclose: () => void;
		children: Snippet;
	}
	let { title, onclose, children }: Props = $props();

	let dialog: HTMLDialogElement;
	$effect(() => dialog.showModal());
</script>

<dialog
	bind:this={dialog}
	{onclose}
	aria-label={title}
	class="m-auto max-h-dvh w-full max-w-lg overflow-y-auto rounded-xl border border-line bg-page p-5 text-ink backdrop:bg-black/50 max-sm:mb-0 max-sm:rounded-b-none"
>
	<div class="mb-4 flex items-center justify-between">
		<h2 class="text-xl font-semibold">{title}</h2>
		<button type="button" class="min-h-11 min-w-11 cursor-pointer text-2xl text-muted" onclick={() => dialog.close()} aria-label="×">×</button>
	</div>
	{@render children()}
</dialog>
