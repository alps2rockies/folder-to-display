<script lang="ts">
	import { onMount, untrack } from 'svelte';
	import { mdiClose, mdiViewComfy } from '@mdi/js';
	import { fade } from 'svelte/transition';
	import Icon from './icon.svelte';
	import CacheMessage from './cache-message.svelte';
	import SizeBar from '$lib/components/wall-page/size-bar.svelte';
	import { WallImages, type View } from '$lib/components/wall-page/wall-images';
	import { FolderGrid, pictureAt, type FolderPlace } from '$lib/constants/folder';
	import { wallFrame } from '$lib/constants/wall';
	import { WallMovement } from '$lib/hooks/wallMovement.svelte';
	import { configStore } from '$lib/stores/config.store';
	import { keepZoomLevel } from '$lib/stores/zoomLevels';
	import type { ViewedPhoto } from '$lib/stores/viewer.store';

	interface Props {
		grid: FolderGrid;
		start: View;
		/** The photo that was open */
		photo: { id: string; ratio: number };
		title: string;
		/** Another photo was chosen. Without `src`, its small copy isn't there yet. */
		onpick: (photo: Pick<ViewedPhoto, 'id' | 'from'> & Partial<ViewedPhoto>, place: FolderPlace) => void;
		/** Back to the photo that was open, from there. With a place, it was chosen like another one. */
		onleave: (from: ViewedPhoto['from'], place?: FolderPlace) => void;
	}
	let props: Props = $props();
	// It still fades out after these are gone
	const { grid: first, start, photo, title, onpick, onleave } = untrack(() => ({ ...props }));

	const LOAD_MS = 90; // between two looks at what has to be loaded, while it moves
	const AHEAD_MS = 500; // how far it looks ahead
	const FADE_MS = 250;
	const KEEP_MS = 300; // after the last change of the size
	const RING = 3; // pixels around the photo that was open
	const isTouchDevice = window.matchMedia('(hover: none) and (pointer: coarse)').matches;
	const BUDGET = (isTouchDevice ? 90 : 240) * 1e6; // bytes of pictures in memory. The wall may be under it.

	// Keep top is only for the slideshow and the wall
	const settingsNow = () => ({ ...$state.snapshot($configStore), keepTop: false });

	let canvas: HTMLCanvasElement;
	let ctx: CanvasRenderingContext2D;
	let grid = $state.raw(first);
	const view: View = { ...start };
	let size = $state(view.size);
	let waiting = $state(false); // some pictures on the screen aren't there yet
	let stopped = false;
	let frameAsked = 0;
	let lastFrame = 0;
	let lookedAt = -Infinity;
	let lookTimer: number | undefined;

	const movement = new WallMovement(view, {
		pitch: (wanted = view.size) => wallFrame($configStore, wanted, view.density),
		limit: (wanted) => grid.limit(wanted),
		onsize: zoomed,
		onchange: changed,
		onstart: begin,
		keepIn: () => grid.keepIn(view, $configStore)
	});
	// The next folder opens with this size too
	let keepTimer: number | undefined;
	function zoomed(wanted: number) {
		if (wanted === size) return;
		size = wanted;
		window.clearTimeout(keepTimer);
		keepTimer = window.setTimeout(keep, KEEP_MS);
	}
	function keep() {
		keepTimer = undefined;
		keepZoomLevel('folderView', size);
	}
	const images = untrack(() => new WallImages(grid, new Set(), settingsNow(), view.density, BUDGET, draw));

	function draw() {
		if (!frameAsked && !stopped) frameAsked = requestAnimationFrame(frame);
	}

	function changed() {
		draw();
		if (!lookTimer) lookTimer = window.setTimeout(look, Math.max(0, lookedAt + LOAD_MS - performance.now()));
	}

	// The first frame after a pause has nothing to catch up with
	function begin() {
		lastFrame = performance.now();
		changed();
	}

	function look() {
		lookTimer = undefined;
		lookedAt = performance.now();
		const way = (value: number, length: number) => Math.max(-1.5, Math.min(1.5, (value * AHEAD_MS) / length));
		images.want(view, way(movement.speed.x, view.width), way(movement.speed.y, view.height));
	}

	function frame(now: number) {
		frameAsked = 0;
		const passed = Math.max(0, Math.min(50, now - lastFrame));
		lastFrame = now;
		const moving = movement.step(passed);
		waiting = !images.draw(ctx, view);
		drawRing();
		if (moving) changed();
	}

	const placeOf = (id: string, ratio: number) => {
		const { column, row } = grid.placeOf(id);
		return pictureAt(view, settingsNow(), column, row, ratio);
	};

	function drawRing() {
		const { column, row } = grid.placeOf(photo.id);
		const { width, height, across, down } = wallFrame($configStore, view.size, view.density);
		const { density } = view;
		const line = Math.min(RING, view.size / 10) * density;
		const [left, top] = [view.width / 2 + (column - view.x) * across, view.height / 2 + (row - view.y) * down];
		ctx.strokeStyle = getComputedStyle(canvas).color;
		ctx.lineWidth = line;
		ctx.strokeRect(left * density + line / 2, top * density + line / 2, width * density - line, height * density - line);
	}

	$effect(() => {
		const settings = settingsNow();
		untrack(() => {
			images.setSettings(settings);
			changed();
		});
	});

	function onClick(event: MouseEvent) {
		if (movement.hasStopped || movement.dragging || event.detail > 1) return; // or the second click of a double click
		const { across, down } = wallFrame($configStore, view.size, view.density);
		const at = movement.fromMiddle({ x: event.clientX, y: event.clientY });
		const [column, row] = [Math.floor(view.x + at.x / across), Math.floor(view.y + at.y / down)];
		if (!grid.has(column, row)) return;
		const id = grid.cells[grid.index(column, row)];
		const place = { x: view.x, y: view.y, size: view.size };
		if (id === photo.id) return leave(place);
		const picked = images.pick(column, row);
		onpick({ id, ...picked, from: pictureAt(view, settingsNow(), column, row, picked?.ratio ?? 1) }, place);
	}

	/** The photo grows from its place, or from the middle if that isn't on the screen */
	export function leave(place?: FolderPlace) {
		const from = placeOf(photo.id, photo.ratio);
		const { left, top, width, height } = from;
		const isSeen = left + width > 0 && top + height > 0 && left < view.width && top < view.height;
		const [w, h] = [view.width / 3, view.height / 3];
		onleave(isSeen ? from : { left: w, top: h, width: w, height: h }, place);
	}

	/** Returns whether the key was used */
	export function onKey(event: KeyboardEvent) {
		if (event.ctrlKey || event.altKey || event.metaKey) return false;
		return movement.keyDown(event);
	}

	function resizing(node: HTMLElement) {
		const observer = new ResizeObserver(() => {
			const density = start.density;
			const [width, height] = [node.clientWidth || 1, node.clientHeight || 1];
			canvas.width = Math.round(width * density);
			canvas.height = Math.round(height * density);
			if (width !== view.width || height !== view.height) {
				// Other rows, with the same photo in the middle
				const [column, row] = [Math.floor(view.x), Math.floor(view.y)];
				const id = grid.has(column, row) ? grid.cells[grid.index(column, row)] : photo.id;
				const wasWhole = view.size <= grid.least * 1.01;
				Object.assign(view, { width, height });
				grid = new FolderGrid(grid.ids, $configStore, view);
				const place = grid.placeOf(id);
				view.size = movement.goal = size = wasWhole ? grid.least : grid.limit(view.size);
				Object.assign(view, { x: place.column + 0.5, y: place.row + 0.5 });
				images.setWall(grid, new Set());
			}
			begin();
		});
		observer.observe(node);
		return { destroy: () => observer.disconnect() };
	}

	function wheel(node: HTMLElement) {
		const onWheel = (event: WheelEvent) => {
			event.stopPropagation();
			movement.wheel(event);
		};
		node.addEventListener('wheel', onWheel, { passive: false }); // or the browser would zoom too
	}

	// Nothing of this is for the large photo behind it
	const stop = (event: Event) => event.stopPropagation();

	onMount(() => {
		ctx = canvas.getContext('2d')!;
		const onKeyUp = (event: KeyboardEvent) => movement.keyUp(event);
		const onBlur = () => movement.keys.clear();
		window.addEventListener('keyup', onKeyUp, true);
		window.addEventListener('blur', onBlur);
		return () => {
			stopped = true;
			window.removeEventListener('keyup', onKeyUp, true);
			window.removeEventListener('blur', onBlur);
			cancelAnimationFrame(frameAsked);
			window.clearTimeout(lookTimer);
			if (keepTimer) {
				window.clearTimeout(keepTimer);
				keep();
			}
			images.end();
		};
	});

	const keepFocus = (event: MouseEvent) => event.preventDefault();
</script>

{#snippet round(id: string, label: string, path: string, on = false)}
	<button
		type="button"
		{id}
		class:on
		class="small-on-phones relative grid size-11 cursor-pointer place-items-center rounded-full bg-frame-secondary/50 text-frame-primary inset-ring-2 inset-ring-frame-primary/50 transition [--touch-edge:0.175rem] before:absolute hover:bg-frame-secondary/80"
		aria-label={label}
		title={isTouchDevice ? undefined : label}
		onmousedown={keepFocus}
		onclick={() => leave()}
	>
		<Icon {path} size="1.5rem" ariaHidden />
	</button>
{/snippet}

<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
<section
	id="folder-view"
	class="absolute inset-0 overflow-hidden bg-frame-secondary text-frame-primary"
	aria-label={title}
	use:resizing
	use:wheel
	onpointerdown={stop}
	onpointerup={stop}
	onpointercancel={stop}
	onclick={stop}
	transition:fade={{ duration: FADE_MS }}
>
	<canvas
		bind:this={canvas}
		class:dragging={movement.dragging}
		aria-label="All photos of the folder. Drag it, or use the arrow keys."
		onpointerdown={(event) => movement.down(event)}
		onpointermove={(event) => movement.move(event)}
		onpointerup={(event) => movement.up(event)}
		onpointercancel={(event) => movement.up(event)}
		onclick={onClick}
	></canvas>
	<p
		id="folder-title"
		class="pointer-events-none absolute left-3 max-w-[calc(100%-9rem)] truncate rounded-lg bg-frame-secondary/70 px-3 py-1"
		style="top: max(0.9rem, env(safe-area-inset-top, 0px))"
	>
		{title}
	</p>
	<div class="absolute right-3 flex gap-3" style="top: max(0.6rem, env(safe-area-inset-top, 0px))">
		{@render round('leave-folder', 'Back to the photo', mdiViewComfy, true)}
		{@render round('close-folder', 'Close the folder view', mdiClose)}
	</div>
	<CacheMessage {waiting} />
	<SizeBar
		id="folder-slider"
		{size}
		least={grid.least}
		most={grid.most}
		onsize={(wanted) => movement.zoomTo(wanted)}
		onstep={(by) => movement.zoomTo(movement.goal * by)}
	/>
</section>

<style>
	canvas {
		display: block;
		width: 100%;
		height: 100%;
		touch-action: none;
		cursor: grab;
		user-select: none;
		-webkit-touch-callout: none;
	}
	canvas.dragging {
		cursor: grabbing;
	}
	.on {
		background: var(--primary-color);
		color: var(--secondary-color);
	}
</style>
