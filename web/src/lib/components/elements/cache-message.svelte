<script lang="ts">
	import * as api from '$lib/index';

	interface Props {
		/** Photos that should be on screen by now are still loading */
		waiting: boolean;
	}
	let { waiting }: Props = $props();

	const LATE_MS = 1000;
	const FLASH_MS = 1000; // on, and then off

	let visible = $state(false);

	const sleep = (ms: number) => new Promise((resolve) => window.setTimeout(resolve, ms));
	// A slow network makes photos late too, so the server says whether it is resizing any
	const isResizing = () => api.getCacheStatus().then(
		({ resizing }) => resizing > 0,
		() => false
	);

	$effect(() => {
		if (!waiting) return;
		let ended = false;
		(async () => {
			await sleep(LATE_MS);
			let resizing = !ended && (await isResizing());
			while (!ended) {
				if (resizing) {
					visible = true;
					await sleep(FLASH_MS);
					if (ended) return;
					visible = false;
				}
				[resizing] = await Promise.all([isResizing(), sleep(FLASH_MS)]);
			}
		})();
		return () => {
			ended = true;
			visible = false;
		};
	});
</script>

{#if visible}
	<p
		id="cache-message"
		class="pointer-events-none fixed top-3 left-1/2 z-100 w-max max-w-[calc(100vw-8.5rem)] -translate-x-1/2 rounded-lg bg-frame-panel/45 px-3 py-1 text-center text-(length:--bar-text) [@media(hover:none)_and_(pointer:coarse)]:text-[0.74rem] text-frame-panel-text text-shadow-[0_0_3px_var(--panel-color)]"
	>
		Caching files
	</p>
{/if}
