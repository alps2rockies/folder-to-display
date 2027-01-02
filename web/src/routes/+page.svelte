<script lang="ts">
	import * as api from '$lib/index';
	import { onMount, untrack } from 'svelte';
	import { MediaQuery } from 'svelte/reactivity';
	import HomePage from '$lib/components/home-page/home-page.svelte';
	import LoadingElement from '$lib/components/elements/LoadingElement.svelte';
	import LayoutFade from '$lib/components/elements/layout-fade.svelte';
	import GridPage from '$lib/components/grid-page/grid-page.svelte';
	import GalleryPage from '$lib/components/gallery-page/gallery-page.svelte';
	import WallPage from '$lib/components/wall-page/wall-page.svelte';
	import PhotoViewer from '$lib/components/elements/photo-viewer.svelte';
	import AdminPage from '$lib/components/elements/admin-page.svelte';
	import VideoPlayer from '$lib/components/elements/video-player.svelte';
	import TouchScreen from '$lib/components/elements/touch-screen.svelte';
	import QuickSettings from '$lib/components/elements/quick-settings.svelte';
	import TokenWarning from '$lib/components/elements/token-warning.svelte';
	import { configStore } from '$lib/stores/config.store';
	import { withZoom } from '$lib/stores/zoomLevels';
	import { followGallery } from '$lib/hooks/galleryHistory';
	import { adminOpen, adminReturns, colorsTried, galleryOpen, removedPhotos, slideshowWaits, videosOpen, viewedVideo, wallOpen } from '$lib/stores/viewer.store';
	import { shieldPending, shieldProblem } from '$lib/stores/shield.store';
	import { checkOpening, openingShown } from '$lib/opening';
	import { clientIdentifierStore } from '$lib/stores/persist.store';
	import { applyTheme, inGallery } from '$lib/hooks/useTheme';

	const CONFIG_CHECK_MS = 60000;

	const isGrid = $derived($configStore.layout === 'grid');

	// These apply while the slideshow runs. A change to any other setting starts it over.
	const liveSettings = $derived([
		'theme',
		'background',
		'borderSize',
		'accent',
		'keepAwake',
		'openIn',
		'gallerySize',
		'galleryNames',
		'wallSize',
		'zoomSet',
		'wallVideos',
		'wallMotion',
		'hasVideos',
		'defaultVideoSource',
		'videoSources',
		'favoritesFlat',
		'folderOrder',
		'groupBySource',
		'favoritesVersion',
		'favoriteTypes',
		'favoriteDetails',
		'favoriteTop',
		'noFavorites',
		'fadeTime',
		'transition',
		'kenBurns',
		'imageFill',
		'keepTop',
		'gridSpeed',
		'gridSize',
		'gridShape',
		'gridWideCells',
		...(isGrid ? ['photoTime'] : [])
	]);
	const restartOn = $derived(
		JSON.stringify(Object.entries($configStore).filter(([key]) => !liveSettings.includes(key)))
	);

	// Followed by the automatic mode, also when it changes during the day
	const deviceIsDark = new MediaQuery('(prefers-color-scheme: dark)');
	$effect(() => {
		const { accent = $configStore.accent, background = $configStore.background } = $colorsTried;
		applyTheme(
			{ ...$configStore, accent, background: $galleryOpen ? inGallery(background) : background },
			deviceIsDark.current
		);
	});

	// Picks up changes made on the admin page. Reloading would leave full screen, so that is only
	// done when the server was updated and has other settings than this page knows.
	async function checkConfig() {
		const current = $configStore;
		try {
			const res = await api.getConfig({ clientIdentifier: $clientIdentifierStore });
			// Skip the answer if the quick settings changed something in the meantime
			if (res.status !== 200 || $configStore !== current) return;
			if (Object.keys(res.data).join() !== Object.keys(current).join()) window.location.reload();
			else if (JSON.stringify(withZoom(res.data)) !== JSON.stringify(current)) configStore.ps(res.data);
		} catch {
			// Server unreachable; try again next time
		}
	}

	// The shield leaves nothing of the videos if none of their sources is the default one
	$effect.pre(() => {
		if ($configStore.defaultOnly && !$configStore.hasVideos) $videosOpen = false;
	});

	// The same before they have opened
	$effect.pre(() => checkOpening(!!$configStore.hasVideos));

	// Favorites can have changed in the gallery or on a large photo
	let waited = false;
	$effect(() => {
		const waits = $slideshowWaits;
		untrack(() => {
			if (waited && !waits && $configStore.favoriteFilter?.length) checkConfig();
			waited = waits;
		});
	});

	// Nothing changes behind the admin page until it closes. A key that gets here is for that page.
	function onKey(event: KeyboardEvent) {
		if (!$adminOpen) return;
		event.stopImmediatePropagation();
		document.getElementById('admin-page')?.focus();
	}
	// Already here, so that it comes before all others
	window.addEventListener('keydown', onKey, true);

	// Photos that were put back on the admin page can play again
	$effect(() => {
		if (!$adminReturns) return;
		const removed = untrack(() => [...$removedPhotos]);
		if (!removed.length) return;
		api.stillPlaying(removed).then(
			(back) => ($removedPhotos = new Set([...$removedPhotos].filter((id) => !back.has(id)))),
			(err) => console.warn(err)
		);
	});

	onMount(() => {
		const timer = window.setInterval(() => $adminOpen || checkConfig(), CONFIG_CHECK_MS);
		const stopFollowing = followGallery();
		return () => {
			window.clearInterval(timer);
			window.removeEventListener('keydown', onKey, true);
			stopFollowing();
		};
	});
</script>

<svelte:head>
	<title>Alpvio</title>
</svelte:head>
<!-- Out of reach for the Tab key and screen readers while the admin page is over it -->
<div class="contents" inert={$adminOpen}>
<LayoutFade />
{#if $shieldPending === undefined}
	{#key restartOn}
		{#if isGrid}
			<GridPage />
		{:else}
			<HomePage />
		{/if}
	{/key}
{:else}
	<!-- Without the slideshow, no photo or list that it has loaded can come back -->
	<div class="fixed h-dvh-safe w-screen bg-frame-secondary">
		<!-- The opening picture stays, unless the reason why the shield isn't on needs its place -->
		{#if $openingShown && !$shieldProblem}<LoadingElement />{/if}
	</div>
{/if}
{#if $wallOpen && $shieldPending === undefined}
	<!-- Another choice of photos makes another wall -->
	{#key `${$configStore.defaultOnly} ${$configStore.defaultSource} ${$configStore.favoriteFilter} ${$configStore.photoSources} ${$configStore.wallVideos && $configStore.videoSources}`}
		<WallPage />
	{/key}
{/if}
<QuickSettings />
<PhotoViewer />
<!-- After the photo viewer, which gets the keys first. It starts over when the shield changes. -->
{#if $galleryOpen && $shieldPending === undefined}
	{#key `${$configStore.defaultOnly} ${$configStore.defaultSource} ${$videosOpen && $configStore.defaultVideoSource} ${$videosOpen}`}
		<GalleryPage />
	{/key}
{/if}
{#if $viewedVideo}
	<VideoPlayer />
{/if}
<TouchScreen />
{#if $configStore.tokenMissing}
	<TokenWarning />
{/if}
</div>
{#if $adminOpen}
	<AdminPage prepare={checkConfig} />
{/if}
