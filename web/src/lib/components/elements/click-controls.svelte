<script lang="ts">
	import { onMount } from 'svelte';
	import { mdiChevronLeft, mdiChevronRight, mdiPause } from '@mdi/js';
	import Icon from './icon.svelte';
	import { isNear } from '$lib/constants/near';
	import { playPhotos } from '$lib/constants/icons';
	import { swipeOf, type Point } from '$lib/constants/swipe';
	import { pauseShown } from '$lib/stores/viewer.store';

	interface Props {
		next: () => void;
		back: () => void;
		pause: () => void;
		paused: boolean;
	}
	let { next, back, pause, paused }: Props = $props();

	const HIDE_MS = 2000; // like the mouse pointer and the menu button

	type Place = 'left' | 'middle' | 'right';
	let shown: Place | 'all' | undefined = $state();
	let hideTimer: number | undefined;
	let ignoreClick = false;
	let pressedAt: Point = { x: 0, y: 0 };

	// With a mouse, only the round symbol itself can be clicked, because a click beside it opens the
	// photo. Fingers are less exact, so for them it is the area around it too.
	const isTouchDevice = window.matchMedia('(hover: none) and (pointer: coarse)').matches;
	let used: Place | undefined = $state(); // works again until the mouse moves, also when it is hidden

	const isShown = (place: Place) => shown === 'all' || shown === place;

	function show(place: Place | 'all' | undefined) {
		shown = place;
		window.clearTimeout(hideTimer);
		hideTimer = window.setTimeout(() => (shown = undefined), HIDE_MS);
	}

	const menuIsOpen = () => !!document.getElementById('quick-settings');
	const inMenu = (event: Event) => !!(event.target as Element | null)?.closest?.('[data-quick-settings]');

	const MIDDLE = 3; // in rem, of the symbols at the sides from the edge

	// A mouse shows the symbol it is close to
	function onpointermove(event: PointerEvent) {
		if (event.pointerType === 'touch') return;
		used = undefined;
		if (inMenu(event) || menuIsOpen()) return show(undefined);
		const side = MIDDLE * parseFloat(getComputedStyle(document.documentElement).fontSize);
		const middles = { left: side, middle: window.innerWidth / 2, right: window.innerWidth - side };
		const y = event.clientY - window.innerHeight / 2;
		show((Object.keys(middles) as Place[]).find((place) => isNear(event.clientX - middles[place], y)));
	}

	// A finger can't hover, so the first tap shows all symbols, and only the next one uses them.
	// A click that closes the menu does nothing else.
	function onpointerdown(event: PointerEvent) {
		if (event.isPrimary) pressedAt = { x: event.clientX, y: event.clientY };
		const place = (event.target as Element | null)?.closest?.<HTMLElement>('[data-control]')?.dataset
			.control as Place | undefined;
		const visible = !!place && (isShown(place) || (place === 'middle' && paused));
		ignoreClick = menuIsOpen() || (event.pointerType === 'touch' && !visible);
	}

	function onpointerup(event: PointerEvent) {
		if (event.pointerType !== 'touch' || inMenu(event)) return;
		show(swipeOf(pressedAt, event) && !menuIsOpen() ? undefined : 'all'); // see Swipes
	}

	function use(place: Place, action: () => void) {
		used = place;
		(document.activeElement as HTMLElement | null)?.blur(); // so that the space bar doesn't press it again
		if (!ignoreClick) action();
		ignoreClick = false;
	}

	onMount(() => {
		// Before the menu closes itself
		window.addEventListener('pointerdown', onpointerdown, true);
		return () => {
			window.removeEventListener('pointerdown', onpointerdown, true);
			window.clearTimeout(hideTimer);
		};
	});
</script>

<svelte:window {onpointermove} {onpointerup} />

{#snippet control(place: Place, label: string, path: string, action: () => void, position: string)}
	{@const visible = isShown(place) && !(place === 'middle' && $pauseShown)}
	{@const reminder = place === 'middle' && paused && !visible && !$pauseShown}
	<!-- Larger than the symbol, so that it is easy to hit -->
	<button
		type="button"
		tabindex="-1"
		data-control={place}
		data-shown={visible || reminder || undefined}
		class="group fixed top-1/2 z-90 grid size-24 -translate-y-1/2 place-items-center outline-none {position} {visible ||
		reminder
			? 'cursor-pointer'
			: 'cursor-none'} {isTouchDevice ? '' : 'pointer-events-none'}"
		aria-label={label}
		onclick={() => use(place, action)}
	>
		<span
			class="small-on-phones grid size-14 place-items-center rounded-full bg-frame-secondary/50 text-frame-primary transition group-hover:bg-frame-secondary/80 {reminder
				? ''
				: 'inset-ring-2 inset-ring-frame-primary/50'} {visible
				? ''
				: reminder
					? 'scale-75 opacity-50'
					: 'opacity-0'} {!isTouchDevice && (visible || reminder || used === place)
				? 'pointer-events-auto'
				: ''}"
		>
			<Icon path={reminder ? mdiPause : path} size="2.2rem" ariaHidden />
		</span>
	</button>
{/snippet}

{@render control('left', 'Previous', mdiChevronLeft, back, 'left-0')}
{@render control('middle', paused ? 'Play' : 'Pause', paused ? playPhotos : mdiPause, pause, 'left-1/2 -translate-x-1/2')}
{@render control('right', 'Next', mdiChevronRight, next, 'right-0')}
