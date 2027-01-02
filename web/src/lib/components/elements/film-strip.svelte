<script lang="ts" module>
	/** Where the open photo is in the list that the arrows go through */
	export interface Spot {
		id: string;
		position: number; // from 1
		count: number;
	}
</script>

<script lang="ts">
	import type { PhotoList } from '$lib/index';
	import { onMount, untrack } from 'svelte';
	import { Thumbnails } from '$lib/components/gallery-page/thumbnails';
	import { mouseDetector, wheelClicks } from '$lib/constants/pinch';

	interface Props {
		spot: Spot;
		shown: boolean;
		height: string; // of the strip, without the room that a phone needs below it
		list: (id: string, from: number, count: number) => Promise<PhotoList>;
		onchoose: (id: string) => void;
		onuse: () => void; // it scrolls or is touched, so it has to stay
	}
	const { spot, shown, height, list, onchoose, onuse }: Props = $props();

	const PART = 500; // ids for one request
	const BESIDE = 4; // pictures that are loaded at each side of the ones in view
	const CLICK = 3; // pictures for one click of the wheel
	const RETRY_MS = 3000;
	const COPY = 400; // the small copies, which the gallery and the grids use too

	const thumbnails = new Thumbnails();
	const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
	const fromMouse = mouseDetector();

	let strip: HTMLElement | undefined = $state();
	let first: HTMLElement | undefined = $state(); // as wide as one picture with its gap
	let step = $state(0); // that width in pixels
	let width = $state(0);
	let left = $state(0); // how far it is scrolled

	// The ids that are known, by their place in the list. They start over when the list isn't the same anymore.
	let ids: Record<number, string> = $state.raw({});
	let count = $state(0);
	let version = $state(0); // of the list
	let filled = -1; // the version that the ids are from
	let order = ''; // how the list is sorted
	let asked = new Set<number>(); // the parts
	let retryTimer: number | undefined;

	const from = $derived(step ? Math.max(0, Math.floor(left / step) - BESIDE) : 0);
	const to = $derived(step ? Math.min(count, Math.ceil((left + width) / step) + BESIDE) : 0);
	const places = $derived(Array.from({ length: Math.max(0, to - from) }, (_, i) => from + i));

	$effect(() => {
		const { id, position, count: all } = spot;
		if (!shown) return;
		untrack(() => {
			const known = ids[position - 1];
			if (all !== count || (known && known !== id)) startOver(all);
		});
	});

	// The old pictures stay until the new list is there
	function startOver(all: number) {
		version++;
		asked = new Set();
		count = all;
		load(Math.floor((spot.position - 1) / PART));
	}

	$effect(() => {
		if (!shown || !version || to <= from) return;
		const parts = [Math.floor(from / PART), Math.floor((to - 1) / PART)];
		untrack(() => parts.forEach((part) => load(part)));
	});

	async function load(part: number) {
		if (asked.has(part)) return;
		asked.add(part);
		const now = version;
		const parts = asked;
		const { id } = spot;
		try {
			const found = await list(id, part * PART, PART);
			if (now !== version) return;
			// Photos were added or taken away meanwhile
			if ((found.count !== count || (order && found.order !== order)) && id === spot.id) {
				version++;
				asked = new Set([part]);
				count = found.count;
			}
			order = found.order;
			const before = filled === version ? ids : {};
			filled = version;
			ids = { ...before, ...Object.fromEntries(found.ids.map((x, i) => [found.from + i, x])) };
		} catch (err) {
			console.warn('Film strip:', err);
			window.clearTimeout(retryTimer);
			retryTimer = window.setTimeout(() => {
				parts.delete(part);
				if (now === version && shown) load(part);
			}, RETRY_MS);
		}
	}

	// The open photo is in the middle at first and when it changes. It stays where it is while the mouse chooses
	// from the strip, and the strip doesn't go back while you look at another part of it.
	let hovered = false;
	let scrolledAway = false;
	let before = -1;

	const isInView = (at: number) => at * step >= left - 1 && (at + 1) * step <= left + width + 1;

	$effect(() => {
		const at = spot.position - 1;
		const [visible, ready] = [shown, step && width && count];
		untrack(() => {
			if (!visible || !ready) return void (before = -1);
			const old = before;
			before = at;
			if (old < 0) {
				scrolledAway = false;
				return center(at, false);
			}
			if (old === at || (hovered && isInView(at)) || (scrolledAway && !isInView(old))) return;
			scrolledAway = false;
			center(at, true);
		});
	});

	function center(at: number, smoothly: boolean) {
		target = undefined;
		strip?.scrollTo({ left: (at + 0.5) * step - width / 2, behavior: smoothly && !still ? 'smooth' : 'instant' });
		if (strip && !smoothly) left = strip.scrollLeft;
	}

	// Nothing of it goes to the photo, also at the ends
	let target: number | undefined; // where the wheel scrolls to

	function onWheel(event: WheelEvent) {
		event.preventDefault();
		event.stopPropagation();
		if (!strip) return;
		const mouse = fromMouse(event);
		scrolledAway = true;
		onuse();
		if (!mouse) {
			target = undefined;
			strip.scrollLeft += Math.abs(event.deltaX) > Math.abs(event.deltaY) ? event.deltaX : event.deltaY;
			return;
		}
		const most = strip.scrollWidth - strip.clientWidth;
		target = Math.max(0, Math.min(most, (target ?? strip.scrollLeft) + wheelClicks(event) * CLICK * step));
		strip.scrollTo({ left: target, behavior: still ? 'instant' : 'smooth' });
	}

	function onScroll() {
		left = strip!.scrollLeft;
		if (touched) {
			scrolledAway = true;
			onuse(); // also while it still rolls
		}
	}

	let touched = false;

	function onPointerDown(event: PointerEvent) {
		event.stopPropagation(); // it is not a swipe or a drag of the photo
		touched = event.pointerType === 'touch';
		target = undefined;
		if (touched) onuse();
	}

	function onClick(event: MouseEvent) {
		event.stopPropagation(); // beside the pictures too, it doesn't close the photo
		if (!first) return;
		const id = ids[Math.floor((event.clientX - first.getBoundingClientRect().left) / step)]; // also between two pictures
		if (!id || id === spot.id) return;
		scrolledAway = false; // so that it follows again
		onchoose(id);
	}

	function picture(node: HTMLImageElement, id: string) {
		const isVisible = () => {
			const { left, right } = node.getBoundingClientRect();
			return right > 0 && left < window.innerWidth;
		};
		const show = (url?: string) => {
			if (url) node.src = url;
		};
		const destroy = thumbnails.want(id, false, COPY, isVisible, show);
		return { destroy };
	}

	onMount(() => {
		const measure = () => {
			const middle = step ? (left + width / 2) / step : 0;
			const stepBefore = step;
			step = first!.getBoundingClientRect().width;
			width = strip!.clientWidth;
			if (stepBefore && strip) strip.scrollLeft = middle * step - width / 2;
		};
		const observer = new ResizeObserver(measure);
		observer.observe(strip!);
		observer.observe(first!);
		strip!.addEventListener('wheel', onWheel, { passive: false });
		strip!.addEventListener('scrollend', () => (target = undefined));
		return () => {
			observer.disconnect();
			window.clearTimeout(retryTimer);
			version++;
			thumbnails.end();
		};
	});
</script>

<!-- The photos can also be chosen with the arrow keys, so this is only for the mouse and fingers -->
<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
<div
	id="film-strip"
	data-control="strip"
	class="absolute inset-x-0 bottom-0"
	class:shown
	inert={!shown}
	style:--strip={height}
	onpointerdown={onPointerDown}
	onpointerenter={(event) => (hovered = event.pointerType !== 'touch')}
	onpointerleave={() => (hovered = false)}
	onclick={onClick}
>
	<div bind:this={strip} class="scroller" onscroll={onScroll}>
		<div class="film" style:width="calc({count} * var(--step))">
			<div bind:this={first} class="measure"></div>
			{#each places as place (place)}
				{@const id = ids[place]}
				<div class="place" class:current={id === spot.id} style:left="calc({place} * var(--step))">
					{#key id}
						{#if id}<img use:picture={id} alt="" draggable="false" />{/if}
					{/key}
				</div>
			{/each}
		</div>
	</div>
</div>

<style>
	#film-strip {
		--edge: 0.4rem;
		--gap: 0.25rem;
		--side: calc(var(--strip) - 2 * var(--edge));
		--step: calc(var(--side) + var(--gap));
		padding-bottom: env(safe-area-inset-bottom, 0px);
		background: rgb(0 0 0 / 0.55);
		cursor: default;
		opacity: 0;
		visibility: hidden;
		transition:
			opacity 0.2s,
			visibility 0.2s;
	}
	#film-strip.shown {
		opacity: 1;
		visibility: inherit; /* hidden with the photo when the shield is turned on */
	}
	:global([data-theme='day']) #film-strip {
		background: rgb(247 245 240 / 0.75);
	}
	.scroller {
		overflow: auto hidden;
		overscroll-behavior: contain;
		touch-action: pan-x;
		scrollbar-width: none;
	}
	.scroller::-webkit-scrollbar {
		display: none;
	}
	.film {
		position: relative;
		height: var(--strip);
		margin: 0 auto;
	}
	.measure {
		position: absolute;
		width: var(--step);
		height: 0;
	}
	.place {
		position: absolute;
		top: var(--edge);
		width: var(--side);
		height: var(--side);
		margin-left: calc(var(--gap) / 2);
		overflow: hidden;
		border-radius: 0.25rem;
		background: rgb(128 128 128 / 0.35);
		cursor: pointer;
	}
	.place img {
		width: 100%;
		height: 100%;
		object-fit: cover;
		opacity: 0.75;
		transition: opacity 0.15s;
		user-select: none;
		-webkit-touch-callout: none;
	}
	.place img:not([src]) {
		visibility: hidden;
	}
	@media (hover: hover) {
		.place:hover img {
			opacity: 1;
		}
	}
	.current {
		outline: 3px solid var(--primary-color);
	}
	.current img {
		opacity: 1;
	}
</style>
