<script lang="ts">
	import * as api from '$lib/index';
	import { onMount, untrack } from 'svelte';
	import CacheMessage from '$lib/components/elements/cache-message.svelte';
	import { pictureAt } from '$lib/constants/folder';
	import { frameShape } from '$lib/constants/grid';
	import { limitSize, Wall, WALL_SIZE, wallFrame, wrap } from '$lib/constants/wall';
	import { configStore } from '$lib/stores/config.store';
	import { galleryOpen, holdingShield, menuButtonShown, pictureHeld, removedPhotos, videosLeaving, viewedPhoto, viewedVideo, wallPhotos, wallSize, wheelTaken, type ViewedPhoto } from '$lib/stores/viewer.store';
	import { WallMovement } from '$lib/hooks/wallMovement.svelte';
	import SizeBar from './size-bar.svelte';
	import { WallImages, type View } from './wall-images';

	const LOAD_MS = 90; // between two looks at what has to be loaded, while it moves
	const AHEAD_MS = 500; // how far it looks ahead
	const SAVE_MS = 700;
	const SHOWN_MS = 1200; // the slider, after the size was changed
	const REFRESH_MS = 120_000; // for new photos
	const LOOKING_MS = 5000; // while there are none, or the server still looks for them
	const SHARPEST = 2; // pixels of the screen in one of the page. More would only be slower.
	const isTouchDevice = window.matchMedia('(hover: none) and (pointer: coarse)').matches;
	// It moves slowly by itself: how far in a second, in parts of the longer side of the screen
	const DRIFT = 0.016;
	const DRIFT_TURNS_S = [15, 25]; // until it takes another direction
	const TURN_MS = 3000; // about, for the curve to it
	const DRIFT_ZOOM = 0.1; // larger and smaller than the chosen size
	const DRIFT_ZOOM_MS = 50_000; // both ways
	const CRAWL = 0.28; // on the way from standing still to full speed. It is about a fifth of the speed, while somebody uses the wall.
	const FASTER_MS = 4000; // from there to the full speed
	const SLOWER_MS = 1500; // and back
	const REST_MS = 500; // after the last input
	const CURSOR_HIDE_MS = 2000; // the same as in the slideshow
	const LOOK_AGAIN_MS = 200; // whether a menu is still open
	const DRIFT_LOAD_MS = 400;
	const SLOW_MS = 24; // for a frame. Then it does without the zoom, and after that it draws every second one.
	const FRAMES_TIMED = 120;
	const BUDGET = (isTouchDevice ? 180 : 360) * 1e6; // bytes of pictures in memory

	let canvas: HTMLCanvasElement;
	let ctx: CanvasRenderingContext2D;
	let wall: Wall | undefined;
	let images: WallImages | undefined;
	let version = '';
	let found: { ids: string[]; videos: Set<string> } = { ids: [], videos: new Set() };
	let message = $state('');
	let waiting = $state(false); // some pictures on the screen aren't there yet
	let stopped = false;

	const saved = untrack(() => $configStore.wallSize ?? WALL_SIZE);
	const view: View = { x: 0, y: 0, size: saved, width: 1, height: 1, density: 1 };
	$wallSize = saved;

	const movement = new WallMovement(view, {
		pitch: (size) => pitch(size),
		limit: limitSize,
		onsize: (size) => ($wallSize = size),
		onchange: () => changed(),
		onstart: () => start(),
		keepIn: () => {
			if (!wall) return;
			view.x = wrap(view.x, wall.columns);
			view.y = wrap(view.y, wall.rows);
		}
	});

	// What is over it gets the keys, the wheel and the fingers
	const covered = $derived($galleryOpen || !!$viewedPhoto || !!$viewedVideo);

	// ---- Which photos there are

	let refreshTimer: number | undefined;
	let refreshing = false;
	let again = false;

	async function refresh() {
		if (refreshing) return (again = true);
		refreshing = true;
		window.clearTimeout(refreshTimer);
		let wait = REFRESH_MS;
		try {
			const now = await api.getWall(version);
			if (stopped) return;
			if (now) {
				version = now.version;
				found = now;
				show();
			}
			if (!wall || wall.cells.length < 2000) {
				const { problem, looking } = await api.getProblem();
				if (stopped) return;
				message = wall ? '' : problem || 'No photos were found.';
				if (looking || !wall) wait = LOOKING_MS;
			} else message = '';
		} catch (err) {
			if (stopped) return;
			wait = LOOKING_MS;
			if (!wall) message = (err as Error).message;
		} finally {
			refreshing = false;
			if (!stopped) refreshTimer = window.setTimeout(refresh, again ? 0 : wait);
			again = false;
		}
	}

	function show() {
		const { videos } = found;
		const ids = $videosLeaving.size ? found.ids.filter((id) => !$videosLeaving.has(id)) : found.ids;
		if (!ids.length) {
			images?.end();
			wall = images = undefined;
			return changed();
		}
		const change = wall?.update(ids);
		if (wall && images && change) images.setWall(wall, videos, change);
		else {
			const { ratio } = frameShape($configStore);
			wall = new Wall(ids, view.width / view.height / ratio);
			if (images) images.setWall(wall, videos);
			else images = new WallImages(wall, videos, $state.snapshot($configStore), view.density, BUDGET, draw);
		}
		changed();
	}

	// Photos were deleted or put back, or marked while there is a filter
	let before = untrack(() => [$removedPhotos, $configStore.favoritesVersion]);
	$effect(() => {
		const now = [$removedPhotos, $configStore.favoritesVersion];
		if (now.every((x, i) => x === before[i])) return;
		before = now;
		untrack(refresh);
	});

	$effect(() => {
		if (!$videosLeaving.size && !found.videos.size) return;
		untrack(show);
	});

	$effect(() => {
		const settings = $configStore;
		untrack(() => {
			images?.setSettings($state.snapshot(settings));
			changed();
		});
	});

	// ---- Size

	let sliderShown = $state(false);
	let sliderTimer: number | undefined;
	let saveTimer: number | undefined;

	// Also from the quick settings
	$effect(() => {
		const size = $wallSize;
		untrack(() => {
			if (size !== movement.goal) movement.zoomTo(size);
			if (Math.round(size) === Math.round($configStore.wallSize ?? WALL_SIZE)) return;
			showSlider();
			window.clearTimeout(saveTimer);
			saveTimer = window.setTimeout(save, SAVE_MS);
		});
	});

	// Changed on the admin page
	let configured = saved;
	$effect(() => {
		const size = $configStore.wallSize ?? WALL_SIZE;
		if (size === configured) return;
		configured = size;
		untrack(() => {
			if (!saveTimer && size !== Math.round(movement.goal)) movement.zoomTo(size);
		});
	});

	async function save() {
		window.clearTimeout(saveTimer);
		const size = Math.round($wallSize);
		try {
			const config = await api.saveDeviceSettings({ wallSize: size });
			configured = size;
			configStore.ps(config);
		} catch (err) {
			console.warn('Could not save the size:', err);
		}
		saveTimer = undefined;
	}

	function showSlider() {
		sliderShown = true;
		window.clearTimeout(sliderTimer);
		sliderTimer = window.setTimeout(() => (sliderShown = false), SHOWN_MS);
	}

	// ---- Movement

	let frameAsked = 0;
	let lastFrame = 0;
	let lookedAt = -Infinity;
	let lookTimer: number | undefined;

	const pitch = (size = view.size) => wallFrame($configStore, size, view.density);

	function draw() {
		if (!frameAsked && !stopped) frameAsked = requestAnimationFrame(frame);
	}

	/** Something moves, so other pictures may be needed */
	function changed(wait = LOAD_MS) {
		draw();
		if (lookTimer) return;
		lookTimer = window.setTimeout(look, Math.max(0, lookedAt + wait - performance.now()));
	}

	function look() {
		lookTimer = undefined;
		lookedAt = performance.now();
		const way = (value: number, length: number) => Math.max(-1.5, Math.min(1.5, (value * AHEAD_MS) / length));
		images?.want(view, way(movement.speed.x, view.width), way(movement.speed.y, view.height));
	}

	function frame(now: number) {
		frameAsked = 0;
		const passed = Math.min(50, now - lastFrame);
		lastFrame = now;
		const drifting = drift(passed);
		if (drifting && tooSlow >= 2 && (skipped = !skipped)) return draw();

		const moving = movement.step(passed, drifting);
		view.detail = movement.zoomed === 1 ? undefined : view.size / movement.zoomed;
		if (images) waiting = !images.draw(ctx, view, drifting, drifting && tooSlow > 0);
		else ctx.clearRect(0, 0, canvas.width, canvas.height);
		if (moving || drifting) changed(moving ? LOAD_MS : DRIFT_LOAD_MS);
	}

	// ---- Moving by itself

	let pace = 0; // from 0 to 1, while it starts and stops
	let heading = Math.random() * 2 * Math.PI;
	let headingTo = heading;
	let turnIn = 0; // ms
	let zoomPhase = 0;
	let resting = false; // somebody uses the wall, so it only crawls
	let restTimer: number | undefined;
	let tooSlow = 0;
	let skipped = false;
	let times: number[] = [];

	/** The next step of it. Returns whether it moves. */
	function drift(passed: number) {
		const wanted = !!$configStore.wallMotion;
		const free = wanted && !covered && !$pictureHeld && !!wall && !movement.keys.size && !movement.gliding && !movement.pointers.size;
		const goes = free && !resting;
		const aim = goes ? 1 : free ? CRAWL : 0;
		if (!wanted) movement.zoomed = 1;
		const change = (1 - CRAWL) * passed;
		pace = covered || $pictureHeld ? 0 : pace < aim ? Math.min(aim, pace + change / FASTER_MS) : Math.max(aim, pace - change / SLOWER_MS);
		if (!aim && !pace) {
			times = [];
			return false;
		}
		const strength = pace * pace * (3 - 2 * pace);
		turnIn -= passed;
		if (turnIn <= 0) {
			const [least, most] = DRIFT_TURNS_S;
			turnIn = 1000 * (least + Math.random() * (most - least));
			headingTo = heading + (Math.random() < 0.5 ? -1 : 1) * Math.PI * (1 / 3 + Math.random() / 2);
		}
		heading += (headingTo - heading) * (1 - Math.exp(-passed / TURN_MS));
		const way = (strength * passed * DRIFT * Math.max(view.width, view.height)) / 1000;
		movement.moveBy(way * Math.cos(heading), way * Math.sin(heading));
		if (wanted && !tooSlow) {
			zoomPhase += (strength * passed * 2 * Math.PI) / DRIFT_ZOOM_MS;
			movement.zoomed = (1 + DRIFT_ZOOM) ** Math.sin(zoomPhase);
		}
		if (goes && tooSlow < 2) {
			times.push(passed);
			if (times.length >= FRAMES_TIMED) {
				if (times.sort((a, b) => a - b)[FRAMES_TIMED / 2] > SLOW_MS) tooSlow++;
				times = [];
			}
		}
		return true;
	}

	const menuIsOpen = () => !!document.querySelector('#quick-settings, #filter-menu, #mode-list');

	/** Goes on a moment after the last input, once no menu is open */
	function goOn() {
		window.clearTimeout(restTimer);
		if (!resting) return;
		const wait = restedAt + REST_MS - performance.now();
		if (wait > 0 || menuIsOpen()) {
			restTimer = window.setTimeout(goOn, Math.max(LOOK_AGAIN_MS, wait));
			return;
		}
		resting = false;
		start();
	}

	function rest() {
		resting = true;
		restedAt = performance.now();
		goOn();
	}

	let restedAt = -Infinity;
	// The cursor goes away when it doesn't move, but not in a menu or while it holds the wall
	let cursorHidden = $state(false);
	let cursorTimer: number | undefined;
	let cursorAt = '';

	function showCursor(event?: MouseEvent) {
		if (event?.type === 'mousemove') {
			// Browsers also report movement when only what is under it changes
			const at = `${event.screenX},${event.screenY}`;
			if (at === cursorAt) return;
			cursorAt = at;
		}
		cursorHidden = false;
		window.clearTimeout(cursorTimer);
		cursorTimer = window.setTimeout(() => {
			if (movement.pointers.size || menuIsOpen()) showCursor();
			else cursorHidden = true;
		}, CURSOR_HIDE_MS);
	}

	let justOn = false; // the switch was just used, so what happens in the menu doesn't stop it
	let mouseAt = '';
	function onInput(event: Event) {
		if (!$configStore.wallMotion) return;
		if (justOn && (event.target as Element | null)?.closest?.('[data-quick-settings]')) return;
		if (event.type === 'pointermove') {
			const { screenX, screenY } = event as PointerEvent;
			const at = `${screenX},${screenY}`;
			if (at === mouseAt) return;
			mouseAt = at;
		}
		justOn = false;
		rest();
	}

	let wasOn = untrack(() => !!$configStore.wallMotion);
	$effect(() => {
		const isOn = !!$configStore.wallMotion;
		if (isOn && !wasOn) {
			justOn = true;
			resting = false;
		}
		wasOn = isOn;
		// Also when what was over the wall is closed
		if (isOn && !covered && !$pictureHeld) untrack(start);
	});

	// The first frame after a pause has nothing to catch up with
	function start() {
		lastFrame = performance.now();
		changed();
	}

	// ---- Mouse and fingers

	function onDown(event: PointerEvent) {
		if (movement.down(event, covered)) pace = 0;
	}

	function onMove(event: PointerEvent) {
		if (covered || $holdingShield) {
			if (movement.pointers.has(event.pointerId)) movement.end();
		} else movement.move(event);
	}

	function onWheel(event: WheelEvent) {
		if (covered || $wheelTaken || (event.target as Element | null)?.closest?.('[data-quick-settings]')) return;
		movement.wheel(event);
	}

	function onKey(event: KeyboardEvent) {
		const target = event.target as Element | null;
		if (covered || event.ctrlKey || event.altKey || event.metaKey) return;
		if (target?.closest?.('[data-quick-settings], input, select')) return;
		if (!movement.keyDown(event) && (event.key !== ' ' || target?.closest?.('button'))) return;
		// The slideshow behind it waits
		event.preventDefault();
		event.stopPropagation();
	}

	const onKeyUp = (event: KeyboardEvent) => movement.keyUp(event);

	$effect(() => {
		if (!covered) return;
		movement.keys.clear();
		untrack(() => movement.end());
	});

	// For the large view
	function photoAt(clientX: number, clientY: number, held = false): ViewedPhoto | undefined {
		if (held) movement.halt(); // it must stay under the mouse
		if (!images || (movement.hasStopped && !held) || movement.dragging || document.elementFromPoint(clientX, clientY) !== canvas) return;
		const { across, down } = pitch();
		const at = movement.fromMiddle({ x: clientX, y: clientY });
		const [column, row] = [Math.floor(view.x + at.x / across), Math.floor(view.y + at.y / down)];
		const picked = images.pick(column, row);
		if (!picked) return;
		const { id, src, ratio } = picked;
		movement.pointers.clear(); // or a finger that is still down would go on moving it
		return { id, src, ratio, from: pictureAt(view, $configStore, column, row, ratio), video: found.videos.has(id) };
	}

	function resizing(node: HTMLElement) {
		const observer = new ResizeObserver(() => {
			const density = Math.min(SHARPEST, window.devicePixelRatio || 1);
			Object.assign(view, { width: node.clientWidth || 1, height: node.clientHeight || 1, density });
			canvas.width = Math.round(view.width * density);
			canvas.height = Math.round(view.height * density);
			images?.setDensity(density);
			lastFrame = performance.now();
			changed();
		});
		observer.observe(node);
		return { destroy: () => observer.disconnect() };
	}

	onMount(() => {
		ctx = canvas.getContext('2d')!;
		wallPhotos.at = photoAt;
		refresh();
		const inputs = ['pointerdown', 'pointermove', 'pointerup', 'wheel', 'keydown'];
		for (const name of inputs) window.addEventListener(name, onInput, { capture: true, passive: true });
		showCursor();
		window.addEventListener('mousemove', showCursor);
		window.addEventListener('click', showCursor);
		window.addEventListener('wheel', onWheel, { capture: true, passive: false });
		window.addEventListener('keydown', onKey, true);
		window.addEventListener('keyup', onKeyUp, true);
		const leave = () => movement.keys.clear();
		window.addEventListener('blur', leave);
		return () => {
			stopped = true;
			wallPhotos.at = undefined;
			for (const name of inputs) window.removeEventListener(name, onInput, true);
			window.removeEventListener('mousemove', showCursor);
			window.removeEventListener('click', showCursor);
			window.removeEventListener('wheel', onWheel, true);
			window.removeEventListener('keydown', onKey, true);
			window.removeEventListener('keyup', onKeyUp, true);
			window.removeEventListener('blur', leave);
			cancelAnimationFrame(frameAsked);
			for (const timer of [refreshTimer, lookTimer, sliderTimer, restTimer, cursorTimer]) window.clearTimeout(timer);
			if (saveTimer) save();
			images?.end();
		};
	});
</script>

<section
	id="wall"
	use:resizing
	class="fixed inset-0 z-140 overflow-hidden bg-frame-secondary text-frame-primary"
	aria-label="Picture Wall"
>
	<canvas
		bind:this={canvas}
		class:dragging={movement.dragging}
		class:cursor-hidden={cursorHidden}
		aria-label="A wall of photos. Drag it, or use the arrow keys."
		onpointerdown={onDown}
		onpointermove={onMove}
		onpointerup={(event) => movement.up(event)}
		onpointercancel={(event) => movement.up(event)}
	></canvas>
	{#if message}<p role="status" class="pointer-events-none absolute inset-x-6 top-1/3 text-center text-lg">{message}</p>{/if}
	{#if !covered}<CacheMessage {waiting} />{/if}
	<SizeBar
		id="wall-slider"
		size={$wallSize || WALL_SIZE}
		away={covered || !($menuButtonShown || sliderShown)}
		onsize={(size) => movement.zoomTo(size)}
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
	canvas.cursor-hidden {
		cursor: none;
	}
</style>
