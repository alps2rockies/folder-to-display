<script lang="ts">
	import { onDestroy } from 'svelte';
	import { fade } from 'svelte/transition';
	import { mdiChevronLeft, mdiChevronRight, mdiPause } from '@mdi/js';
	import Icon from './icon.svelte';
	import { playPhotos } from '$lib/constants/icons';
	import { swipeOf, type Point } from '$lib/constants/swipe';
	import { pauseShown } from '$lib/stores/viewer.store';

	interface Props {
		next: () => void;
		back: () => void;
		pause: () => void;
	}
	let { next, back, pause }: Props = $props();

	const ARROW_MS = 800;
	let arrow: 'left' | 'right' | undefined = $state(); // the edge where it shows
	let arrowTimer: number | undefined;

	function showArrow(edge: typeof arrow) {
		arrow = edge;
		window.clearTimeout(arrowTimer);
		arrowTimer = window.setTimeout(() => (arrow = undefined), ARROW_MS);
	}
	onDestroy(() => window.clearTimeout(arrowTimer));

	let start: Point | undefined; // of the only finger that is down

	function onpointerdown(event: PointerEvent) {
		start = undefined;
		if (event.pointerType !== 'touch' || !event.isPrimary) return; // two fingers change the layout
		if (document.getElementById('quick-settings') || (event.target as Element).closest('[data-quick-settings]')) return;
		start = { x: event.clientX, y: event.clientY };
	}

	function onpointerup(event: PointerEvent) {
		if (!start || !event.isPrimary) return;
		const swipe = swipeOf(start, event);
		start = undefined;
		if (swipe === 'left') {
			showArrow('right');
			next();
		} else if (swipe === 'right') {
			showArrow('left');
			back();
		} else if (swipe) pause();
	}
</script>

<!-- Before the menu closes itself -->
<svelte:window onpointerdowncapture={onpointerdown} {onpointerup} onpointercancel={() => (start = undefined)} />

{#if $pauseShown}
	<!-- What the swipe or a key did -->
	<div
		id="pause-shown"
		role="status"
		aria-label={$pauseShown === 'pause' ? 'Paused' : 'Playing'}
		class="pointer-events-none fixed top-1/2 left-1/2 z-90 small-on-phones grid size-14 -translate-1/2 place-items-center rounded-full bg-frame-secondary/50 text-frame-primary inset-ring-2 inset-ring-frame-primary/50"
		out:fade={{ duration: 200 }}
	>
		<Icon path={$pauseShown === 'pause' ? mdiPause : playPhotos} size="2.2rem" ariaHidden />
	</div>
{/if}
{#if arrow}
	<!-- Only a sign, where the other arrows are -->
	<div
		id="swipe-arrow"
		aria-hidden="true"
		class="pointer-events-none fixed top-1/2 z-90 small-on-phones grid size-14 -translate-y-1/2 place-items-center rounded-full bg-frame-secondary/50 text-frame-primary inset-ring-2 inset-ring-frame-primary/50 {arrow === 'left'
			? 'left-5'
			: 'right-5'}"
		out:fade={{ duration: 200 }}
	>
		<Icon path={arrow === 'left' ? mdiChevronLeft : mdiChevronRight} size="2.2rem" ariaHidden />
	</div>
{/if}
