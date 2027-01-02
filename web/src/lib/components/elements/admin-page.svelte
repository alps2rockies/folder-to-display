<script lang="ts">
	import { onMount } from 'svelte';
	import { galleryState, onStep, stepForward } from '$lib/hooks/galleryHistory';
	import { adminOpen, adminReturns } from '$lib/stores/viewer.store';

	// The admin page, over everything else, which waits behind it just as it was. Its entry in the history makes the
	// back button of the browser close it too.
	interface Props {
		prepare: () => Promise<unknown>; // what is behind it, before that shows again
	}
	let { prepare }: Props = $props();

	const PREPARE_MS = 2000; // the longest wait for that, if the server doesn't answer

	type AdminWindow = Window & { goBack?: (action: () => void) => Promise<void> | void };

	let frame: HTMLIFrameElement;
	let problem = $state(false);
	let allowed = false; // its edits are saved, or aren't wanted

	function onLoad() {
		problem = !adminWindow()?.goBack;
		if (!problem) frame.focus();
	}

	/** Nothing if the browser shows an error of its own instead */
	function adminWindow() {
		const page = frame.contentWindow as AdminWindow | null;
		try {
			return page?.document ? page : undefined;
		} catch {
			return undefined;
		}
	}

	/** Its edits are saved first. If that fails, the page says why and stays. */
	async function askToLeave() {
		const goBack = adminWindow()?.goBack;
		if (!goBack) return true;
		let may = false;
		await goBack(() => (may = true));
		return may;
	}

	function leave() {
		allowed = true;
		history.back();
	}

	let closing = false;
	async function close() {
		if (closing) return;
		closing = true;
		await Promise.race([prepare(), new Promise((resolve) => window.setTimeout(resolve, PREPARE_MS))]);
		$adminOpen = false;
		$adminReturns++;
	}

	onMount(() => {
		const onMessage = (event: MessageEvent) => {
			if (event.source === frame.contentWindow && event.origin === location.origin && event.data === 'close-admin') leave();
		};
		window.addEventListener('message', onMessage);
		const stopSteps = onStep(async () => {
			if (galleryState().admin) return;
			if (allowed || (await askToLeave()) || galleryState().admin) return close();
			stepForward();
		});
		return () => {
			window.removeEventListener('message', onMessage);
			stopSteps();
		};
	});
</script>

<!-- A key only comes here when the focus has left the admin page -->
<div class="admin fixed inset-0 bg-frame-secondary">
	<iframe bind:this={frame} id="admin-page" title="Admin page" src="/admin" class:hidden={problem} class="block h-full w-full border-0" onload={onLoad}></iframe>
	{#if problem}
		<div class="flex h-full flex-col items-center justify-center gap-4 p-4 text-center text-frame-primary">
			<p role="alert">The admin page can't be loaded.</p>
			<button type="button" class="rounded-lg border border-current px-4 py-2" onclick={leave}>Back to Media</button>
		</div>
	{/if}
</div>

<style>
	.admin {
		z-index: 10000;
		padding: env(safe-area-inset-top, 0px) env(safe-area-inset-right, 0px) env(safe-area-inset-bottom, 0px) env(safe-area-inset-left, 0px);
	}
</style>
