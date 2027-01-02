<script lang="ts">
	import { mdiClose, mdiTrashCanOutline } from '@mdi/js';
	import { DELETE_RED } from '$lib/constants/pinch';
	import type { FavoriteType } from '$lib/constants/favorites';
	import type { DeleteEntry } from '$lib/stores/viewer.store';
	import { holdButton } from '$lib/hooks/holdButton';
	import Icon from '../elements/icon.svelte';

	interface Props {
		types: FavoriteType[];
		/** The type that all selected ones are */
		current: string;
		onchoose: (type: string) => void;
		/** One is held for 2 seconds, which is for the whole folder */
		onhold?: (type: string) => void;
		/** It isn't below a button, but in a place of its own */
		alone?: boolean;
		deletes?: DeleteEntry[];
		ondelete?: (entry: DeleteEntry) => void;
		onholddelete?: (entry: DeleteEntry) => void;
		/** They come before the types */
		deletesFirst?: boolean;
	}
	const NO_TYPE = 'rgb(115 115 115)';
	let { types, current, onchoose, onhold, alone = false, deletes = [], ondelete, onholddelete, deletesFirst = false }: Props = $props();
	const keepFocus = (event: MouseEvent) => event.preventDefault();
</script>

{#snippet row(id: string, name: string, icon: string, color: string)}
	<button type="button" data-mark={id} style:--hold-color={color} aria-pressed={!!id && id === current} onmousedown={keepFocus} use:holdButton={onhold && { color, onhold: () => onhold(id), of: id }} onclick={() => onchoose(id)}>
		<Icon path={icon} size="1.3rem" ariaHidden />
		{name}
	</button>
{/snippet}

<div id="mark-menu" role="group" aria-label="Categories" class:alone class="bg-frame-panel text-frame-panel-text">
	<div class="types" class:many={types.length > 7} class:some={types.length > 2}>
	{#each types as { id, name, icon, colors } (id)}{@render row(id, name, icon, colors[0])}{/each}
	{@render row('', 'None', mdiClose, NO_TYPE)}
	{#if onhold}<p>Hold one for the whole folder</p>{/if}
	</div>
	{#if deletes.length}
		<div class="deletes" class:first={deletesFirst}>
			{#each deletes as entry, i (entry.text)}
				<button
					type="button"
					data-delete={i}
					class:fills={!!entry.onhold}
					style:--hold-color={DELETE_RED}
					onmousedown={keepFocus}
					use:holdButton={entry.onhold && { color: DELETE_RED, onhold: () => onholddelete?.(entry), of: entry.text }}
					onclick={() => ondelete?.(entry)}
				>
					<Icon path={mdiTrashCanOutline} size="1.3rem" ariaHidden />
					{entry.text}
				</button>
				{#if entry.onhold}<p>Hold for the whole folder</p>{/if}
			{/each}
		</div>
	{/if}
</div>

<style>
	#mark-menu {
		position: absolute;
		z-index: 1;
		top: calc(100% + 0.5rem);
		left: 0;
		display: flex;
		flex-direction: column;
		min-width: 10rem;
		max-height: calc(100dvh - 5rem);
		padding: 0.4rem;
		border-radius: 0.75rem;
		box-shadow: 0 8px 24px rgb(0 0 0 / 40%);
		font-size: 1rem;
	}
	.types {
		display: flex;
		flex-direction: column;
		min-height: 2.75rem;
		overflow-y: auto;
		overscroll-behavior: contain;
	}
	.types p {
		grid-column: 1 / -1;
	}
	/* Side by side where the list would be too high. It can't scroll while it is held. */
	@media (max-height: 45rem) {
		.types.many {
			display: grid;
			grid-template-columns: repeat(2, auto);
		}
	}
	@media (max-height: 30rem) and (min-width: 34rem) {
		.types.some {
			display: grid;
			grid-template-columns: repeat(3, auto);
		}
	}
	/* Letting go in the gap does nothing */
	.deletes {
		display: flex;
		flex-direction: column;
		flex: none;
		margin-top: 0.6rem;
		padding-top: 0.6rem;
		border-top: 1px solid color-mix(in srgb, currentColor 30%, transparent);
	}
	.deletes.first {
		order: -1;
		margin: 0 0 0.6rem;
		padding: 0 0 0.6rem;
		border-top: 0;
		border-bottom: 1px solid color-mix(in srgb, currentColor 30%, transparent);
	}
	#mark-menu.alone {
		position: static;
		max-height: calc(100dvh - 1rem);
	}
	p {
		padding: 0.35rem 0.6rem 0.3rem;
		font-size: 0.8rem;
		opacity: 0.75;
	}
	button {
		--hold-radius: 0.5rem;
		--hold-from: 0 1; /* from the left */
		position: relative;
		--hold-origin: left;
		display: flex;
		align-items: center;
		flex: none;
		gap: 0.75rem;
		min-height: 2.75rem;
		padding: 0 0.6rem;
		border-radius: 0.5rem;
		cursor: pointer;
	}
	button[aria-pressed='true'] {
		background: color-mix(in srgb, currentColor 14%, transparent);
	}
	/* A touch screen would show it on the one that opens under the finger */
	button:global(.pointed) {
		background: color-mix(in srgb, currentColor 14%, transparent);
	}
	.deletes button:global(.pointed) {
		background: #b91c1c;
		color: #fff;
	}
	/* The full red is for holding it */
	.deletes button.fills:global(.pointed) {
		background: rgb(185 28 28 / 45%);
	}
	@media (hover: hover) {
		button:hover {
			background: color-mix(in srgb, currentColor 14%, transparent);
		}
		.deletes button:not(.fills):hover {
			background: #b91c1c;
			color: #fff;
		}
	}
</style>
