<script lang="ts">
	import { onDestroy, onMount } from 'svelte';
	import { mdiShieldCheck, mdiShieldOutline } from '@mdi/js';
	import Icon from './icon.svelte';
	import { modes } from '$lib/modes';
	import { chooseOpening, endOpening, holdOpening, leaveOpening, opening, openingShown } from '$lib/opening';
	import { configStore } from '$lib/stores/config.store';
	import { shieldPending, shieldPressed } from '$lib/stores/shield.store';
	import { CANVAS_HEIGHT, CANVAS_WIDTH, drawSplash, playSplash } from '$lib/splash';

	let canvas: HTMLCanvasElement;

	const shield = $derived($shieldPending ?? !!$configStore.defaultOnly);
	const hasShield = $derived(!!$configStore.defaultSource || shield);

	let byMouse = false; // the last press. A mouse keeps the buttons as long as it is on them.
	function onShield(event: MouseEvent) {
		holdOpening(!(byMouse && event.detail)); // 0 is a key
		$shieldPressed = true;
	}

	onMount(() => {
		$openingShown = true;
		playSplash();
		const ctx = canvas.getContext('2d');
		if (!ctx) return;
		let next = 0;
		const frame = () => {
			if (drawSplash(ctx)) next = requestAnimationFrame(frame);
		};
		frame();
		return () => cancelAnimationFrame(next);
	});

	// Browsers also report a mouse that was already there, or under which something appears, so only its movement counts
	let mouseAt = '';
	function onMove(event: PointerEvent) {
		if (event.pointerType === 'touch') return;
		const at = `${event.screenX},${event.screenY}`;
		if (at === mouseAt) return;
		const moved = !!mouseAt;
		mouseAt = at;
		if (!(event.target as Element).closest('[data-opening]')) leaveOpening();
		else if (moved) holdOpening();
	}

	onDestroy(() => {
		// Unless another one takes over, the slideshow has started
		window.setTimeout(() => {
			if (document.getElementById('logo')) return;
			$openingShown = false;
			if ($opening === 'slideshow') endOpening();
		});
	});
</script>

<svelte:window onpointermove={onMove} />
<svelte:document onmouseleave={leaveOpening} />

<!-- The photos take the middle half of the canvas, so on phones its empty sides may stick out -->
<div class="pointer-events-none fixed inset-0 grid place-content-center overflow-hidden" style="--width: min(160vmin, max(900px, 45vw))">
	<canvas
		bind:this={canvas}
		id="logo"
		class="w-(--width) max-w-none"
		width={CANVAS_WIDTH}
		height={CANVAS_HEIGHT}
		aria-label="Loading"
	></canvas>
	{#if $opening}
		<div id="opening-modes" data-opening role="group" aria-label="Open">
			{#each $modes as { mode, text, icon } (mode)}
				<button
					type="button"
					class:current={mode === $opening}
					aria-label={text}
					title={text}
					aria-current={mode === $opening}
					onclick={() => chooseOpening(mode)}
				>
					<Icon path={icon} size="1.7rem" ariaHidden />
				</button>
			{/each}
		</div>
		{#if hasShield}
			<button
				type="button"
				id="opening-shield"
				data-opening
				role="switch"
				aria-checked={shield}
				aria-label="Only show default source"
				title="Only show default source"
				onpointerdown={(event) => (byMouse = event.pointerType === 'mouse')}
				onclick={onShield}
			>
				<Icon path={shield ? mdiShieldCheck : mdiShieldOutline} size="1.7rem" ariaHidden />
			</button>
		{/if}
	{/if}
</div>

<style>
	/* At the top of the screen, below the camera of a phone */
	#opening-modes,
	#opening-shield {
		--modes-top: max(0.75rem, env(safe-area-inset-top, 0px) + 0.5rem);
		position: absolute;
		left: 50%;
		top: var(--modes-top);
		z-index: 1;
		pointer-events: auto;
		translate: -50% 0;
	}
	#opening-modes {
		display: flex;
		gap: 0.5rem;
	}
	/* Its middle is two thirds of the way up from the photos to the modes, but it never covers those */
	#opening-shield {
		--modes-end: calc(var(--modes-top) + 2.8rem);
		--photos-top: calc(50% - var(--width) * 0.172); /* as splash.ts draws them */
		top: max(var(--modes-end) + 0.5rem, var(--modes-end) + (var(--photos-top) - var(--modes-end)) / 3 - 1.4rem);
	}
	#opening-modes button,
	#opening-shield {
		display: grid;
		place-items: center;
		width: 2.8rem;
		height: 2.8rem;
		border-radius: 0.6rem;
		color: var(--primary-color);
		background: color-mix(in srgb, var(--primary-color) 14%, var(--secondary-color));
		cursor: pointer;
	}
	#opening-modes button:hover,
	#opening-shield:hover {
		background: color-mix(in srgb, var(--primary-color) 26%, var(--secondary-color));
	}
	#opening-modes button.current {
		color: var(--secondary-color);
		background: var(--primary-color);
	}
	/* The same red as in the filter menu */
	#opening-shield[aria-checked='false'] {
		color: #fff;
		background: #8e3b3b;
	}
	#opening-shield[aria-checked='false']:hover {
		background: #a34646;
	}
</style>
