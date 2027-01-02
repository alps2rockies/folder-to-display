<script lang="ts">
	import { onDestroy } from 'svelte';
	import { fade } from 'svelte/transition';
	import { mdiPause } from '@mdi/js';
	import Icon from '../elements/icon.svelte';
	import { playPhotos } from '$lib/constants/icons';
	import type { Point } from '$lib/constants/swipe';
	import { pauseShown } from '$lib/stores/viewer.store';

	interface Props {
		pause: () => void; // or go on
		paused: boolean;
	}
	let { pause, paused }: Props = $props();

	const HOLD_MS = 500; // a tap is shorter and opens the photo, see PhotoViewer
	const HOLD_MOVE = 10; // in pixels

	const SIGN =
		'fixed top-1/2 left-1/2 z-90 grid size-14 -translate-1/2 place-items-center rounded-full bg-frame-secondary/50 text-frame-primary';

	let finger: Point | undefined; // the only one, until it has moved or held
	let holdTimer: number | undefined;
	let ignoreClick = false; // it ends a hold, or closes the menu

	function endHold() {
		window.clearTimeout(holdTimer);
		finger = undefined;
	}
	onDestroy(endHold);

	function onpointerdown(event: PointerEvent) {
		endHold(); // a second finger is for a pinch or the shield
		const target = event.target as Element;
		ignoreClick = !!document.getElementById('quick-settings');
		if (event.pointerType !== 'touch' || !event.isPrimary || ignoreClick) return;
		if (!target.closest('[data-slideshow]') || target.closest('a, input, button:not(#grid-paused)')) return;
		finger = { x: event.clientX, y: event.clientY };
		holdTimer = window.setTimeout(() => {
			endHold();
			ignoreClick = true;
			pause();
		}, HOLD_MS);
	}

	function onpointermove(event: PointerEvent) {
		if (finger && Math.hypot(event.clientX - finger.x, event.clientY - finger.y) > HOLD_MOVE) endHold();
	}
</script>

<!-- Before the menu closes itself, and before a pinch keeps the end of its fingers to itself -->
<svelte:window
	onpointerdowncapture={onpointerdown}
	onpointermovecapture={onpointermove}
	onpointerupcapture={endHold}
	onpointercancelcapture={endHold}
/>

{#if paused}
	<!-- Without it, the grid would seem to have stopped working -->
	<button
		type="button"
		id="grid-paused"
		tabindex="-1"
		data-control="middle"
		data-shown
		aria-label="Paused. Go on"
		class="{SIGN} cursor-pointer outline-none transition hover:bg-frame-secondary/80 hover:opacity-100 {$pauseShown
			? 'inset-ring-2 inset-ring-frame-primary/50'
			: 'resting opacity-50'}"
		onclick={() => !ignoreClick && pause()}
	>
		<Icon path={mdiPause} size="2.2rem" ariaHidden />
	</button>
{:else if $pauseShown === 'play'}
	<div
		id="pause-shown"
		role="status"
		aria-label="Playing"
		class="{SIGN} pointer-events-none inset-ring-2 inset-ring-frame-primary/50"
		out:fade={{ duration: 200 }}
	>
		<Icon path={playPhotos} size="2.2rem" ariaHidden />
	</div>
{/if}

<style>
	.resting {
		scale: 0.75;
	}
	/* Phones show it in its full size, because there it is a button for a finger. The same phones as in app.css. */
	@media (pointer: coarse) and (max-width: 599px), (pointer: coarse) and (max-height: 599px) {
		.resting {
			scale: 1;
		}
	}
</style>
