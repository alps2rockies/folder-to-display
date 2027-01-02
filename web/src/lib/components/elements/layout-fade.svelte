<script lang="ts">
	import { onMount, tick, untrack } from 'svelte';
	import { configStore } from '$lib/stores/config.store';
	import { slideshowShown } from '$lib/stores/grid.store';
	import { slideshowStore } from '$lib/stores/slideshow.store';
	import { shieldPending } from '$lib/stores/shield.store';
	import { slideshowWaits } from '$lib/stores/viewer.store';

	// Another layout starts with other photos. A picture of the old one stays above it until they are there, and
	// then fades away. Place it before the slideshow, so that it is taken while the old photos are still there.
	const FADE_MS = 350;
	const LONGEST_MS = 5000; // for the new photos
	const { instantTransition } = slideshowStore;

	let holder: HTMLElement;
	let timer: number | undefined;
	let fading: Animation | undefined;

	// Not if the shield, the sources or a filter change with it, because then the old photos must not stay
	const choiceOf = () =>
		JSON.stringify([$configStore.defaultOnly, $configStore.defaultSource, $configStore.photoSources, $configStore.favoriteFilter]);
	let layout = untrack(() => $configStore.layout);
	let choice = untrack(choiceOf);

	$effect.pre(() => {
		const [now, chosen, hidden] = [$configStore.layout, choiceOf(), $shieldPending !== undefined];
		untrack(() => {
			const same = chosen === choice && !hidden;
			if (!same) remove();
			if (same && now !== layout && !$slideshowWaits) keep();
			[layout, choice] = [now, chosen];
		});
	});

	function keep() {
		const old = document.querySelector<HTMLElement>('[data-slideshow]');
		if (!old || !holder || !$slideshowShown) return;
		remove();
		// In a document that loads nothing, or the photos would be asked for again
		const copy = document.implementation.createHTMLDocument().importNode(old, true);
		const copies = copy.querySelectorAll<HTMLElement>('*');
		// Moving photos stop where they are
		old.querySelectorAll<HTMLElement>('*').forEach((element, i) => {
			const { transform, opacity } = getComputedStyle(element);
			Object.assign(copies[i].style, { animation: 'none', transition: 'none', transform, opacity });
			copies[i].removeAttribute('id');
			copies[i].removeAttribute('data-photo');
			copies[i].removeAttribute('data-single');
			if (element instanceof HTMLImageElement) copies[i].replaceWith(painted(element, copies[i]));
		});
		copy.querySelectorAll('button, [role]').forEach((element) => element.remove());
		copy.removeAttribute('data-slideshow');
		holder.append(copy);
		$slideshowShown = false;
		$instantTransition = true; // the new photos are complete under it
		timer = window.setTimeout(fade, LONGEST_MS);
	}

	// The old slideshow frees its photos when it ends, so a copy of the element would stay empty
	function painted(image: HTMLImageElement, copy: HTMLElement) {
		const canvas = document.createElement('canvas');
		const { naturalWidth: w, naturalHeight: h } = image;
		const { clientWidth, clientHeight } = image;
		const scale = Math.min(1, (Math.max(clientWidth / w, clientHeight / h) || 0) * window.devicePixelRatio);
		canvas.width = Math.max(1, Math.round(w * scale));
		canvas.height = Math.max(1, Math.round(h * scale));
		canvas.className = copy.className;
		canvas.style.cssText = copy.style.cssText;
		if (image.complete && w) canvas.getContext('2d')?.drawImage(image, 0, 0, canvas.width, canvas.height);
		return canvas;
	}

	async function fade() {
		window.clearTimeout(timer);
		await tick();
		const animation = (fading = holder?.animate([{ opacity: 1 }, { opacity: 0 }], { duration: FADE_MS, fill: 'forwards' }));
		animation.onfinish = () => fading === animation && remove();
	}

	function remove() {
		window.clearTimeout(timer);
		fading?.cancel();
		fading = undefined;
		holder?.replaceChildren();
	}

	$effect(() => {
		if ($slideshowShown && holder?.childElementCount && !fading) untrack(fade);
	});

	onMount(() => remove);
</script>

<div bind:this={holder} aria-hidden="true" class="pointer-events-none fixed inset-0 z-1"></div>
