<script lang="ts" module>
	// For the next videos too, until the page is loaded again
	let volume = 1;
	let muted = false;
	let nameShown = $state(false);
	let enteredFullscreen = false; // for the videos, so closing them ends that
</script>

<script lang="ts">
	import * as api from '$lib/index';
	import { onMount, untrack } from 'svelte';
	import { fade } from 'svelte/transition';
	import { mdiChevronLeft, mdiChevronRight, mdiClose, mdiFullscreen, mdiFullscreenExit, mdiInformationVariant, mdiPause, mdiPictureInPictureBottomRight, mdiPlay, mdiVolumeHigh, mdiVolumeOff } from '@mdi/js';
	import Icon from './icon.svelte';
	import Mark from './mark.svelte';
	import MarkFlight, { FLIGHT_MS } from './mark-flight.svelte';
	import TrashCanIcon from './trash-can.svelte';
	import { HOLD_FOR_TYPES, markLabel, nextMark } from '$lib/constants/favorites';
	import { holdButton } from '$lib/hooks/holdButton';
	import { isNear, isNearTop } from '$lib/constants/near';
	import { canHear, canPlay, canSetVolume, lengthText, type VideoFormat } from '$lib/constants/video';
	import { deleteVideo } from '$lib/hooks/deleteVideos';
	import { isMouseWheel, RED_MS, wheelClicks } from '$lib/constants/pinch';
	import { TrashCan } from '$lib/hooks/trashCan.svelte';
	import { readable } from '$lib/hooks/readable';
	import { galleryState, onStep } from '$lib/hooks/galleryHistory';
	import { configStore } from '$lib/stores/config.store';
	import { chosenFound, folderQuestionOpen, menuAt, galleryAmong, galleryOpen, markChanged, markChoice, namesHeld, searchOpen, videoControls, videoPlace, videoPlaying, videosLeaving, viewedVideo, type HeldOn, type ViewedVideo } from '$lib/stores/viewer.store';

	const CONTROLS_MS = 2500; // without any movement of the mouse
	const TOUCH_CONTROLS_MS = 3500; // after a tap
	const SKIP = 5; // seconds, with the arrow keys
	const LOUDER = 0.1;
	const BAR_KEYS = [' ', 'arrowleft', 'arrowright', 'arrowup', 'arrowdown', 'm']; // these show the bar
	const NOTE_MS = 6000;
	const IDLE_MS = 10 * 60000; // without any input while it is paused, the slideshow behind it goes on

	let video: HTMLVideoElement;
	let format: (VideoFormat & { url: string }) | undefined = $state.raw();
	let around: api.PhotoAround | undefined = $state.raw();
	let mark: string | undefined = $state();
	let given = $state(false);
	let flight: { mark: string; before: string } | undefined = $state.raw(); // like that of a photo
	const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
	const trash = new TrashCan('delete-video');
	let message = $state(''); // why it doesn't play
	let note = $state('');
	let paused = $state(true);
	let halted = $state(false); // paused after it has played, and not because it is loading
	let failedAt = -Infinity; // in seconds, where it was tried again
	let controlsTimer: number | undefined;
	let noteTimer: number | undefined;
	let givenTimer: number | undefined;

	const name = $derived($viewedVideo?.name || around?.name);
	const toggleName = () => (nameShown = !nameShown);
	const close = () => ($viewedVideo = undefined);

	$effect(() => {
		const video = $viewedVideo;
		if (video) untrack(() => load(video));
	});
	const isOld = (id: string) => $viewedVideo?.id !== id;

	async function load({ id, at: from = 0, paused: waits = false }: ViewedVideo) {
		format = around = mark = flight = undefined;
		given = false;
		message = note = '';
		failedAt = -Infinity;
		stop();
		wheelTo = undefined;
		at = from;
		length = 0;
		blocked = halted = false;
		if (touch) showControls();
		api.getPhotoAround(id, $chosenFound?.search || $searchOpen || ($galleryOpen ? $galleryAmong : 'filter'), true).then(
			(found) => {
				if (isOld(id)) return;
				around = found;
				mark = found.mark;
			},
			(err) => console.warn('No other videos:', err)
		);
		await start(id, from, waits);
	}

	async function start(id: string, from = 0, waits = false) {
		try {
			const found = await api.getVideo(id);
			if (isOld(id)) return;
			format = found;
			if (!canPlay(found)) {
				message = `This video can't play on this device. Its format is ${found.name}, which this browser doesn't support.`;
				return;
			}
			if (!canHear(found)) say("The sound of this video can't play on this device.");
			video.src = found.url;
			if (from) video.currentTime = from;
			if (waits) return void (halted = true);
			await video.play();
		} catch (err) {
			// Safari can ask for another tap on its play button first, and the next video ends the wait for this one
			if (!isOld(id) && (err as Error).name === 'NotAllowedError') blocked = true;
			if (isOld(id) || ['NotAllowedError', 'AbortError', 'NotSupportedError'].includes((err as Error).name)) return;
			message = (err as Error).message;
		}
	}

	/** Also ends its download */
	function stop() {
		video.pause();
		video.removeAttribute('src');
		video.load();
	}

	// The link may have ended, or the server was away, so it is tried once more from the same place
	function onError() {
		if (!$viewedVideo || !video.getAttribute('src')) return;
		const at = video.currentTime;
		if (at <= failedAt + 1) {
			message = `This video can't be played${format?.name ? ` (${format.name})` : ''}. The file may be damaged, or this device doesn't support it.`;
			return;
		}
		failedAt = at;
		start($viewedVideo.id, at);
	}

	function say(text: string) {
		note = text;
		window.clearTimeout(noteTimer);
		noteTimer = window.setTimeout(() => (note = ''), NOTE_MS);
	}

	// Those that are being deleted are left out
	const beside = (way: 'next' | 'previous') =>
		around?.[way === 'next' ? 'after' : 'before'].find((id) => id !== $viewedVideo?.id && !$videosLeaving.has(id));

	function go(way: 'next' | 'previous') {
		const id = beside(way);
		if (id) $viewedVideo = { id, name: '' };
	}

	let canDelete = $state(false);

	function remove() {
		const video = $viewedVideo;
		if (!video || !around || $videosLeaving.has(video.id)) return; // it has just appeared, or is on its way out
		if (!canDelete) {
			if (around.destructive) say('To delete videos, sign in at the admin page in this browser.');
			return;
		}
		const next = beside('next');
		flight = undefined;
		const { landed } = tossFrame();
		showPart('top');
		stop();
		deleteVideo(video.id);
		if (next) $viewedVideo = { id: next, name: '' };
		else landed.then(() => !isOld(video.id) && close());
	}

	/** What is on screen now becomes the paper */
	function tossFrame() {
		const { videoWidth: w, videoHeight: h } = video;
		const { innerWidth, innerHeight } = window;
		const fit = Math.min(innerWidth / w, innerHeight / h);
		const area = { left: (innerWidth - w * fit) / 2, top: (innerHeight - h * fit) / 2, width: w * fit, height: h * fit };
		return trash.toss(w && video.readyState > 1 ? video : undefined, area);
	}

	async function setMark(wanted: string) {
		const video = $viewedVideo;
		if (!video || mark === undefined) return;
		const before = mark;
		mark = wanted;
		given = !!wanted;
		flight = given && !still ? { mark: wanted, before: flight?.before ?? before } : undefined;
		window.clearTimeout(givenTimer);
		givenTimer = window.setTimeout(() => (given = false), RED_MS + (flight ? FLIGHT_MS : 0));
		$markChanged = { photo: video.id, mark: wanted };
		try {
			await api.markFavorites([], [video.id], wanted, true);
		} catch (err) {
			$markChanged = { photo: video.id, mark: before };
			if (isOld(video.id)) return;
			mark = before;
			flight = undefined;
			given = false;
			say((err as Error).message);
		}
	}
	// Holding the symbol opens the list of types, and so does a right click anywhere
	function chooseMark(at = document.getElementById('favorite-video')?.getBoundingClientRect(), heldOn: HeldOn = 'symbol') {
		if (!$viewedVideo || !at || mark === undefined || $markChoice || $folderQuestionOpen) return;
		const onchoose = (type: string) => {
			showPart('top');
			setMark(type);
		};
		const deletes = canDelete && heldOn !== 'symbol' ? [{ text: 'Delete video', action: remove }] : [];
		$markChoice = { at, heldOn, mark, photo: $viewedVideo.id, video: true, onchoose, deletes };
	}
	$effect(() => {
		const at = $menuAt;
		if (!at || !$viewedVideo || mark === undefined) return; // it can still be loading
		untrack(() => {
			chooseMark(at, 'picture');
			$menuAt = undefined;
		});
	});
	const changeMark = () => setMark(nextMark(mark ?? '', $configStore));

	// On touch screens, a tap shows all controls for a moment. With a mouse, they show while it moves close
	// to any of them, and while the video is paused. A key shows only what it is for.
	type Part = 'top' | 'bar' | 'play' | 'previous' | 'next';
	let touch = $state(window.matchMedia('(hover: none) and (pointer: coarse)').matches);
	let controls = $state(false); // all of them
	let keyed: Part | undefined = $state(); // what a key was for
	let near = $state(false);
	let moving = $state(false);
	let blocked = $state(false); // the browser only plays it after a press
	let mouseAt = '';
	const shows = (part: Part) =>
		!!message || controls || (touch ? paused : halted || blocked || keyed === part || (moving && near));
	$effect(() => videoControls.set(shows('top')));

	function hideLater() {
		window.clearTimeout(controlsTimer);
		controlsTimer = window.setTimeout(() => {
			if (sliding || $markChoice) return hideLater();
			if (!touch && document.querySelector('#video-player :is(button, input):hover, #filter-button:hover')) return hideLater();
			controls = moving = false;
			keyed = undefined;
		}, touch ? TOUCH_CONTROLS_MS : CONTROLS_MS);
	}

	function showControls() {
		controls = true;
		hideLater();
	}

	function showPart(part: Part) {
		if (touch) return showControls();
		keyed = part;
		hideLater();
	}

	function isNearAny({ clientX: x, clientY: y }: PointerEvent) {
		const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
		const { innerWidth: width, innerHeight: height } = window;
		return (
			isNearTop(y, rem) ||
			height - y < Math.min(9 * rem, 0.3 * height) ||
			[3 * rem, width / 2, width - 3 * rem].some((button) => isNear(x - button, y - height / 2))
		);
	}

	// A finger that stays still on the video opens the list too, also on the button in the middle
	const FINGER = 20; // in pixels, around its middle
	const HOLD_MS = 500;
	const HOLD_MOVE = 10; // in pixels
	let finger: { x: number; y: number } | undefined; // while it may still open it
	let fingerTimer: number | undefined;
	let wasHeld = false; // so letting go is not a tap

	function onFinger(event: PointerEvent) {
		if (event.type === 'pointermove' && (!finger || Math.hypot(event.clientX - finger.x, event.clientY - finger.y) <= HOLD_MOVE)) return;
		window.clearTimeout(fingerTimer);
		finger = undefined;
		if (event.type !== 'pointerdown') return;
		wasHeld = false;
		const target = event.target as Element;
		if (event.pointerType !== 'touch' || !event.isPrimary || !target.closest('#video-player') || target.closest('input, a, button:not(#play-video)')) return;
		const { clientX: x, clientY: y } = event;
		finger = { x, y };
		const open = () => {
			if (!finger || !$viewedVideo) return;
			if (mark === undefined) return void (fingerTimer = window.setTimeout(open, 100)); // the server hasn't told yet
			finger = undefined;
			chooseMark(new DOMRect(x - FINGER, y - FINGER, 2 * FINGER, 2 * FINGER), 'finger');
			wasHeld = !!$markChoice;
		};
		fingerTimer = window.setTimeout(open, HOLD_MS);
	}
	onMount(() => () => window.clearTimeout(fingerTimer));

	function onPointer(event: PointerEvent) {
		onFinger(event);
		if (event.type === 'pointerdown') onlyShows = event.pointerType === 'touch' && !(touch && shows('top'));
		waitIdle();
		if (event.pointerType === 'touch') {
			touch = true;
			return showControls();
		}
		const at = `${event.screenX},${event.screenY}`;
		if (event.type === 'pointermove' && at === mouseAt) return; // Chrome also reports it when only what is under it changes
		mouseAt = at;
		if (touch) controls = touch = false;
		moving = true;
		hideLater();
		// The bar must not go away while something on it is dragged
		if (!event.buttons) near = isNearAny(event);
	}

	// The wheel moves through the video: down is forward. While the browser looks for a place, what is turned meanwhile adds up to one jump.
	let wheelTo: number | undefined;

	function onWheel(event: WheelEvent) {
		if (event.ctrlKey || message) return;
		event.preventDefault();
		const clicks = isMouseWheel(event) ? wheelClicks(event) : event.deltaY / 100;
		const { duration } = video;
		if (!clicks || !Number.isFinite(duration)) return;
		const step = Math.max(1, Math.min(30, 0.02 * duration));
		wheelTo = Math.max(0, Math.min(duration, (wheelTo ?? video.currentTime) + clicks * step));
		if (!video.seeking) video.currentTime = wheelTo;
		showPart('bar');
	}

	// The bar
	let at = $state(0); // in seconds
	let length = $state(0);
	let silent = $state(muted);
	let loud = $state(volume);
	let audible = volume || 1; // the last one that wasn't 0, for turning the sound on again
	let sliding = false; // a finger or the mouse is on a slider
	let volumeWorks = $state(false); // not on an iPhone
	let volumeOpen = $state(false); // above the button, on touch screens
	$effect(() => {
		if (!touch || !shows('bar')) volumeOpen = false;
	});
	let isFullscreen = $state(!!document.fullscreenElement);
	let onlyShows = false; // a tap that brings the buttons back must not press the one that appears under it

	function onTap(event: MouseEvent) {
		if (!(onlyShows || wasHeld) || !event.detail) return; // or it is a key
		event.preventDefault();
		event.stopPropagation();
	}

	function onTime() {
		if (wheelTo === undefined) at = video.currentTime;
		length = Number.isFinite(video.duration) ? video.duration : 0;
	}

	function onSlide(event: Event & { currentTarget: HTMLInputElement }) {
		at = wheelTo = event.currentTarget.valueAsNumber;
		if (!video.seeking) video.currentTime = at;
		showPart('bar');
	}

	function onLoudness(event: Event & { currentTarget: HTMLInputElement }) {
		video.volume = event.currentTarget.valueAsNumber;
		video.muted = !video.volume;
		showPart('bar');
	}

	// On touch screens, the first tap shows the slider
	function onSound() {
		if (touch && volumeWorks && !volumeOpen) {
			volumeOpen = true;
			return;
		}
		video.muted = !video.muted;
		if (!video.muted && !video.volume) video.volume = audible;
	}

	function onSlideEnd(event: PointerEvent & { currentTarget: HTMLInputElement }) {
		sliding = false;
		if (volume) audible = volume;
		event.currentTarget.blur(); // or the keys would be for the slider from now on
		showPart('bar');
	}

	/** An iPhone only has it for the video itself, there with the controls of the system */
	async function toggleFullscreen() {
		try {
			if (document.fullscreenElement) {
				enteredFullscreen = false;
				await document.exitFullscreen();
			} else if (document.fullscreenEnabled) {
				await document.documentElement.requestFullscreen({ navigationUI: 'hide' });
				enteredFullscreen = true;
			} else (video as HTMLVideoElement & { webkitEnterFullscreen?: () => void }).webkitEnterFullscreen?.();
		} catch (err) {
			console.warn('Could not change full screen:', err);
		}
	}

	const onFullscreen = () => (isFullscreen = !!document.fullscreenElement);

	function onSeeked() {
		if (wheelTo !== undefined && Math.abs(video.currentTime - wheelTo) > 0.1) video.currentTime = wheelTo;
		else wheelTo = undefined;
	}

	function wheel(node: HTMLElement) {
		node.addEventListener('wheel', onWheel, { passive: false }); // or what is behind it would scroll
	}

	// A tap only shows the buttons
	function onVideoClick() {
		if (!touch && !message) togglePlay();
	}

	function onVideoDoubleClick() {
		if (!touch && !message) toggleFullscreen();
	}

	// A small window above all others, only with a mouse. It closes with the video, and where there is no such
	// function there is no button.
	const canFloat = document.pictureInPictureEnabled && 'requestPictureInPicture' in HTMLVideoElement.prototype;
	let floating = $state(false);

	async function toggleFloating() {
		try {
			if (document.pictureInPictureElement) await document.exitPictureInPicture();
			else await video.requestPictureInPicture();
		} catch (err) {
			console.warn('No picture in picture:', err);
			say("This video can't be shown in a small window.");
		}
	}

	function onVolume() {
		({ volume, muted } = video);
		silent = muted;
		loud = volume;
	}

	const togglePlay = () => (video.paused ? video.play().catch(() => {}) : video.pause());

	// All keys are for the video, and not for the gallery or the slideshow behind it
	function onKey(event: KeyboardEvent) {
		waitIdle();
		if (event.ctrlKey || event.altKey || event.metaKey) return;
		const at = event.target as Element | null;
		if (at?.closest?.('[data-quick-settings], [data-deleted-photos], input, select')) return;
		if (event.key === 'Tab') showControls(); // to all of them
		event.stopPropagation();
		const onButton = !!at?.closest?.('#video-player button');
		if (event.key === 'Tab' || (onButton && [' ', 'Enter'].includes(event.key))) return;
		if (event.key === 'Escape') close();
		else if (event.key === ' ') {
			if (!event.repeat) togglePlay();
		}
		else if (event.key === 'ArrowRight') video.currentTime += SKIP;
		else if (event.key === 'ArrowLeft') video.currentTime -= SKIP;
		else if (event.key === 'ArrowUp') video.volume = Math.min(1, video.volume + LOUDER);
		else if (event.key === 'ArrowDown') video.volume = Math.max(0, video.volume - LOUDER);
		else if (event.key === 'PageDown') {
			go('next');
			showPart('top');
		} else if (event.key === 'PageUp') {
			go('previous');
			showPart('top');
		}
		else if (event.key === 'Delete') {
			if (!event.repeat) remove();
		} else if (event.key.toLowerCase() === 'm') video.muted = !video.muted;
		else if (event.key.toLowerCase() === 'i') {
			if (!event.repeat) toggleName();
		}
		else return;
		if (BAR_KEYS.includes(event.key.toLowerCase())) showPart('bar');
		event.preventDefault();
	}

	onMount(() => {
		video.volume = volume;
		video.muted = muted;
		canSetVolume().then((can) => (volumeWorks = can));
		videoPlace.read = () => ({ at: video.currentTime, paused: halted });
		waitIdle();
		window.addEventListener('keydown', onKey, true);
		document.addEventListener('fullscreenchange', onFullscreen);
		video.addEventListener('enterpictureinpicture', () => (floating = true));
		video.addEventListener('leavepictureinpicture', () => (floating = false));
		api.canDeletePhotos().then((can) => (canDelete = can));
		const stopSteps = onStep(() => {
			if (!galleryState().photo) close();
		});
		return () => {
			window.removeEventListener('keydown', onKey, true);
			stopSteps();
			for (const timer of [controlsTimer, noteTimer, givenTimer, idleTimer]) window.clearTimeout(timer);
			trash.clear();
			$videoPlaying = false;
			document.removeEventListener('fullscreenchange', onFullscreen);
			if (document.pictureInPictureElement === video) document.exitPictureInPicture().catch(() => {});
			// A photo that was chosen over it stays in full screen, and so does this one when it comes back
			if (!$chosenFound) {
				if (enteredFullscreen && document.fullscreenElement) document.exitFullscreen().catch(() => {});
				enteredFullscreen = false;
			}
			videoPlace.read = undefined;
			stop();
		};
	});

	// The gallery has a time like this of its own
	let idleTimer: number | undefined;
	function waitIdle() {
		window.clearTimeout(idleTimer);
		if (!$galleryOpen) idleTimer = window.setTimeout(() => ($videoPlaying ? waitIdle() : close()), IDLE_MS);
	}

	const keepFocus = (event: MouseEvent) => event.preventDefault();
</script>

{#snippet arrow(way: 'previous' | 'next', label: string, path: string, position: string)}
	<button
		type="button"
		data-shown
		class="group absolute top-1/2 grid size-24 -translate-y-1/2 cursor-pointer place-items-center {position}"
		aria-label={label}
		title={label}
		onmousedown={keepFocus}
		onclick={() => go(way)}
		transition:fade={{ duration: 150 }}
	>
		<span class="round small-on-phones size-14 group-hover:bg-frame-secondary/80"><Icon {path} size="2.2rem" ariaHidden /></span>
	</button>
{/snippet}

{#snippet volumeSlider()}
	<input
		type="range"
		id="video-volume"
		aria-label="Volume"
		min="0"
		max="1"
		step="any"
		value={silent ? 0 : loud}
		onpointerdown={() => (sliding = true)}
		onpointerup={onSlideEnd}
		onpointercancel={onSlideEnd}
		oninput={onLoudness}
	/>
{/snippet}

<svelte:window onpointermove={onPointer} onpointerdown={onPointer} onpointerup={onFinger} onpointercancel={onFinger} />

<div
	id="video-player"
	role="group"
	aria-label="Video"
	use:wheel
	onclickcapture={onTap}
	class="fixed inset-0 z-1100 text-frame-primary"
	class:cursor-none={!moving && !controls && !paused && !message}
	transition:fade={{ duration: 150 }}
>
	<video
		bind:this={video}
		class="absolute inset-0 size-full object-contain"
		playsinline
		preload="auto"
		aria-label={$viewedVideo?.name}
		onplaying={() => {
			paused = halted = false;
			$videoPlaying = true;
			blocked = false;
			if (touch) showControls();
		}}
		onpause={() => {
			paused = true;
			halted = !!video.getAttribute('src'); // not when it makes way for another one
			$videoPlaying = false;
		}}
		onvolumechange={onVolume}
		onerror={onError}
		onseeked={onSeeked}
		ontimeupdate={onTime}
		ondurationchange={onTime}
		onclick={onVideoClick}
		ondblclick={onVideoDoubleClick}
	></video>
	{#if message}
		<p id="video-problem" role="alert" class="absolute inset-x-24 top-1/2 -translate-y-1/2 text-center [@media(hover:none)_and_(pointer:coarse)]:text-lg">{message}</p>
	{/if}
	{#if shows('top')}
		<header transition:fade={{ duration: 150 }}>
			{#if canFloat && !touch && !message}
				<button
					type="button"
					id="float-video"
					data-shown
					class="round small-on-phones size-11"
					aria-label="Picture in picture"
					title="Picture in picture"
					aria-pressed={floating}
					onmousedown={keepFocus}
					onclick={toggleFloating}
				>
					<Icon path={mdiPictureInPictureBottomRight} size="1.5rem" ariaHidden />
				</button>
			{/if}
			<button
				type="button"
				id="show-video-name"
				data-shown
				class="round small-on-phones size-11"
				aria-label="File name"
				title="File name"
				aria-pressed={nameShown}
				onmousedown={keepFocus}
				onclick={toggleName}
			>
				<Icon path={mdiInformationVariant} size="1.5rem" ariaHidden />
			</button>
			{#if mark !== undefined}
				<button
					type="button"
					id="favorite-video"
					data-shown
					class="round small-on-phones relative size-11"
					aria-label={markLabel(mark, $configStore)}
					title={touch ? undefined : `${markLabel(mark, $configStore)}. ${HOLD_FOR_TYPES}`}
					onmousedown={keepFocus}
					use:holdButton={{ opens: true, onhold: () => chooseMark(), of: $viewedVideo?.id }}
					onclick={changeMark}
				>
					<Mark mark={flight ? flight.before : mark} size="1.5rem" given={given && !flight} arrived={!still} />
				</button>
			{/if}
			{#if canDelete}
				<button type="button" id="delete-video" class:catching={trash.open} data-shown class="round small-on-phones size-11" aria-label="Delete this video" title="Delete this video" onmousedown={keepFocus} onclick={remove}>
					<TrashCanIcon size="1.5rem" open={trash.open} />
				</button>
			{/if}
			<button type="button" id="close-video" data-shown class="round small-on-phones size-11" aria-label="Close the video" title="Close" onmousedown={keepFocus} onclick={close}>
				<Icon path={mdiClose} size="1.5rem" ariaHidden />
			</button>
		</header>
	{/if}
	{#if beside('next')}
		{#if shows('previous')}{@render arrow('previous', 'Previous video', mdiChevronLeft, 'left-0')}{/if}
		{#if shows('next')}{@render arrow('next', 'Next video', mdiChevronRight, 'right-0')}{/if}
	{/if}
	{#if !message && shows('play')}
		<button
			type="button"
			id="play-video"
			data-shown
			class="group absolute top-1/2 left-1/2 grid size-24 -translate-1/2 cursor-pointer place-items-center"
			aria-label={paused ? 'Play' : 'Pause'}
			onmousedown={keepFocus}
			onclick={togglePlay}
			transition:fade={{ duration: 150 }}
		>
			<span class="round small-on-phones size-14 group-hover:bg-frame-secondary/80"><Icon path={paused ? mdiPlay : mdiPause} size="2.2rem" ariaHidden /></span>
		</button>
	{/if}
	{#if !message && shows('bar')}
		<footer transition:fade={{ duration: 150 }}>
			<span class="time">{at < 0.5 ? '0:00' : lengthText(at)}</span>
			<input
				type="range"
				id="video-place"
				aria-label="Place in the video"
				min="0"
				max={length || 1}
				step="any"
				value={at}
				disabled={!length}
				onpointerdown={() => (sliding = true)}
				onpointerup={onSlideEnd}
				onpointercancel={onSlideEnd}
				oninput={onSlide}
			/>
			<span class="time">{length ? lengthText(length) : ''}</span>
			<div class="relative flex-none">
				<button
					type="button"
					id="video-sound"
					data-shown
					class="round small-on-phones size-11"
					aria-label="Sound"
					aria-pressed={!silent}
					aria-expanded={touch && volumeWorks ? volumeOpen : undefined}
					onmousedown={keepFocus}
					onclick={onSound}
				>
					<Icon path={silent ? mdiVolumeOff : mdiVolumeHigh} size="1.5rem" ariaHidden />
				</button>
				{#if touch && volumeOpen}
					<div class="upright" transition:fade={{ duration: 150 }}>{@render volumeSlider()}</div>
				{/if}
			</div>
			{#if !touch}{@render volumeSlider()}{/if}
			<button
				type="button"
				id="video-fullscreen"
				data-shown
				class="round small-on-phones size-11"
				aria-label="Full screen"
				aria-pressed={isFullscreen}
				onmousedown={keepFocus}
				onclick={toggleFullscreen}
			>
				<Icon path={isFullscreen ? mdiFullscreenExit : mdiFullscreen} size="1.5rem" ariaHidden />
			</button>
		</footer>
	{/if}
	{#if (nameShown || $namesHeld) && name}
		<!-- In the middle of the top, or on touch screens at the left of the "i", also while that is hidden. On a narrow screen it is below the buttons. -->
		<p
			id="video-name"
			class:large={!touch}
			role="status"
			style:--buttons={2 + (mark === undefined ? 0 : 1) + (canDelete ? 1 : 0) + (canFloat && !touch ? 1 : 0)}
			use:readable={{
				id: $viewedVideo?.id,
				picture: () => (floating ? undefined : video),
				beside: () => 0,
				light: () => (shows('top') ? (window.innerWidth > 960 ? 0.6 : 0.85) : 1) // behind the buttons, it is darker
			}}
			transition:fade={{ duration: 150 }}
		>
			{name}
		</p>
	{/if}
	{#if flight}
		{#key flight}
			<MarkFlight mark={flight.mark} button="favorite-video" onland={() => (flight = undefined)} />
		{/key}
	{/if}
	{#if note}
		<p id="video-note" role="status" class="pointer-events-none absolute top-20 left-1/2 w-max max-w-[90vw] -translate-x-1/2 rounded-lg bg-frame-panel px-4 py-2 text-center text-frame-panel-text">{note}</p>
	{/if}
</div>

<style>
	#video-player {
		touch-action: none; /* or sliding to an entry of the list would scroll */
	}
	#show-video-name[aria-pressed='true'] {
		background: var(--video-accent-color);
		color: var(--secondary-color);
	}
	/* Also in day mode, like the bars of the player itself */
	#video-player {
		background: #000;
		--primary-color: #fff;
		--secondary-color: #000;
		color: #fff;
	}
	header {
		position: absolute;
		inset: 0 0 auto;
		display: flex;
		align-items: center;
		justify-content: flex-end;
		gap: 0.75rem;
		padding: max(0.6rem, env(safe-area-inset-top, 0px)) 0.75rem 1.5rem;
		background: linear-gradient(rgb(0 0 0 / 65%), transparent);
		pointer-events: none;
	}
	header button {
		pointer-events: auto;
	}
	footer {
		position: absolute;
		inset: auto 0 0;
		display: flex;
		align-items: center;
		gap: 0.75rem;
		padding: 1.5rem 0.75rem max(0.6rem, env(safe-area-inset-bottom, 0px));
		background: linear-gradient(transparent, rgb(0 0 0 / 65%));
	}
	footer input {
		flex: 1;
		min-width: 0;
		height: 2.75rem;
		accent-color: #fff;
		cursor: pointer;
		touch-action: none;
	}
	footer #video-volume {
		flex: 0 1 6rem;
	}
	.upright {
		--length: min(10rem, 40vh);
		position: absolute;
		bottom: calc(100% + 0.5rem);
		left: 50%;
		width: 2.75rem;
		height: calc(var(--length) + 1.5rem);
		border-radius: 1.375rem;
		background: rgb(0 0 0 / 65%);
		box-shadow: inset 0 0 0 2px rgb(255 255 255 / 50%);
		translate: -50% 0;
	}
	/* Turned, because older browsers have no upright sliders */
	.upright #video-volume {
		position: absolute;
		top: 50%;
		left: 50%;
		width: var(--length);
		margin: 0;
		transform: translate(-50%, -50%) rotate(-90deg);
	}
	.time {
		font-size: 0.8rem;
		font-variant-numeric: tabular-nums;
	}
	#video-name {
		position: absolute;
		top: calc(max(0.6rem, env(safe-area-inset-top, 0px)) + 1.375rem);
		right: calc(var(--buttons) * 3.5rem + 0.75rem);
		max-width: calc(100vw - var(--buttons) * 3.5rem - 4.5rem);
		overflow: hidden;
		padding: 0.125rem 0.375rem;
		font-size: 0.733rem;
		text-overflow: ellipsis;
		white-space: nowrap;
		pointer-events: none;
		translate: 0 -50%;
	}
	@media (max-width: 40rem) {
		#video-name {
			top: calc(max(0.6rem, env(safe-area-inset-top, 0px)) + 4rem);
			right: 0.75rem;
			max-width: calc(100vw - 1.5rem);
		}
	}
	#video-name.large {
		right: auto;
		left: 50%;
		max-width: calc(100vw - 2 * (var(--buttons) * 3.5rem + 1.5rem));
		padding: 0.125rem 0.75rem;
		font-size: 1rem;
		translate: -50% -50%;
	}
	@media (max-width: 60rem) {
		#video-name.large {
			top: calc(max(0.6rem, env(safe-area-inset-top, 0px)) + 4.5rem);
			max-width: calc(100vw - 1.5rem);
		}
	}
	.round {
		display: grid;
		flex: none;
		place-items: center;
		border-radius: 50%;
		cursor: pointer;
		background: rgb(0 0 0 / 50%);
		box-shadow: inset 0 0 0 2px rgb(255 255 255 / 50%);
	}
	.round:hover {
		background: rgb(0 0 0 / 80%);
	}
</style>
