<script lang="ts">
	import { onMount, untrack } from 'svelte';
	import * as api from '$lib/index';
	import Question from './question.svelte';

	interface Props {
		folder: { id: string; name: string };
		videos: boolean;
		oncancel: () => void;
		/** It has begun in the server */
		onstart: (job: api.Job) => void;
	}
	let { folder, videos, oncancel, onstart }: Props = $props();

	let name = $state(untrack(() => folder.name));
	let problem = $state('');
	let working = $state(false);
	let box: HTMLInputElement;
	const canRename = $derived(!working && !!name.trim() && name.trim() !== folder.name);

	onMount(() => box.select());

	async function rename(event: SubmitEvent) {
		event.preventDefault();
		if (!canRename) return;
		working = true;
		problem = '';
		try {
			onstart(await api.renameFolder(folder.id, name.trim(), videos));
		} catch (err) {
			problem = (err as Error).message;
		} finally {
			working = false;
		}
	}
</script>

<Question id="rename-question" title="Rename the folder “{folder.name}”" {oncancel}>
	<form onsubmit={rename}>
		<!-- svelte-ignore a11y_autofocus -->
		<input bind:this={box} id="folder-name" aria-label="New name" autocomplete="off" autofocus bind:value={name} />
		{#if problem}<p role="alert" class="font-semibold">{problem}</p>{/if}
		<div class="buttons">
			<button type="button" id="cancel-rename" onclick={oncancel}>Cancel</button>
			<button type="submit" id="confirm-rename" disabled={!canRename}>Rename</button>
		</div>
	</form>
</Question>

<style>
	input {
		width: 100%;
		margin-top: 0.9rem;
		padding: 0.55rem 0.75rem;
		border-radius: 0.5rem;
		background: var(--panel-field-color);
		color: inherit;
		font-size: 1rem; /* or an iPhone zooms in */
	}
	#confirm-rename {
		background: var(--panel-text-color);
		color: var(--panel-color);
	}
</style>
