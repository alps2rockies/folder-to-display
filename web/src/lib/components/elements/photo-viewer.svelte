<script lang="ts">
	import * as api from '$lib/index';
	import { onMount, tick, untrack } from 'svelte';
	import { mdiChevronLeft, mdiChevronRight, mdiClose, mdiFilmstrip, mdiImageMove, mdiInformationVariant, mdiPause, mdiViewComfy } from '@mdi/js';
	import DeletedPhotos from './deleted-photos.svelte';
	import FilmStrip, { type Spot } from './film-strip.svelte';
	import FolderMark from './folder-mark.svelte';
	import PictureHeld from './picture-held.svelte';
	import FolderView from './folder-view.svelte';
	import Mark from './mark.svelte';
	import MarkFlight, { FLIGHT_MS } from './mark-flight.svelte';
	import TrashCanIcon from './trash-can.svelte';
	import DeleteQuestion from '$lib/components/gallery-page/delete-question.svelte';
	import { HOLD_FOR_TYPES, markLabel, nextMark, typeOfKey, type FavoriteType } from '$lib/constants/favorites';
	import PlayMenu from './play-menu.svelte';
	import Icon from './icon.svelte';
	import { cubicOut } from 'svelte/easing';
	import { fade } from 'svelte/transition';
	import { TrashCan } from '$lib/hooks/trashCan.svelte';
	import { holdButton, type Hold } from '$lib/hooks/holdButton';
	import { readable } from '$lib/hooks/readable';
	import { galleryState, onStep } from '$lib/hooks/galleryHistory';
	import { playPhotos } from '$lib/constants/icons';
	import { NEXT_TAP_DISTANCE, NEXT_TAP_MS, TWO_FINGERS_MOVE, TWO_FINGERS_MS } from '$lib/constants/taps';
	import { FolderGrid, pictureAt, type FolderPlace } from '$lib/constants/folder';
	import type { View } from '$lib/components/wall-page/wall-images';
	import { isNear, isNearTop } from '$lib/constants/near';
	import { pickPlay, PLAY_MS, playDelays, playedMove, playFrames, playTransitions, wander, WHOLE, type PlayKind } from '$lib/constants/play';
	import { DELETE_RED, isMouseWheel, mouseDetector, MAC_NOTCH, RED_MS, wheelClicks, WHEEL_CLOSES, WHEEL_PAUSE_MS, WHEEL_ROW_MS } from '$lib/constants/pinch';
	import { configStore } from '$lib/stores/config.store';
	import { authSecretStore, clientIdentifierStore, filmStripStore, playDelayStore, playKenBurnsStore, playTransitionStore } from '$lib/stores/persist.store';
	import { shieldPending } from '$lib/stores/shield.store';
	import { adminOpen, chosenFound, deleteProblem, deletingMany, fileWanted, folderQuestionOpen, folderViewOpen, galleryAmong, galleryOpen, markChanged, markChoice, menuButtonShown, namesHeld, playingPhotos, removedPhotos, rightHeldAt, searchOpen, stripLift, thirdTwoFingerTap, videoControls, videoPlace, videosLeaving, viewedPhoto, viewedVideo, wallOpen, wallPhotos, wheelTaken, type DeleteEntry, type Found, type HeldOn, type ViewedPhoto } from '$lib/stores/viewer.store';

	const LONG_PRESS_MS = 500;
	const TOP_STRIP = 3.5; // in rem, with the buttons of the slideshow and the wall
	const LONG_PRESS_MOVE = 10; // in pixels. More is not a press but a swipe.
	const GROW_MS = 300;
	const SWIPE_MIN = 50; // in pixels
	const FLICK_MS = 300; // a swipe that takes longer goes through the photos while the finger moves
	const STEPS = 24; // photos for a swipe across the whole screen
	const PRELOAD = 6;
	const MAX_ZOOM = 8;
	const CLOSING_PINCH = 0.7; // how much closer two fingers come to close a photo at its normal size
	const MIN_DISTANCE = 40; // of two fingers. Closer together, they would count for too much.
	const RETRY_MS = 5000; // while playing, when the next photo can't be loaded
	const SETTLE_MS = 300; // a photo that has just appeared can't be deleted yet
	const MESSAGE_MS = 6000;
	const CONTROLS_MS = 2000; // like the symbols of the slideshow
	const TOUCH_CONTROLS_MS = 3000; // after a tap
	const IDLE_MS = 30000; // without any input, the slideshow goes on
	const DOUBLE_CLICK_MS = 500;
	const DOUBLE_TAP_MS = 300; // from the end of one tap to the next one's
	const DOUBLE_TAP_DISTANCE = 40; // in pixels
	const DOUBLE_TAP_ZOOM = 2.5;
	const GLIDE_MS = 220;
	const SETTLE_SLOW_MS = 1000; // back to the whole photo after playing
	const PAGE_STEP = 100; // how far a touchpad scrolls for one photo, in pixels
	const PAGE_MS = 250; // and the shortest time between two of them
	const MOST_PAGES = 5; // clicks of the wheel that wait for their photo
	const MAX_BORDER = 40; // between photos, in pixels

	const isTouchDevice = window.matchMedia('(hover: none) and (pointer: coarse)').matches;
	let width = $state(window.innerWidth);
	let height = $state(window.innerHeight);

	// As large as fits, without cropping
	const box = $derived.by(() => {
		const ratio = preview?.ratio ?? $viewedPhoto?.ratio ?? 1;
		const w = Math.min(width, height * ratio);
		const h = w / ratio;
		return { left: (width - w) / 2, top: (height - h) / 2, width: w, height: h };
	});

	// In single view, a click doesn't open the photo, but the right button can be held on it
	const placeAt = (x: number, y: number, held = false) =>
		document
			.elementsFromPoint(x, y)
			.map((element) => element.closest<HTMLElement>(held ? '[data-photo], [data-single]' : '[data-photo]'))
			// Not one of the slideshow under the gallery
			.find((element) => element && (!$galleryOpen || element.closest('#gallery')));

	// Finds the photo at a point, also under the symbols. On a border it takes one beside it, because
	// the pause symbol is often right on one.
	function photoAt(x: number, y: number, held = false): ViewedPhoto | undefined {
		if ($wallOpen && !$galleryOpen) return wallPhotos.at?.(x, y, held);
		const d = MAX_BORDER / 2 + 1;
		const around = [[0, 0], [-d, 0], [d, 0], [0, -d], [0, d], [-d, -d]];
		const place = around.map(([dx, dy]) => placeAt(x + dx, y + dy, held)).find((element) => element);
		const image = place?.querySelector<HTMLImageElement>('img:not([alt=""])');
		if (!place || !image?.naturalWidth) return;
		const ratio = image.naturalWidth / image.naturalHeight;
		let from = place.getBoundingClientRect();
		const isCropped = held && getComputedStyle(image).objectFit === 'cover';
		if (!$configStore.imageFill && !$galleryOpen && !isCropped) {
			const w = Math.min(from.width, from.height * ratio);
			const h = w / ratio;
			from = new DOMRect(from.x + (from.width - w) / 2, from.y + (from.height - h) / 2, w, h);
		}
		const { left, top } = from;
		return {
			id: place.dataset.photo ?? place.dataset.single!,
			src: image.src,
			ratio,
			crop: getComputedStyle(image).objectPosition,
			from: { left, top, width: from.width, height: from.height }
		};
	}

	// A copy of a photo. Its version was asked for before the copy, so it can't be newer than what is seen.
	interface Copy {
		url: string;
		version: string;
		ratio: number;
		large?: boolean; // the largest one
	}

	let closable = false; // the press that opened the photo must not close it
	let shown: Copy | undefined = $state.raw(); // on screen now, or nothing while it is the one from the slideshow
	let shownAt = Infinity; // when the photo was really drawn
	let failed = false; // the photo from the slideshow can't be loaded again
	let busy = $state(false); // going to another photo, or deleting this one
	let around: Promise<api.PhotoAround> | undefined; // the photos beside the one on screen
	const loaded = new Map<string, Promise<Copy>>(); // the photos beside it, so that they show at once

	// While a finger goes through the photos. The one that was open stays the open one until the finger is lifted.
	interface Scrub {
		photo: ViewedPhoto;
		around?: api.PhotoAround;
		offset: number; // photos from the one that was open
		moved: boolean;
		copies: Map<string, Promise<Preview>>;
		stop: AbortController;
	}
	interface Preview {
		url: string;
		ratio: number;
	}
	let scrub: Scrub | undefined;
	let preview: Preview | undefined = $state.raw(); // a small copy, over the photo that is open
	let position = $state(''); // such as 37 of 412

	/** Which photos the arrows go through */
	const among = () => $chosenFound?.search || ($galleryOpen && ($searchOpen || $galleryAmong)) || 'filter';
	// Once the server has read the dates of the photos, others are beside this one
	const DATES_MS = 2000;
	let datesTimer: number | undefined;
	let datesAsked = $state(0);

	function lookAround(id: string) {
		const asked = api.getPhotoAround(id, among());
		window.clearTimeout(datesTimer);
		asked.then(
			({ unread }) => {
				if (!unread || $viewedPhoto?.id !== id) return;
				window.clearTimeout(datesTimer);
				datesTimer = window.setTimeout(() => datesAsked++, DATES_MS);
			},
			() => {}
		);
		return asked;
	}

	let mark: string | undefined = $state(); // the type of favorite that it is or empty for none, once it is known

	const changeMark = () => setMark((before) => nextMark(before, $configStore.favoriteTypes));

	/** For a key: it gives the photo this type, or takes it away again */
	function toggleMark({ id, name }: FavoriteType) {
		if (!$configStore.favoriteTypes?.includes(id)) return say(`${name} isn't in use. Turn it on at the admin page.`);
		setMark((before) => (before === id ? '' : id));
	}

	async function setMark(choose: (before: string) => string) {
		const photo = $viewedPhoto;
		if (photo && mark === undefined) await around?.catch(() => {}); // the photo has just appeared
		if (!photo || $viewedPhoto !== photo || mark === undefined || invisible) return;
		const before = mark;
		const now = (mark = choose(before));
		flashMark(now, before);
		try {
			await api.markFavorites([], [photo.id], now);
			$markChanged = { photo: photo.id, mark: now };
		} catch (err) {
			if ($viewedPhoto !== photo || mark !== now) return;
			mark = before;
			endFlash();
			say((err as Error).message);
		}
	}

	// It shows for a moment when a key has changed it, and is in its color after it was given
	let flash: 'on' | 'off' | undefined = $state();
	let flashTimer: number | undefined;
	// Before that, it forms in the middle of the screen and flies into its button, which shows the old one until then
	let flight: { mark: string; before: string } | undefined = $state.raw();

	function flashMark(now: string, before: string) {
		flash = now ? 'on' : 'off';
		flight = now && !still ? { mark: now, before: flight?.before ?? before } : undefined;
		window.clearTimeout(flashTimer);
		flashTimer = window.setTimeout(endFlash, RED_MS + (flight ? FLIGHT_MS : 0));
	}

	function endFlash() {
		flash = flight = undefined;
	}

	// Another filter or order also changes which photos are beside this one
	const filterNow = $derived(`${$configStore.favoriteFilter} ${$configStore.favoriteTypes} ${$configStore.folderOrder} ${datesAsked} ${$configStore.photoSources}`);
	let filterBefore = '';
	$effect(() => {
		const changed = filterBefore && filterBefore !== filterNow;
		filterBefore = filterNow;
		const photo = $viewedPhoto;
		if (!changed || !photo) return;
		untrack(() => {
			const asked = (around = lookAround(photo.id));
			asked.then(
				(names) => {
					if ($viewedPhoto !== photo || around !== asked) return;
					({ mark } = names);
					others = !!names.next;
					spot = { id: photo.id, position: names.position, count: names.count };
				},
				() => {}
			);
		});
	});

	let canDelete = $state(false);
	let folderId = ''; // empty at the top of a source, which can't be deleted
	let message = $state('');
	let messageTimer: number | undefined;

	function open(photo: ViewedPhoto) {
		if (photo.video) return void ($viewedVideo = { id: photo.id, name: '' });
		pages = 0;
		endFlash();
		closable = false;
		hidden = false;
		shown = undefined;
		preview = undefined;
		failed = false;
		trash.clear();
		growFrom = chosenAt = undefined;
		busy = canDelete = controls = others = tabbed = onControl = false;
		folder = parent = folderId = '';
		spot = undefined;
		openedAt = performance.now();
		onInput();
		message = '';
		$viewedPhoto = photo;
		appeared();
		if (isTouchDevice) showControls();
		mark = undefined;
		around = lookAround(photo.id);
		around.then(
			({ next, ...names }) => {
				if ($viewedPhoto !== photo) return;
				({ mark } = names);
				others = !!next;
				({ folder, parent, folderId } = names);
				spot = { id: photo.id, position: names.position, count: names.count };
			},
			() => {}
		);
		loadLarge(photo);
		api.canDeletePhotos().then((can) => {
			if ($viewedPhoto) canDelete = can;
		});
	}

	// A photo or video that was chosen by its name opens over what is on screen. A photo grows from the middle.
	$effect(() => {
		const wanted = $fileWanted;
		if (wanted) untrack(() => openFound(wanted));
	});

	async function openFound(wanted: { found: Found; search: string }) {
		const { found, search } = wanted;
		const { id, name } = found;
		if (found.video) {
			$fileWanted = undefined;
			return takeOver(search, () => ($viewedVideo = { id, name }));
		}
		const overGallery = $galleryOpen;
		try {
			const { url, ratio } = await loadCopy(id, '&size=800');
			// Another one was chosen, or the gallery was opened or closed meanwhile
			if ($fileWanted !== wanted || $galleryOpen !== overGallery) return URL.revokeObjectURL(url);
			const [w, h] = [window.innerWidth / 3, window.innerHeight / 3];
			takeOver(search, () => {
				open({ id, src: url, ratio, from: { left: w, top: h, width: w, height: h } });
				wantedCopy = url;
			});
		} catch (err) {
			if ($fileWanted === wanted) $deleteProblem = (err as Error).message;
		} finally {
			if ($fileWanted === wanted) $fileWanted = undefined;
		}
	}

	/** Closing it goes back to where the first one was chosen, also after several searches */
	function takeOver(search: string, show: () => void) {
		$chosenFound = { search, back: $chosenFound?.back ?? wayBack() };
		if ($viewedPhoto) close();
		$viewedVideo = undefined;
		show();
	}

	let kept: Copy | undefined; // of the photo that comes back

	function wayBack() {
		if ($viewedVideo) {
			const video = { ...$viewedVideo, ...videoPlace.read?.() };
			return () => {
				if (!$videosLeaving.has(video.id)) $viewedVideo = video;
			};
		}
		const photo = $viewedPhoto;
		if (!photo) return () => {};
		const playing = $playingPhotos;
		const from = { ...box }; // it is there at once
		const copy = (kept = shown);
		return () => {
			if ($removedPhotos.has(photo.id)) return;
			kept = undefined;
			open({ ...photo, src: copy?.url ?? photo.src, from });
			if (copy) show(copy);
			$playingPhotos = playing;
		};
	}

	$effect(() => {
		if ($chosenFound || !kept) return;
		URL.revokeObjectURL(kept.url); // it didn't come back
		kept = undefined;
	});
	let wantedCopy = ''; // is freed when the photo closes

	function close() {
		closeFolder();
		chosenAt = undefined;
		const copy = wantedCopy;
		wantedCopy = '';
		if (copy) window.setTimeout(() => URL.revokeObjectURL(copy), 1000); // it still fades out
		$playingPhotos = playMenu = false;
		trash.clear();
		stopPassing();
		window.clearTimeout(holdTimer);
		window.clearTimeout(fingerTimer);
		window.clearTimeout(tapTimer);
		lastTap = undefined;
		stopScrub();
		$viewedPhoto = undefined;
		original?.abort();
		original = undefined;
		window.clearTimeout(idleTimer);
		const urls = [Promise.resolve(shown), ...loaded.values()];
		const stays = kept;
		loaded.clear();
		// The photo still fades out
		for (const copy of urls) copy.then((x) => x && x !== stays && window.setTimeout(() => URL.revokeObjectURL(x.url), 1000), () => {});
	}

	// A right click closes it from outside
	$effect(() => {
		if (!$viewedPhoto) untrack(close);
	});

	const request = (id: string, size = '', original?: AbortSignal, signal = original) => {
		const url = api.getAssetStreamUrl(id, $clientIdentifierStore);
		return fetch(original ? url.replace(/\/Asset(?=\?|$)/, '/Original') : url + size, {
			headers: { Authorization: 'Bearer ' + $authSecretStore },
			signal
		});
	};

	/** With a signal, it is the original file. */
	async function loadCopy(id: string, size = '', signal?: AbortSignal): Promise<Copy> {
		const { version } = await api.getPhotoAround(id);
		const res = await request(id, size, signal);
		if (!res.ok) throw new Error(`Photo ${id}: status ${res.status}`);
		return { version, ...(await decoded(await res.blob())) };
	}

	async function decoded(blob: Blob) {
		const url = URL.createObjectURL(blob);
		try {
			const image = new Image();
			image.src = url;
			await image.decode();
			return { url, ratio: image.naturalWidth / image.naturalHeight };
		} catch (err) {
			URL.revokeObjectURL(url);
			throw err;
		}
	}

	// Without a size, it is the largest copy
	async function loadLarge(photo: ViewedPhoto) {
		try {
			const copy = await loadCopy(photo.id);
			if ($viewedPhoto !== photo || originalShown === photo) return URL.revokeObjectURL(copy.url);
			show(copy);
		} catch (err) {
			console.warn('Showing the small copy:', err);
			if ($viewedPhoto === photo) failed = true;
		}
	}

	// The resized copy gets soft when it is zoomed, so the first zoom loads the file itself
	let original: AbortController | undefined; // set once it was asked for
	let originalShown: ViewedPhoto | undefined;

	async function loadOriginal() {
		const photo = $viewedPhoto;
		if (!photo || original) return;
		const { signal } = (original = new AbortController());
		try {
			const copy = await loadCopy(photo.id, '', signal);
			// Not if the browser doesn't turn it upright like the server does
			const fits = Math.abs(copy.ratio / photo.ratio - 1) < 0.02;
			if (signal.aborted || $viewedPhoto !== photo || !fits) return URL.revokeObjectURL(copy.url);
			originalShown = photo;
			show(copy);
		} catch (err) {
			if (!signal.aborted) console.warn('Zooming into the resized copy:', err);
		}
	}

	function show(copy: Copy) {
		const old = shown?.url;
		shown = copy;
		if (old) window.setTimeout(() => URL.revokeObjectURL(old), 1000);
	}

	function appeared() {
		const photo = $viewedPhoto;
		shownAt = Infinity;
		resetZoom();
		requestAnimationFrame(() =>
			requestAnimationFrame(() => {
				if ($viewedPhoto === photo) shownAt = performance.now();
			})
		);
	}

	function loadBeside(id: string) {
		if (!loaded.has(id)) {
			// While playing, nothing should get sharper only after it has appeared
			const large = $playingPhotos;
			const copy = loadCopy(id, large ? '' : '&size=800').then((x) => ({ ...x, large }));
			copy.catch(() => {});
			loaded.set(id, copy);
		}
		return loaded.get(id)!;
	}

	function forget(id: string) {
		loaded.get(id)?.then(({ url }) => URL.revokeObjectURL(url), () => {});
		loaded.delete(id);
	}

	function keepOnly(ids: string[]) {
		for (const id of loaded.keys()) {
			if (!ids.includes(id)) forget(id);
		}
	}

	/** Goes to a photo of the same folder, and past those that can't be shown. Returns whether there was one. */
	async function goTo(id: string, way: 'next' | 'previous', plays = false) {
		const from = $viewedPhoto;
		const still = () => $viewedPhoto === from && !invisible;
		for (let tries = 0; id && id !== from?.id && tries < 20; tries++) {
			try {
				const copy = await loadBeside(id);
				if (!still()) return true;
				const image = new Image();
				image.src = copy.url;
				await image.decode();
				if (!still()) return true;
				loaded.delete(id);
				endFlash();
				const photo = { ...from!, id, src: copy.url, ratio: image.naturalWidth / image.naturalHeight };
				stopPassing();
				if (plays) pass();
				$viewedPhoto = photo;
				show(copy);
				appeared();
				if (copy.large) failed = false;
				else loadLarge(photo);
				mark = undefined;
				around = lookAround(id);
				around.then(
					({ next, previous, ...names }) => {
						if ($viewedPhoto !== photo) return;
						({ mark } = names);
						others = !!next;
						({ folder, parent, folderId } = names);
						spot = { id, position: names.position, count: names.count };
						keepOnly([next, previous]);
						if (next) loadBeside(next);
						if (previous) loadBeside(previous);
					},
					() => {}
				);
				return true;
			} catch (err) {
				console.warn(err);
				loaded.delete(id);
				const after = await lookAround(id).catch(() => undefined);
				if (!still()) return true;
				id = after?.[way] ?? '';
			}
		}
		return false;
	}

	async function go(way: 'next' | 'previous', plays = false) {
		if (busy || invisible || !around) return;
		busy = true;
		const photo = $viewedPhoto;
		try {
			const id = (await around)[way];
			if ($viewedPhoto === photo && id && !(await goTo(id, way, plays))) say('No other photo in this folder can be shown.');
		} catch (err) {
			if ($viewedPhoto) say((err as Error).message);
		} finally {
			busy = false;
		}
	}

	// The play button goes through the same photos as the arrows. Holding it opens a menu, which it waits for.
	let playMenu = $state(false);
	let asking: { title: string; plan?: api.DeletePlan; problem?: string } | undefined = $state.raw(); // whether to delete its folder
	const questionOpen = $derived(!!asking || $folderQuestionOpen || !!$markChoice);
	const playDelay = $derived(playDelays.find((x) => x === Number($playDelayStore)) ?? 2);
	const playTransition = $derived(playTransitions.find(([id]) => id === $playTransitionStore)?.[0] ?? 'fade');
	let holdTimer: number | undefined;
	let menuHeld = false; // this press has opened the menu, so its end is not a click

	function togglePlay() {
		if (menuHeld || justOpened()) return;
		playMenu = false;
		if (pointer) hideWhenStill();
		if ($playingPhotos) return ($playingPhotos = false);
		if (zoom > 1) glideTo(1, { x: width / 2, y: height / 2 });
		$playingPhotos = true;
		const photo = $viewedPhoto;
		around?.then(
			({ next }) => {
				if (!next || $viewedPhoto !== photo || busy) return;
				forget(next); // a small copy
				loadBeside(next);
			},
			() => {}
		);
	}

	function holdPlay(event: PointerEvent) {
		window.clearTimeout(holdTimer);
		menuHeld = false;
		if (event.button || !event.isPrimary) return;
		holdTimer = window.setTimeout(() => {
			if (gestured || invisible || !$viewedPhoto) return;
			menuHeld = playMenu = true;
		}, LONG_PRESS_MS);
	}

	// Each photo stays for the whole delay, also one that the arrows went to
	$effect(() => {
		const photo = $viewedPhoto;
		const delay = 1000 * playDelay;
		if (!photo || !$playingPhotos || playMenu || questionOpen) return;
		let timer = 0;
		let over = false;
		const later = (ms: number) => {
			if (!over) timer = window.setTimeout(next, ms);
		};
		async function next() {
			if (busy || invisible || fingers.size || document.hidden) return later(delay);
			try {
				const { next: id } = await around!;
				if (!id) return void ($playingPhotos = false);
				await loadBeside(id).catch(() => {}); // goes past it then
			} catch {
				if (over) return;
				around = lookAround(photo!.id); // the server may be back
				return later(Math.max(delay, RETRY_MS));
			}
			if (over) return;
			if (busy || invisible || fingers.size) return later(delay);
			await go('next', true);
			later(Math.max(delay, RETRY_MS)); // only if it is still the same photo
		}
		untrack(() => later(delay + (passing ? PLAY_MS : 0)));
		return () => {
			over = true;
			window.clearTimeout(timer);
		};
	});

	// The photo that leaves while the next one appears
	let passing: { src: string; style: string } | undefined = $state.raw();
	let picture: HTMLImageElement | undefined = $state();
	let leaving: HTMLImageElement | undefined = $state();
	let moves: Animation[] = [];
	let lastKind: PlayKind | undefined;

	function stopPassing() {
		for (const move of moves) move.cancel();
		moves = [];
		passing = undefined;
	}

	// Ken Burns: the photo on screen moves slowly, also when it doesn't play. It uses the CSS properties scale
	// and translate, so that zooming by hand and the transitions, which use transform, are not affected.
	let handled = $state(false); // by two fingers, or one that goes through the photos
	const kenBurns = $derived($playKenBurnsStore === 'on');
	const drifts = $derived.by(() => !wholeFolder && kenBurns && !still && zoom === 1 && !handled);
	const plays = $derived($playingPhotos && !playMenu && !questionOpen);
	let drift: Animation | undefined;
	let drifting: 'once' | 'always' | undefined; // one move, or around without an end
	let driftPhoto: ViewedPhoto | undefined;
	let grows = false; // the last one that was played became larger

	$effect(() => {
		const [photo, image, on, playing] = [$viewedPhoto, picture, drifts, plays];
		untrack(() => {
			if (!photo || !image) return void (driftPhoto = undefined); // it still moves while it fades out
			if (photo !== driftPhoto) {
				const opened = !driftPhoto;
				driftPhoto = photo;
				drift?.cancel();
				drift = drifting = undefined;
				if (on && playing && !opened) driftOnce(image);
				else if (on) driftAlways(image, opened ? GROW_MS : 0);
			} else if (!on) settle(image, GLIDE_MS);
			else if (!drifting || (drifting === 'once' && !playing)) settle(image, SETTLE_SLOW_MS, () => driftAlways(image));
		});
	});

	/** For one photo while playing, until the next one has replaced it */
	function driftOnce(image: HTMLElement) {
		const duration = 1000 * playDelay + 2 * PLAY_MS;
		const way = playedMove(duration);
		grows = !grows;
		drift = image.animate(grows ? way : way.reverse(), { duration, fill: 'both' });
		drifting = 'once';
	}

	function driftAlways(image: HTMLElement, delay = 0) {
		const { frames, duration } = wander();
		drift = image.animate(frames, { duration, delay, iterations: Infinity });
		drifting = 'always';
	}

	/** Goes back to the whole photo */
	function settle(image: HTMLElement, duration: number, then?: () => void) {
		const old = drift;
		drift = drifting = undefined;
		if (!old) return then?.();
		const { scale, translate } = getComputedStyle(image);
		old.cancel();
		const back = (drift = image.animate([{ scale, translate }, WHOLE], { duration, easing: 'ease-in-out' }));
		back.onfinish = () => {
			if (drift !== back) return;
			drift = undefined;
			then?.();
		};
	}

	/** How the photo has moved by now, in pixels */
	function drifted() {
		if (!drift || !picture) return { scale: 1, x: 0, y: 0 };
		const { scale, translate } = getComputedStyle(picture);
		const [x = 0, y = 0] = translate.split(' ').map((value, i) => {
			const number = parseFloat(value) || 0;
			return value.endsWith('%') ? (number * (i ? box.height : box.width)) / 100 : number;
		});
		return { scale: parseFloat(scale) || 1, x, y };
	}

	/** Where a point of the moving photo is once it has settled */
	function settled(at: Point): Point {
		const { scale, x, y } = drifted();
		return { x: width / 2 + (at.x - width / 2 - x) / scale, y: height / 2 + (at.y - height / 2 - y) / scale };
	}

	/** Call it just before the photo changes */
	async function pass() {
		const leavingDrift = drift;
		const driftedFor = drift?.currentTime;
		const { left, top, width: w, height: h } = box;
		const photo = {
			src: shown?.url ?? $viewedPhoto!.src,
			style: `left: ${left}px; top: ${top}px; width: ${w}px; height: ${h}px`
		};
		passing = photo;
		await tick();
		if (passing !== photo || !picture || !leaving) return;
		lastKind = pickPlay(playTransition, lastKind);
		const frames = playFrames(still ? 'fade' : lastKind);
		const options: KeyframeAnimationOptions = { duration: PLAY_MS, fill: 'both' };
		moves = [leaving.animate(frames.old, options), picture.animate(frames.new, options)];
		moves[1].onfinish = stopPassing;
		// It goes on moving while it leaves
		const effect = leavingDrift?.effect as KeyframeEffect | undefined;
		if (effect) {
			const same = leaving.animate(effect.getKeyframes() as Keyframe[], effect.getTiming() as KeyframeAnimationOptions);
			moves.push(same);
			same.currentTime = driftedFor ?? 0;
		}
	}

	// The wheel goes one photo for each click, also when it turns faster than they load
	let pages = 0;
	let paging = false;
	let scrolled = 0;
	let pagedAt = -Infinity;

	async function turnPages(count: number) {
		if (pages * count < 0) pages = 0;
		pages = Math.max(-MOST_PAGES, Math.min(MOST_PAGES, pages + count));
		if (paging) return;
		paging = true;
		while (pages && $viewedPhoto && !busy) {
			const way = Math.sign(pages);
			pages -= way;
			await go(way > 0 ? 'next' : 'previous');
		}
		pages = 0;
		paging = false;
	}

	function scrollPages(event: WheelEvent) {
		if (isMouseWheel(event)) return turnPages(wheelClicks(event));
		const now = performance.now();
		if (now - pagedAt < PAGE_MS) return;
		if (scrolled * event.deltaY < 0) scrolled = 0;
		scrolled += event.deltaY;
		if (Math.abs(scrolled) < PAGE_STEP) return;
		turnPages(Math.sign(scrolled));
		scrolled = 0;
		pagedAt = now;
	}

	function startScrub() {
		const photo = $viewedPhoto;
		if (!photo || !around || busy || invisible) return;
		busy = handled = true;
		const current: Scrub = { photo, offset: 0, moved: false, copies: new Map(), stop: new AbortController() };
		scrub = current;
		around.then(
			(data) => {
				if (scrub !== current) return;
				current.around = data;
				controls = false;
				scrubTo(0);
			},
			() => {
				if (scrub === current) endScrub();
			}
		);
	}

	// A small folder starts over after its last photo. In a large one, the server gives only the nearest ones.
	function idAt({ photo, around }: Scrub, offset: number) {
		const { before, after, count } = around!;
		if (after.length < count - 1) return offset < 0 ? before[-offset - 1] : offset ? after[offset - 1] : photo.id;
		const at = ((offset % count) + count) % count;
		return at ? after[at - 1] : photo.id;
	}

	function loadPreview({ copies, stop }: Scrub, id: string) {
		if (!copies.has(id)) {
			const copy = (async () => {
				const res = await request(id, '&size=400', undefined, stop.signal);
				if (!res.ok) throw new Error(`Photo ${id}: status ${res.status}`);
				return decoded(await res.blob());
			})();
			copy.catch(() => {});
			copies.set(id, copy);
		}
		return copies.get(id)!;
	}

	function scrubTo(wanted: number) {
		const current = scrub;
		if (!current?.around) return;
		const { count, after, position: first } = current.around;
		const most = after.length < count - 1 ? after.length : Infinity;
		const offset = Math.max(-most, Math.min(most, wanted));
		const way = Math.sign(offset - current.offset);
		if (!way && position) return;
		current.offset = offset;
		if (offset) current.moved = true;
		position = `${((((first - 1 + offset) % count) + count) % count) + 1} of ${count}`;
		const id = idAt(current, offset);
		if (id === current.photo.id) preview = undefined;
		else
			loadPreview(current, id).then(
				(copy) => {
					if (scrub === current && idAt(current, current.offset) === id) preview = copy;
				},
				() => {}
			);
		for (let i = 1; i <= PRELOAD; i++) {
			for (const next of way ? [offset + way * i] : [offset + i, offset - i]) {
				if (Math.abs(next) > most) continue;
				const nextId = idAt(current, next);
				if (nextId !== current.photo.id) loadPreview(current, nextId);
			}
		}
	}

	/** Forgets it. The small copy stays on screen until there is a better one. */
	function stopScrub() {
		const current = scrub;
		scrub = undefined;
		position = '';
		if (!current) return;
		busy = false;
		current.stop.abort();
		for (const copy of current.copies.values()) {
			copy.then(({ url }) => window.setTimeout(() => URL.revokeObjectURL(url), url === preview?.url ? IDLE_MS : 0), () => {});
		}
	}

	/** Stays at the photo that the finger has reached */
	async function endScrub() {
		const current = scrub;
		stopScrub();
		if (!current) return;
		const id = current.around && idAt(current, current.offset);
		if (!id || id === current.photo.id || $viewedPhoto !== current.photo || invisible) {
			preview = undefined;
			return;
		}
		busy = true;
		try {
			if (!(await goTo(id, current.offset < 0 ? 'previous' : 'next'))) say('No other photo in this folder can be shown.');
		} finally {
			busy = false;
			preview = undefined;
		}
	}

	// Only the photo that is on screen, and never one that has just appeared
	const isDeletable = () => canDelete && !busy && !invisible && !passing && performance.now() - shownAt > SETTLE_MS;

	function deleteKey() {
		if (canDelete) return remove();
		around?.then(({ destructive }) => {
			if (destructive && $viewedPhoto) say('To delete photos, sign in at the admin page in this browser.');
		}, () => {});
	}

	// It crumples and flies into the trash can on its own, so that nothing has to wait for it
	const trash = new TrashCan('delete-photo');
	let gone: ViewedPhoto | undefined = $state.raw(); // hidden, because it is deleted or makes way for another one
	const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

	function flyAway(photo: ViewedPhoto) {
		const moved = drifted();
		const scale = moved.scale * zoom;
		const [w, h] = [box.width * scale, box.height * scale];
		const x = width / 2 + moved.x + moved.scale * place.x;
		const y = height / 2 + moved.y + moved.scale * place.y;
		const flight = trash.toss(picture, { left: x - w / 2, top: y - h / 2, width: w, height: h });
		gone = photo;
		return flight;
	}

	async function remove() {
		const photo = $viewedPhoto;
		if (!photo || !isDeletable()) return;
		if (!shown) return say(failed ? "This photo can't be loaded, so it can't be deleted." : 'One moment, the photo is still loading.');
		busy = true;
		message = '';
		endFlash();
		const { end, landed } = flyAway(photo);
		try {
			const next = (await around!.catch(() => undefined))?.next ?? '';
			if ($viewedPhoto !== photo || invisible) return;
			const { id, count } = await api.deletePhoto(photo.id, shown.version);
			removed = photo;
			deletedPhotos?.deleted(id, photo.id, count);
			if (!next) await landed; // because an empty folder closes, and this view with it
			$removedPhotos = new Set([...$removedPhotos, photo.id]);
			if ($viewedPhoto !== photo) return;
			// It is gone, so it must not stay on screen without another one
			if (!(await goTo(next, 'next'))) close();
			else if ($viewedPhoto === photo) close();
		} catch (err) {
			end();
			if ($viewedPhoto) say((err as Error).message);
		} finally {
			busy = false;
			gone = undefined;
		}
	}

	// The folder view: the photo gets smaller until it is in its place among all photos that the arrows go through
	const FOLDER_PART = 5000; // ids in one answer
	const SHARPEST = 2; // pixels of the screen in one of the page. More would only be slower.
	let folderView: FolderView | undefined = $state();
	let wholeFolder: { grid: FolderGrid; start: View; photo: ViewedPhoto; title: string } | undefined = $state.raw();
	let growFrom: ViewedPhoto['from'] | undefined; // where the photo comes from after it, and goes to before it
	let chosenAt: FolderPlace | undefined; // the photo was chosen there, so a click on it goes back to this place
	let choosing = false; // a photo there, whose copy is loading

	function closeFolder() {
		wholeFolder = undefined;
		choosing = false;
		$folderViewOpen = false;
	}

	async function openFolder() {
		const photo = $viewedPhoto;
		if (!photo || busy || invisible || questionOpen || wholeFolder) return;
		busy = true;
		$playingPhotos = playMenu = false;
		try {
			const ids: string[] = [];
			let order = '';
			for (let count = 1; ids.length < count; ) {
				const part = await api.getPhotoList(photo.id, among(), ids.length, FOLDER_PART);
				if (!part.ids.length) break;
				if (order && part.order !== order) {
					// The dates became known meanwhile
					ids.length = 0;
					order = '';
					continue;
				}
				({ order } = part);
				ids.push(...part.ids);
				({ count } = part);
			}
			if ($viewedPhoto !== photo || invisible) return;
			if (!ids.includes(photo.id)) return say("This photo isn't there anymore.");
			const settings = $state.snapshot($configStore);
			const density = Math.min(SHARPEST, window.devicePixelRatio || 1);
			const start: View = { x: 0, y: 0, size: 1, width, height, density };
			const grid = new FolderGrid(ids, settings, start);
			if (chosenAt) grid.reopen(start, settings, photo.id, chosenAt);
			else grid.open(start, settings, photo.id);
			const { column, row } = grid.placeOf(photo.id);
			growFrom = pictureAt(start, { ...settings, keepTop: false }, column, row, photo.ratio);
			if (zoom > 1) glideTo(1, { x: width / 2, y: height / 2 });
			message = '';
			endFlash();
			const count = `${ids.length.toLocaleString()} photos`;
			wholeFolder = { grid, start, photo, title: folder && $galleryAmong !== 'all' && !$searchOpen && !$chosenFound?.search ? `${folder}, ${count}` : count };
			$folderViewOpen = true;
		} catch (err) {
			if ($viewedPhoto === photo) say((err as Error).message);
		} finally {
			busy = false;
		}
	}

	/** Back to the photo that was open */
	function leaveFolder(from: ViewedPhoto['from'], place = chosenAt) {
		chosenAt = place;
		growFrom = from;
		openedAt = performance.now();
		closable = false;
		closeFolder();
		appeared();
		if (isTouchDevice) showControls();
	}

	async function pickInFolder({ id, src, ratio, from }: Pick<ViewedPhoto, 'id' | 'from'> & Partial<ViewedPhoto>, place: FolderPlace) {
		const before = wholeFolder;
		if (!before || choosing) return;
		let copy = '';
		if (!src || !ratio) {
			choosing = true;
			try {
				const loadedCopy = await loadCopy(id, '&size=800');
				if (wholeFolder !== before) return URL.revokeObjectURL(loadedCopy.url);
				({ url: copy, ratio } = loadedCopy);
				src = copy;
			} catch (err) {
				if (wholeFolder === before) say((err as Error).message);
				return;
			} finally {
				choosing = false;
			}
		}
		// Nothing of the photo before is needed anymore
		const old = shown;
		if (old && old !== kept) URL.revokeObjectURL(old.url);
		if (wantedCopy) URL.revokeObjectURL(wantedCopy);
		for (const other of [...loaded.keys()]) forget(other);
		original?.abort();
		original = undefined;
		closeFolder();
		open({ id, src, ratio, from });
		chosenAt = place;
		wantedCopy = copy;
	}

	// Holding the trash can down is for the folder of the photo
	$effect(() => {
		if (!$viewedPhoto || invisible) {
			asking = undefined;
			untrack(closeFolder);
		}
	});

	/** The press that has opened a question may end outside of this view */
	function endPress() {
		fingers.clear();
		swipe = twoFingers = undefined;
		dragging = onControl = false;
		endScrub();
	}

	async function askFolder() {
		const photo = $viewedPhoto;
		if (!photo || busy || invisible || questionOpen) return;
		endPress();
		try {
			const { folder: name, parent: above, folderId } = await api.getPhotoAround(photo.id);
			if ($viewedPhoto !== photo || busy || invisible || asking) return;
			if (!folderId) return say("A whole photo source can't be deleted");
			const title = `Delete the folder “${above ? `${above} / ` : ''}${name}”?`;
			const question = (asking = { title });
			try {
				const plan = await api.planDelete([folderId], []);
				if (asking === question) asking = { title, plan };
			} catch (err) {
				if (asking === question) asking = { title, problem: (err as Error).message };
			}
		} catch (err) {
			if ($viewedPhoto === photo) say((err as Error).message);
		}
	}

	// Holding the symbol for favorites opens the list of types, and so does holding the right button anywhere
	function chooseMark(at = document.getElementById('favorite-photo')?.getBoundingClientRect(), heldOn: HeldOn = 'symbol') {
		const photo = $viewedPhoto;
		if (!photo || !at || mark === undefined || busy || invisible || questionOpen) return;
		// Other photos are there too, and it would be for the open one
		if (heldOn !== 'symbol' && (wholeFolder || document.elementFromPoint(at.x, at.y)?.closest('#film-strip'))) return;
		const ofFolder = folderId ? () => void askFolder() : undefined;
		const byFinger = heldOn === 'finger';
		const deletes: DeleteEntry[] = [{ text: 'Delete photo', action: () => void remove(), onhold: byFinger ? ofFolder : undefined }];
		if (ofFolder && !byFinger) deletes.push({ text: 'Delete folder', action: ofFolder });
		endPress();
		$markChoice = {
			at,
			heldOn,
			mark,
			photo: photo.id,
			video: false,
			onchoose: (type) => setMark(() => type),
			deletes: canDelete && heldOn !== 'symbol' ? deletes : []
		};
	}

	// So does a finger that stays still on the photo. The buttons have their own, such as the menu of the play button.
	const FINGER = 20; // in pixels, around its middle
	let fingerTimer: number | undefined;

	function holdPhoto(event: PointerEvent) {
		window.clearTimeout(fingerTimer);
		if (event.pointerType !== 'touch' || !event.isPrimary || gestured || (event.target as Element).closest('button, a, [data-control], #film-strip')) return;
		const { clientX: x, clientY: y } = event;
		const photo = $viewedPhoto;
		const open = () => {
			if (gestured || fingers.size !== 1 || $viewedPhoto !== photo) return;
			if (mark === undefined) return void (fingerTimer = window.setTimeout(open, 100)); // the server hasn't told yet
			chooseMark(new DOMRect(x - FINGER, y - FINGER, 2 * FINGER, 2 * FINGER), 'finger');
			if ($markChoice) gestured = true; // so that letting go is not a tap
		};
		fingerTimer = window.setTimeout(open, LONG_PRESS_MS);
	}

	$effect(() => {
		const at = $rightHeldAt;
		if (at) untrack(() => chooseMark(at, 'picture'));
	});

	async function deleteFolder(plan: string) {
		const question = asking;
		const photo = $viewedPhoto;
		try {
			$deletingMany = await api.deleteMany(plan);
			if ($viewedPhoto === photo) close();
		} catch (err) {
			if (asking === question && question) asking = { ...question, problem: (err as Error).message };
		}
	}

	let deletedPhotos: DeletedPhotos | undefined = $state();
	let removed: ViewedPhoto | undefined; // the last one

	/** Shows a photo again that was put back, also if the large view was closed meanwhile */
	async function showAgain(id: string) {
		if (wholeFolder) folderView?.leave();
		while (busy) await new Promise((resolve) => window.setTimeout(resolve, 50));
		trash.clear();
		loaded.delete(id);
		if ($viewedPhoto) {
			busy = true;
			gone = $viewedPhoto; // so that the other one fades in
			try {
				await goTo(id, 'next');
			} finally {
				busy = false;
				gone = undefined;
			}
		} else if (removed?.id === id) {
			const copy = await loadBeside(id).catch(() => undefined);
			loaded.delete(id);
			if (!copy) return;
			if ($viewedPhoto) return URL.revokeObjectURL(copy.url);
			open({ ...removed, src: copy.url });
			show(copy);
		}
	}

	function say(text: string) {
		message = text;
		window.clearTimeout(messageTimer);
		messageTimer = window.setTimeout(() => (message = ''), MESSAGE_MS);
	}

	// Zooming, from the size that fits the screen. `pan` is how far the middle of the photo is from
	// the middle of the screen.
	let zoom = $state(1);
	let pan = $state({ x: 0, y: 0 });
	let dragging = $state(false);

	// It can only be moved as far as there is more of it to see
	function limited(x: number, y: number) {
		const maxX = Math.max(0, (box.width * zoom - width) / 2);
		const maxY = Math.max(0, (box.height * zoom - height) / 2);
		return { x: Math.max(-maxX, Math.min(maxX, x)), y: Math.max(-maxY, Math.min(maxY, y)) };
	}
	const place = $derived(limited(pan.x, pan.y)); // again when the window changes

	/** What was at one point when it had the older zoom and place is at the other point now. */
	function zoomTo(value: number, from: Point, to: Point, before = { zoom, ...place }) {
		zoom = Math.max(1, Math.min(MAX_ZOOM, value));
		const change = zoom / before.zoom;
		pan = limited(
			to.x - width / 2 - (from.x - width / 2 - before.x) * change,
			to.y - height / 2 - (from.y - height / 2 - before.y) * change
		);
		if (zoom > 1) {
			$playingPhotos = false;
			loadOriginal();
		}
	}

	function resetZoom() {
		gliding = handled = false;
		zoom = 1;
		pan = { x: 0, y: 0 };
		fingers.clear();
		startGesture();
		original?.abort();
		original = undefined;
	}

	// At normal size, a few clicks of the wheel in a row close the photo. Those that zoom out don't count,
	// nor what a touchpad still sends after them.
	let wheelAt = -Infinity;
	let wheelOut = 0; // clicks so far
	let zoomingOut = false;

	function closesByWheel(pixels: number) {
		const pause = performance.now() - wheelAt;
		wheelAt = performance.now();
		if (zoom > 1) zoomingOut = true;
		else if (pause > WHEEL_PAUSE_MS) zoomingOut = false;
		if (zoomingOut || pixels < 0 || pause > WHEEL_ROW_MS) wheelOut = 0;
		if (zoomingOut || pixels < 0) return false;
		// Browsers report 80 to 120 pixels for a click, and several at once when it turns fast
		wheelOut += pixels < 50 ? pixels / 100 : Math.max(1, Math.round(pixels / 110));
		if (wheelOut < WHEEL_CLOSES) return false;
		wheelOut = 0;
		catchWheel();
		return true;
	}

	// The rest of the same turn is not for the gallery or the slideshow behind it
	function catchWheel() {
		let timer: number;
		const wait = () => {
			window.clearTimeout(timer);
			timer = window.setTimeout(() => {
				$wheelTaken = false;
				window.removeEventListener('wheel', caught, true);
			}, WHEEL_PAUSE_MS);
		};
		const caught = (event: WheelEvent) => {
			event.preventDefault();
			event.stopPropagation();
			wait();
		};
		$wheelTaken = true;
		window.addEventListener('wheel', caught, { capture: true, passive: false });
		wait();
	}

	function wheelPixels({ deltaMode, deltaY }: WheelEvent) {
		if (deltaMode !== WheelEvent.DOM_DELTA_PIXEL) return deltaY * 33;
		return deltaY % MAC_NOTCH === 0 ? Math.sign(deltaY) * Math.max(100, Math.abs(deltaY)) : deltaY;
	}

	const fromMouse = mouseDetector();
	let zoomedAt = -Infinity; // when the wheel last zoomed

	// With Control it zooms, and without it too once the photo is zoomed. Pinching on a touchpad arrives with
	// Control, in small steps.
	function onWheel(event: WheelEvent) {
		event.preventDefault();
		const mouse = fromMouse(event);
		const pixels = wheelPixels(event);
		if (!pixels || invisible || !$viewedPhoto) return;
		if (!event.ctrlKey) {
			// The rest of a turn that has zoomed out doesn't go to another photo
			const sameTurn = mouse && event.timeStamp - zoomedAt < WHEEL_PAUSE_MS;
			if (!(mouse && zoom > 1) && !sameTurn) return scrollPages(event);
			if (zoom === 1 && pixels > 0) return void (zoomedAt = event.timeStamp);
		} else if (closesByWheel(Math.abs(pixels) < 50 ? pixels * 5 : pixels)) return close();
		zoomByWheel(event, pixels);
	}

	function zoomByWheel(event: WheelEvent, pixels: number) {
		zoomedAt = event.timeStamp;
		const isMouse = isMouseWheel(event);
		const value = zoom * Math.exp(Math.max(-0.4, Math.min(0.4, -pixels * (isMouse ? 0.002 : 0.01))));
		const out = pixels > 0 && value < 1.01; // as many clicks out as in, although they don't add up exactly
		const at = { x: event.clientX, y: event.clientY };
		if (isMouse) glide();
		zoomTo(out ? 1 : value, settled(at), at);
		startGesture(); // the mouse button may be down
	}

	function wheel(node: HTMLElement) {
		node.addEventListener('wheel', onWheel, { passive: false }); // or the browser would zoom too
	}

	// Two fingers zoom. One finger or the mouse moves the zoomed photo, and at normal size a finger
	// swipes sideways to the next one.
	interface Point {
		x: number;
		y: number;
	}
	const fingers = new Map<number, Point>(); // or the mouse, while its button is down
	let start = { distance: 0, middle: { x: 0, y: 0 }, zoom: 1, x: 0, y: 0 };
	let zoomedIn = false; // since both fingers are down. Going back to the normal size doesn't also close it.
	let swipe: Point | undefined;
	let pressedAt = 0;
	let controlsAtPress = false; // whether the buttons showed when it went down
	let gestured = false; // since the first finger went down, so its end is not a tap on anything

	function gesture() {
		const [a, b] = [...fingers.values()];
		if (!b) return { distance: 0, middle: a ?? { x: 0, y: 0 } };
		return {
			distance: Math.max(MIN_DISTANCE, Math.hypot(a.x - b.x, a.y - b.y)),
			middle: { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }
		};
	}

	// Each time a finger is added or taken away
	function startGesture() {
		start = { ...gesture(), zoom, ...place };
		if (start.distance) start.middle = settled(start.middle);
		zoomedIn = zoom > 1;
	}

	// Two quick taps on the photo zoom in to that spot, or back out. A single one that closes it waits for that.
	let gliding = $state(false); // the zoom changes smoothly
	let glideTimer: number | undefined;
	let tapTimer: number | undefined;
	let lastTap: (Point & { time: number }) | undefined;

	function onTap(event: PointerEvent) {
		const tap = { x: event.clientX, y: event.clientY, time: event.timeStamp };
		const isSecond =
			lastTap &&
			tap.time - lastTap.time < DOUBLE_TAP_MS &&
			Math.hypot(tap.x - lastTap.x, tap.y - lastTap.y) < DOUBLE_TAP_DISTANCE;
		lastTap = isSecond ? undefined : tap;
		if (!isSecond || busy) return;
		gestured = true; // so its click does nothing else
		glideTo(zoom > 1 ? 1 : DOUBLE_TAP_ZOOM, tap);
	}

	function glide() {
		gliding = !still;
		window.clearTimeout(glideTimer);
		glideTimer = window.setTimeout(() => (gliding = false), GLIDE_MS);
	}

	function glideTo(value: number, at: Point) {
		glide();
		zoomTo(value, settled(at), at);
	}

	// A quick tap with two fingers goes back to the normal size, and at that it closes the photo
	let twoFingers: { since: number; from: Map<number, Point>; zoomed: boolean } | undefined;

	function onTwoFingersDown(event: PointerEvent) {
		if (event.isPrimary) twoFingers = { since: event.timeStamp, from: new Map(), zoomed: zoom > 1 };
		// The play button is where the photo is tapped too
		if (event.pointerType !== 'touch' || (event.target as Element).closest('button:not(#play-photos), a')) twoFingers = undefined;
		twoFingers?.from.set(event.pointerId, { x: event.clientX, y: event.clientY });
	}

	function onTwoFingersMove({ pointerId, clientX, clientY }: PointerEvent) {
		const from = twoFingers?.from.get(pointerId);
		if (from && Math.hypot(clientX - from.x, clientY - from.y) > TWO_FINGERS_MOVE) twoFingers = undefined;
	}

	function onTwoFingersUp(event: PointerEvent) {
		if (event.type === 'pointercancel') twoFingers = undefined;
		if (!twoFingers || fingers.size) return;
		const { since, from, zoomed } = twoFingers;
		twoFingers = undefined;
		if (from.size !== 2 || event.timeStamp - since > TWO_FINGERS_MS || $thirdTwoFingerTap) return;
		if (zoomed) glideTo(1, { x: event.clientX, y: event.clientY });
		else close();
	}

	function onPress(event: PointerEvent) {
		window.clearTimeout(tapTimer);
		gliding = false;
		if (event.isPrimary) {
			fingers.clear(); // no other one is down, even if its end was missed
			closable = true;
			gestured = extraTap;
			handled = false;
			swipe = undefined;
			controlsAtPress = controls && !pointer; // those for the mouse only show close to it
			onControl = event.pointerType === 'touch' && !!(event.target as Element).closest('[data-control]');
			if (onControl) showControls();
			if (playMenu && !(event.target as Element).closest('[data-play]')) {
				playMenu = false;
				gestured = true; // this press does nothing else
			}
		}
		if (event.button) return;
		const at = { x: event.clientX, y: event.clientY };
		fingers.set(event.pointerId, at);
		onTwoFingersDown(event);
		if (event.isPrimary) {
			swipe = at;
			pressedAt = event.timeStamp;
		}
		if (fingers.size > 1) {
			gestured = true;
			swipe = undefined;
			endScrub();
			handled = true;
		}
		startGesture();
		holdPhoto(event);
	}

	function onDrag(event: PointerEvent) {
		if (!$viewedPhoto || !fingers.has(event.pointerId)) return;
		if (!event.buttons) return onRelease(event); // its end was outside of the window
		const at = { x: event.clientX, y: event.clientY };
		fingers.set(event.pointerId, at);
		onTwoFingersMove(event);
		if (swipe && Math.hypot(at.x - swipe.x, at.y - swipe.y) > LONG_PRESS_MOVE) gestured = true;
		if (!gestured) return;
		const { distance, middle } = gesture();
		if (distance) {
			zoomTo((start.zoom * distance) / start.distance, start.middle, middle, start);
			zoomedIn ||= zoom > 1.05; // fingers are never quite still
			if (!zoomedIn && !busy && distance / start.distance < CLOSING_PINCH) close();
		} else if (zoom > 1) {
			if (event.pointerType === 'mouse' && !dragging) (event.currentTarget as Element).setPointerCapture(event.pointerId);
			dragging = true;
				pan = limited(start.x + middle.x - start.middle.x, start.y + middle.y - start.middle.y);
		} else if (swipe && event.pointerType === 'touch') {
			const x = at.x - swipe.x;
			const sideways = Math.abs(x) > 2 * Math.abs(at.y - swipe.y);
			if (!scrub && sideways && event.timeStamp - pressedAt > FLICK_MS) startScrub();
			if (scrub) scrubTo(Math.trunc((-x * STEPS) / width));
		}
	}

	function onRelease(event: PointerEvent) {
		event.stopPropagation();
		if (event.isPrimary && onControl) {
			onControl = false;
			if (!scrub) showControls();
		}
		if (!fingers.delete(event.pointerId)) return;
		onTwoFingersUp(event);
		dragging = false;
		startGesture();
		const scrubbed = scrub?.moved;
		endScrub();
		if (!fingers.size) handled = false;
		if (scrubbed) swipe = undefined;
		if (!swipe || event.type === 'pointercancel') return;
		const x = event.clientX - swipe.x;
		const y = event.clientY - swipe.y;
		swipe = undefined;
		if (event.pointerType !== 'touch') return;
		// A double tap zooms on the play button too, which appears with the first one
		const at = event.target as Element;
		if (!gestured && (at.tagName === 'IMG' || at.closest('#play-photos'))) return onTap(event);
		lastTap = undefined;
		if (zoom > 1) return;
		if (Math.abs(x) > SWIPE_MIN && Math.abs(x) > 2 * Math.abs(y)) go(x < 0 ? 'next' : 'previous');
	}

	// The second click of a double click that opened it doesn't count
	const justOpened = () => performance.now() - openedAt < DOUBLE_CLICK_MS;

	function onClick(event: MouseEvent) {
		if (event.detail > 1 && justOpened()) return;
		if (!closable || gestured) return;
		const onPhoto = (event.target as Element).tagName === 'IMG';
		if (onPhoto && chosenAt && !(press.type === 'touch' && zoom > 1)) {
			if (press.type === 'touch') tapTimer = window.setTimeout(openFolder, DOUBLE_TAP_MS);
			else openFolder();
		} else if (press.type === 'touch' && !controlsAtPress && onPhoto) showControls();
		else if (press.type === 'touch' && onPhoto) tapTimer = window.setTimeout(hideControls, DOUBLE_TAP_MS);
		else close();
	}

	// Without any input, the slideshow goes on after a while, but not while this plays
	let openedAt = 0;
	let idleTimer: number | undefined;

	function onInput() {
		window.clearTimeout(idleTimer);
		if ($viewedPhoto) idleTimer = window.setTimeout(() => {
			playMenu = false;
			if (busy || $playingPhotos || questionOpen) onInput();
			else close();
		}, IDLE_MS);
	}

	// The names of the folder that the photo is in and of the one above it. Once turned on, they show for
	// every photo until they are turned off.
	let folder = $state('');
	let parent = $state('');
	let nameShown = $state(false);

	const namesShown = $derived(nameShown || $namesHeld);

	const toggleName = () => (nameShown = !nameShown);

	// Each arrow and button shows while the mouse moves close to it, or is on it, and those at the top close to that edge. On touch screens, all of
	// them show at first and after a tap on the photo.
	let others = $state(false); // there are more photos in this folder
	let controls = $state(false);
	const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
	// With a mouse, the "i" is at the top like that of a video, and the names are in the middle there, or below the
	// buttons in a narrow window. On touch screens, the "i" is at the bottom right, above the bar of a phone for
	// swiping, and the names are at its left.
	const BOTTOM = 'max(0.75rem, env(safe-area-inset-bottom, 0px) + 0.25rem)';
	const NAME_RIGHT = 3.35; // in rem
	let pointer: Point | undefined = $state.raw(); // the mouse
	const nameStyle = $derived.by(() => {
		if (isTouchDevice) return `right: ${NAME_RIGHT}rem; bottom: calc(${BOTTOM} + ${1.05 + lift}rem); max-width: calc(100vw - ${NAME_RIGHT + 0.75}rem)`;
		const top = 'max(0.6rem, env(safe-area-inset-top, 0px))';
		if (width < 68 * rem) return `top: calc(${top} + 4.5rem); max-width: calc(100vw - 1.5rem)`;
		return `top: calc(${top} + 1.375rem); max-width: calc(100vw - ${2 * (3.5 * (canDelete ? 7 : 6) + 1.5)}rem)`;
	});
	const middles = $derived.by(() => ({
		previous: { x: 3 * rem, y: height / 2 },
		next: { x: width - 3 * rem, y: height / 2 },
		folder: { x: width - 1.8 * rem, y: height - (1.8 + lift) * rem },
		play: { x: width / 2, y: height / 2 }
	}));
	const shows = (button: keyof typeof middles) => {
		if (wholeFolder) return false;
		if (!controls || !pointer) return controls;
		const { x, y } = middles[button];
		return isNear(pointer.x - x, pointer.y - y);
	};
	// The heart, the trash can, the X and the symbol for the filter menu show together
	const topShown = $derived(!wholeFolder && controls && (!pointer || isNearTop(pointer.y, rem)));
	const heartShown = $derived(mark !== undefined && (!!flash || topShown || !!$markChoice));
	// The symbol for the filter menu is not part of this, but shows the same way. On touch screens, it comes
	// and goes with the other buttons, and over a video with those at the top. After the Tab key, which is the only way to it without a
	// mouse, it shows with the menu button.
	let tabbed = $state(false);
	const filterShown = $derived.by(() => {
		if ($viewedVideo) return $videoControls;
		if (wholeFolder) return false;
		if (!$viewedPhoto || tabbed) return undefined;
		return isTouchDevice && !pointer ? controls : !!pointer && topShown;
	});
	const trashShown = $derived(canDelete && (!!trash.flights.length || topShown));
	// The position is at the top middle, and on a narrow screen below the buttons. Phones have their camera at
	// the top, and most of them say how much room it needs.
	const positionTop = $derived(
		width < 34 * rem ? 'calc(4rem + env(safe-area-inset-top, 0px))' : 'max(0.75rem, env(safe-area-inset-top, 0px))'
	);
	let controlsTimer: number | undefined;
	let onControl = false; // a finger is on one of them

	function showControls() {
		pointer = undefined;
		controls = true;
		window.clearTimeout(controlsTimer);
		controlsTimer = window.setTimeout(() => {
			if (onControl) showControls();
			else controls = false;
		}, TOUCH_CONTROLS_MS);
	}

	function hideControls() {
		window.clearTimeout(controlsTimer);
		controls = false;
	}

	// While it plays, the mouse often stays on the play button, which is over the photo. It can't be seen then,
	// but a click still pauses.
	let resting = $state(false);

	function hideWhenStill() {
		resting = false;
		window.clearTimeout(controlsTimer);
		controlsTimer = window.setTimeout(() => {
			const { x, y } = pointer ?? { x: -1, y: -1 };
			controls = !!document.elementFromPoint(x, y)?.closest('#photo-viewer [data-control], #filter-button');
			resting = true;
		}, CONTROLS_MS);
	}
	const leave = { duration: isTouchDevice ? 200 : 0 };
	let mouseAt = '';

	function onPointerMove(event: PointerEvent) {
		if (event.pointerType === 'touch') return;
		const at = `${event.screenX},${event.screenY}`;
		if (at === mouseAt) return; // see onMove
		mouseAt = at;
		controls = true;
		pointer = { x: event.clientX, y: event.clientY };
		tabbed = false;
		hideWhenStill();
	}

	// Out of the window at the bottom, the mouse isn't on the strip anymore
	function onPointerLeave(event: PointerEvent) {
		if (event.pointerType !== 'touch' && !event.relatedTarget && stripShown) controls = false;
	}

	// The symbol for deleted media and its list are beside this, not in it
	function onDeletedMove(event: Event) {
		if ($viewedPhoto && (event.target as Element | null)?.closest?.('[data-deleted-photos]')) onPointerMove(event as PointerEvent);
	}

	// They don't take the focus, so that the space bar stays for the next photo
	const keepFocus = (event: MouseEvent) => event.preventDefault();

	function use(event: MouseEvent, action?: () => void) {
		event.stopPropagation();
		if (!gestured || !event.detail) action?.(); // detail is 0 for a key
	}

	// When the shield is turned on, the photo is hidden at once. It comes back only if the server still
	// gives it to this screen, because it is from the default source.
	let hidden = $state(false);
	const invisible = $derived(hidden || $shieldPending !== undefined);

	// The film strip shows while the mouse is at the bottom, and on touch screens with the buttons
	const STRIP = isTouchDevice ? 5.7 : 8; // its height in rem
	let spot: Spot | undefined = $state.raw();
	const filmStrip = $derived($filmStripStore === 'on');
	const stripShown = $derived(
		filmStrip && !wholeFolder && others && controls && !dragging && !invisible && (!pointer || pointer.y > height - STRIP * rem)
	);
	// What else is at the bottom of a touch screen moves up. With a mouse, the line with Undo is always above
	// the place of the strip, or it would move away from the mouse.
	const LINE = 6; // in rem, how much room is below it
	const lift = $derived(isTouchDevice ? (stripShown ? STRIP : 0) : filmStrip && others && !wholeFolder ? STRIP - LINE : 0);
	$effect(() => {
		$stripLift = $viewedPhoto ? lift : 0;
	});

	/** Goes to any photo of the strip. The last one counts when several are chosen before they are loaded. */
	let chosen = '';
	async function choose(id: string) {
		const waits = chosen;
		chosen = id;
		if (waits) return;
		while (busy && $viewedPhoto) await new Promise((resolve) => window.setTimeout(resolve, 50));
		while (chosen && $viewedPhoto && !invisible) {
			const wanted = chosen;
			busy = true;
			try {
				if (!(await goTo(wanted, 'next')) && $viewedPhoto?.id !== wanted) say("This photo can't be shown.");
			} finally {
				busy = false;
			}
			if (chosen === wanted) break;
		}
		chosen = '';
	}

	let shieldBefore = '';
	$effect(() => {
		if (invisible) untrack(endScrub);
	});
	$effect.pre(() => {
		const shield = $configStore.defaultOnly ? `on ${$configStore.defaultSource}` : '';
		const pending = $shieldPending !== undefined;
		untrack(() => {
			const changed = shield !== shieldBefore;
			shieldBefore = shield;
			// What was open before may be hidden now, so it doesn't come back
			if (pending || changed) $chosenFound = $fileWanted = $viewedVideo = undefined;
			const photo = $viewedPhoto;
			if (!photo) return;
			if (pending) hidden = true;
			else if (shield && (changed || hidden)) check(photo);
			else hidden = false;
		});
	});

	// What is open closes if its source was turned off, here or on another screen
	const sourcesNow = $derived([$configStore.photoSources, $configStore.videoSources]);
	let sourcesBefore: (string | undefined)[] | undefined;
	$effect(() => {
		const changed = sourcesBefore && sourcesNow.some((x, i) => x !== sourcesBefore?.[i]);
		sourcesBefore = sourcesNow;
		if (!changed || $configStore.defaultOnly) return; // the shield does this by itself
		untrack(() => {
			const [photo, video] = [$viewedPhoto, $viewedVideo];
			$chosenFound = $fileWanted = undefined; // nor does what was open before come back
			if (photo) api.isInSources(photo.id).then((shown) => !shown && $viewedPhoto?.id === photo.id && close(), console.warn);
			if (video) api.isInSources(video.id, true).then((shown) => !shown && $viewedVideo?.id === video.id && ($viewedVideo = undefined), console.warn);
		});
	});

	async function check(photo: ViewedPhoto) {
		hidden = true;
		const allowed = await request(photo.id, '&size=400').then((res) => res.ok, () => false);
		if ($viewedPhoto !== photo || $shieldPending !== undefined) return;
		if (allowed) hidden = false;
		else close();
	}

	function grow(_node: Element, { from: wanted }: { from: ViewedPhoto['from'] }) {
		const from = growFrom ?? wanted;
		const to = { ...box };
		const between = (key: keyof typeof to, t: number) => `${key}: ${from[key] + (to[key] - from[key]) * t}px;`;
		return {
			duration: GROW_MS,
			easing: cubicOut,
			css: (t: number) => (['left', 'top', 'width', 'height'] as const).map((key) => between(key, t)).join('')
		};
	}

	const inMenu = (event: Event) => !!(event.target as Element | null)?.closest?.('[data-quick-settings], [data-bar]');

	// In the gallery, pressing and holding a tile selects it for those who may do that, and in the grid of the
	// slideshow it pauses
	const isHeld = (event: Event) => !!(event.target as Element | null)?.closest?.('[data-hold]');

	// Only for a long press. In here, a right click opens the menu of the browser, as on any page.
	function onContextMenu(event: MouseEvent) {
		if (press.type !== 'touch') return;
		if ($viewedPhoto || $viewedVideo || isHeld(event)) return event.preventDefault();
		if (inMenu(event)) return;
		const photo = photoAt(event.clientX, event.clientY);
		if (!photo) return;
		event.preventDefault();
		stopPress();
		open(photo);
	}

	// Safari on iPhones and iPads sends no contextmenu event for a long press
	let pressTimer: number | undefined;
	let press = { type: '', x: 0, y: 0, opens: false, since: 0, buttons: false }; // the last one, which may open the photo under it

	const stopPress = () => window.clearTimeout(pressTimer);

	function onDown(event: PointerEvent) {
		stopPress();
		onNextTap(event);
		const { pointerType: type, clientX: x, clientY: y } = event;
		// A press that closes the large view or the quick menu does nothing else
		const opens = event.isPrimary && !$viewedPhoto && !$viewedVideo && !inMenu(event) && !document.getElementById('quick-settings');
		press = { type, x, y, opens, since: event.timeStamp, buttons: $menuButtonShown };
		if (type !== 'touch' || !event.isPrimary || $viewedPhoto || $viewedVideo || inMenu(event) || isHeld(event)) return;
		pressTimer = window.setTimeout(() => {
			const photo = photoAt(x, y);
			if (photo) open(photo);
		}, LONG_PRESS_MS);
	}

	const movedFarFrom = (event: MouseEvent) =>
		Math.hypot(event.clientX - press.x, event.clientY - press.y) > LONG_PRESS_MOVE;

	let inputAt = '';
	function onMove(event: PointerEvent) {
		if (movedFarFrom(event)) stopPress();
		// Chrome also reports movement when only the photo under the pointer changes
		const at = `${event.screenX},${event.screenY}`;
		if (at !== inputAt) onInput();
		inputAt = at;
	}

	// One click or tap opens the photo, but in the split views a tap shows the buttons. Those on a symbol or in a menu are not for this.
	function onPhotoClick(event: MouseEvent) {
		if (!press.opens || $viewedPhoto || movedFarFrom(event)) return;
		press.opens = false;
		if ((event.target as Element).closest('button, a, input, [data-quick-settings], [data-bar]')) return;
		if (press.type === 'touch' && !$galleryOpen && !tapOpens(event)) return;
		const photo = photoAt(event.clientX, event.clientY);
		if (!photo) return;
		if (press.type === 'touch') openedBy = { x: press.x, y: press.y, time: event.timeStamp };
		open(photo);
	}

	// Quick taps after the one that opened a photo or video are not for it. The third one is for the shield.
	let openedBy: (Point & { time: number }) | undefined; // that tap, or the last one after it
	let extraTap = false; // the last press is one of them

	function onNextTap(event: PointerEvent) {
		extraTap =
			!!openedBy &&
			event.pointerType === 'touch' &&
			event.isPrimary &&
			event.timeStamp - openedBy.time < NEXT_TAP_MS &&
			Math.hypot(event.clientX - openedBy.x, event.clientY - openedBy.y) < NEXT_TAP_DISTANCE;
		openedBy = undefined;
	}

	function onTapEnd(event: PointerEvent) {
		if (extraTap) openedBy = { x: press.x, y: press.y, time: event.timeStamp };
	}

	function onAnyClick(event: MouseEvent) {
		if (!extraTap || !event.detail) return; // or it is a key
		event.preventDefault();
		event.stopPropagation();
	}

	function tapOpens(event: MouseEvent) {
		if (!$wallOpen && $configStore.layout !== 'grid') return false;
		if (event.timeStamp - press.since >= LONG_PRESS_MS) return false;
		// At the top, the first tap only shows the buttons there
		return press.buttons || event.clientY > TOP_STRIP * rem;
	}

	// A photo in the gallery that was chosen with the keyboard
	function openFocused(event: KeyboardEvent) {
		const tile = document.activeElement?.closest('#gallery [data-photo]');
		if (event.key !== 'Enter' || !tile) return;
		const { left, top, width, height } = tile.getBoundingClientRect();
		const photo = photoAt(left + width / 2, top + height / 2);
		if (!photo) return;
		event.preventDefault();
		open(photo);
	}

	function onKey(event: KeyboardEvent) {
		if ((event.target as Element | null)?.id === 'search-text') return; // the text is not for the photo
		if (!$viewedPhoto) return openFocused(event);
		if (questionOpen) {
			if (!inMenu(event)) event.stopPropagation(); // nothing behind the question gets it
			return;
		}
		if (wholeFolder) {
			if ((event.target as Element | null)?.closest?.('input, select') && event.key !== 'Escape') return;
			if (event.key === 'Escape') folderView?.leave();
			else if (!folderView?.onKey(event)) {
				if (event.key === ' ' && !(event.target as Element | null)?.closest?.('button')) event.preventDefault();
				return event.stopPropagation(); // the slideshow behind it waits
			}
			event.preventDefault();
			event.stopPropagation();
			return;
		}
		tabbed = event.key === 'Tab' || (tabbed && !!(event.target as Element | null)?.closest?.('[data-deleted-photos]'));
		if (event.key === ' ') {
			const at = event.target as Element | null;
			if (at?.closest?.('[data-quick-settings]')) return;
			if (at?.closest?.('#photo-viewer button')) return event.stopPropagation(); // it presses that button
			go('next');
		} else if (event.key === 'Escape') {
			if (playMenu) playMenu = false;
			else close();
		}
		else if (event.key === 'ArrowRight') go('next');
		else if (event.key === 'ArrowLeft') go('previous');
		else if (event.key === 'Delete') {
			if (!event.repeat) deleteKey();
		} else if (typeOfKey(event.key) && !event.ctrlKey && !event.altKey && !event.metaKey) {
			if ((event.target as Element | null)?.closest?.('input, select')) return;
			if (!event.repeat) toggleMark(typeOfKey(event.key)!);
		} else if (event.key.toLowerCase() === 'i' && !event.ctrlKey && !event.altKey && !event.metaKey) {
			if ((event.target as Element | null)?.closest?.('input, select')) return;
			if (!event.repeat) toggleName();
		} else if (event.key !== 'ArrowUp' && event.key !== 'ArrowDown') return;
		// The slideshow behind it waits
		event.preventDefault();
		event.stopPropagation();
	}

	onMount(() => {
		const listeners = [
			['contextmenu', onContextMenu],
			['pointerdown', onDown],
			['pointermove', onMove],
			['pointermove', onDeletedMove],
			['pointerup', stopPress],
			['pointerup', onTapEnd],
			['pointercancel', stopPress],
			['click', onAnyClick],
			['keydown', onKey]
		] as [string, (event: Event) => void][];
		const inputs = ['pointerdown', 'pointerup', 'keydown', 'wheel', 'scroll'];
		for (const [name, listener] of listeners) window.addEventListener(name, listener, true);
		for (const name of inputs) window.addEventListener(name, onInput, { capture: true, passive: true });
		// Last, so that clicks that others have used don't arrive
		window.addEventListener('click', onPhotoClick);
		const stopSteps = onStep(() => {
			if (wholeFolder && !galleryState().photo) return folderView?.leave();
			if ($viewedPhoto && ($galleryOpen || $wallOpen || $chosenFound) && !galleryState().photo) close();
		});
		return () => {
			for (const name of inputs) window.removeEventListener(name, onInput, true);
			window.removeEventListener('click', onPhotoClick);
			stopSteps();
			for (const [name, listener] of listeners) window.removeEventListener(name, listener, true);
			stopPress();
			window.clearTimeout(messageTimer);
			for (const timer of [holdTimer, fingerTimer, controlsTimer, flashTimer, glideTimer]) window.clearTimeout(timer);
			close();
		};
	});
</script>

<svelte:window bind:innerWidth={width} bind:innerHeight={height} />

<DeletedPhotos bind:this={deletedPhotos} symbol={filterShown} onundo={showAgain} />
<FolderMark />
<PictureHeld photoAt={(x, y) => photoAt(x, y, true)} />

{#snippet arrow(way: 'previous' | 'next', label: string, path: string, position: string)}
	<!-- Larger than the symbol, so that it is easy to hit. The same as those of the slideshow. -->
	<button
		type="button"
		tabindex="-1"
		data-control={way}
		data-shown
		class="group absolute top-1/2 grid size-24 -translate-y-1/2 cursor-pointer place-items-center outline-none before:absolute pointer-coarse:before:-inset-[0.3rem] {position}"
		out:fade={leave}
		aria-label={label}
		onmousedown={keepFocus}
		onclick={(event) => use(event, () => go(way))}
	>
		<span
			class="small-on-phones grid size-14 place-items-center rounded-full inset-ring-2 inset-ring-frame-primary/50 bg-frame-secondary/50 text-frame-primary transition group-hover:bg-frame-secondary/80 {isTouchDevice
				? 'opacity-60 group-active:opacity-100'
				: ''}"
		>
			<Icon {path} size="2.2rem" ariaHidden />
		</span>
	</button>
{/snippet}

{#snippet round(id: string, label: string, path: string, action: () => void, type?: string, given = false, open = false, hold?: Hold)}
	<button
		type="button"
		{id}
		tabindex="-1"
		data-control={id}
		data-shown
		class:catching={open}
		class="small-on-phones relative grid [--touch-edge:0.175rem] {id === 'play-photos' ? 'size-14' : 'size-11'} cursor-pointer place-items-center rounded-full inset-ring-2 inset-ring-frame-primary/50 bg-frame-secondary/50 text-frame-primary transition before:absolute hover:bg-frame-secondary/80 pointer-coarse:before:-inset-[0.175rem] {isTouchDevice
			? 'opacity-60 active:opacity-100'
			: ''}"
		aria-label={label}
		aria-pressed={id === 'show-folder' ? nameShown : id === 'film-strip-button' ? filmStrip : undefined}
		title={id === 'delete-photo' && !isTouchDevice ? `${label}. Hold for 2 seconds to delete its folder.` : id === 'favorite-photo' && !isTouchDevice ? `${label}. ${HOLD_FOR_TYPES}` : (type !== undefined || ['film-strip-button', 'ken-burns', 'show-folder', 'open-folder'].includes(id)) && !isTouchDevice ? label : undefined}
		style:opacity={given || open ? 1 : undefined}
		onmousedown={keepFocus}
		use:holdButton={hold}
		onclick={(event) => use(event, action)}
	>
		{#if id === 'delete-photo'}<TrashCanIcon size="1.5rem" {open} />{:else if type === undefined}<Icon {path} size={id === 'play-photos' ? '2.2rem' : '1.5rem'} ariaHidden />{:else}<Mark mark={type} size="1.5rem" {given} arrived={!still} />{/if}
	</button>
{/snippet}

{#if $viewedPhoto}
	<!-- Above everything else. Escape closes it too. -->
	<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
	<div
		id="photo-viewer"
		class="fixed inset-0 z-1100"
		class:invisible
		class:zoomed={zoom > 1}
		class:dragging
		use:wheel
		onpointerdown={onPress}
		onpointerup={onRelease}
		onpointercancel={onRelease}
		onpointermove={(event) => {
			onDrag(event);
			onPointerMove(event);
		}}
		onclick={onClick}
		onpointerleave={onPointerLeave}
		out:fade={{ duration: 200 }}
	>
		<div class="backdrop absolute inset-0" in:fade={{ duration: GROW_MS }}></div>
		{#if wholeFolder}
			<FolderView bind:this={folderView} {...wholeFolder} onpick={pickInFolder} onleave={leaveFolder} />
		{/if}
		<div class="absolute inset-0 isolate overflow-hidden" class:pointer-events-none={!!wholeFolder}>
			{#if passing}
				<img
					bind:this={leaving}
					class="pointer-events-none absolute max-w-none object-cover"
					src={passing.src}
					style={passing.style}
					alt=""
					decoding="sync"
				/>
			{/if}
			{#if !wholeFolder}
				<img
					bind:this={picture}
					class="absolute max-w-none object-cover transition-opacity select-none {gone === $viewedPhoto ? 'opacity-0 duration-0' : 'duration-250'}"
					class:gliding
					class:passing
					style:--glide="{GLIDE_MS}ms"
					style="left: {box.left}px; top: {box.top}px; width: {box.width}px; height: {box.height}px; transform: translate({place.x}px, {place.y}px) scale({zoom}); object-position: {$viewedPhoto.crop ?? 'center'};"
					src={preview?.url ?? shown?.url ?? $viewedPhoto.src}
					alt=""
					draggable="false"
					in:grow|global={{ from: $viewedPhoto.from }}
					out:grow={{ from: $viewedPhoto.from }}
				/>
			{/if}
		</div>
		{#if filmStrip && others && spot && !invisible}
			{#key `${filterNow} ${among()}`}
				<FilmStrip {spot} shown={stripShown} height="{STRIP}rem" list={(id, from, count) => api.getPhotoList(id, among(), from, count)} onchoose={choose} onuse={() => isTouchDevice && showControls()} />
			{/key}
		{/if}
		{#if others && shows('previous')}
			{@render arrow('previous', 'Previous photo in this folder', mdiChevronLeft, 'left-0')}
		{/if}
		{#if others && shows('next')}
			{@render arrow('next', 'Next photo in this folder', mdiChevronRight, 'right-0')}
		{/if}
		{#if isTouchDevice && folder && shows('folder')}
			<!-- A click just beside it does nothing. -->
			<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
			<div data-control="bottom" class="absolute right-0 bottom-0 pt-6 pr-3 pl-6" style="padding-bottom: {BOTTOM}; bottom: {lift}rem" onclick={(event) => use(event)} out:fade={leave}>
				<button
					type="button"
					id="show-folder"
					tabindex="-1"
					data-control="folder"
					data-shown
					class="relative grid size-[2.1rem] cursor-pointer place-items-center rounded-lg bg-frame-secondary/50 text-frame-primary before:absolute before:-inset-[0.45rem] hover:bg-frame-secondary/80 pointer-coarse:before:-inset-[0.6rem]"
					aria-label="Folder names"
					aria-pressed={nameShown}
					onmousedown={keepFocus}
					onclick={(event) => use(event, toggleName)}
				>
					<Icon path={mdiInformationVariant} size="1.4rem" ariaHidden />
				</button>
			</div>
		{/if}
		{#if position}
			<p
				id="photo-position"
				role="status"
				class="pointer-events-none absolute left-1/2 w-max -translate-x-1/2 rounded-lg bg-frame-panel/80 px-3 py-1 text-frame-panel-text" style="top: {positionTop}"
			>
				{position}
			</p>
		{/if}
		{#if namesShown && folder && !wholeFolder && (isTouchDevice || !position)}
			<!-- Also while the "i" is hidden -->
			<p
				id="folder-name"
				role="status"
				class="pointer-events-none absolute flex w-max items-center gap-[0.4em] py-0.5 whitespace-nowrap {isTouchDevice ? 'translate-y-1/2 px-1.5 text-[0.55rem]' : 'left-1/2 -translate-1/2 px-3 text-base'}"
				style={nameStyle}
				use:readable={{
					id: $viewedPhoto.id,
					picture: () => (gone === $viewedPhoto ? undefined : picture),
					beside: () => (document.querySelector('[data-theme="day"]') ? 245 : 10) // the backdrop
				}}
				out:fade={{ duration: 500 }}
			>
				{#if parent}
					<!-- Cut off first when there is no room for both -->
					<span class="{parent.length > 3 ? 'min-w-[2em] shrink-9999' : 'shrink-0'} truncate">{parent}</span>
					<span>/</span>
				{/if}
				<span class="truncate">{folder}</span>
			</p>
		{/if}
		{#if topShown || heartShown || trashShown}
			<!-- In the same places as those of a video. A click just beside them does nothing. -->
			<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
			<div
				data-control="top"
				class="absolute top-0 right-0 flex gap-3 pr-3 pb-3 pl-3 max-[27rem]:gap-1.5 pointer-coarse:max-[24rem]:gap-[0.15rem]"
				style="padding-top: max(0.6rem, env(safe-area-inset-top, 0px))"
				onclick={(event) => use(event)}
				out:fade={leave}
			>
				{#if others}
					<div class:invisible={!topShown}>
						{@render round('open-folder', 'Show the whole folder', mdiViewComfy, openFolder)}
					</div>
				{/if}
				<div class:invisible={!topShown}>
					{@render round('film-strip-button', filmStrip ? 'Turn the film strip off' : 'Turn the film strip on', mdiFilmstrip, () => ($filmStripStore = filmStrip ? 'off' : 'on'))}
				</div>
				<div class="ken-burns" class:on={kenBurns} class:invisible={!topShown}>
					{@render round('ken-burns', kenBurns ? 'Turn Ken Burns off' : 'Turn Ken Burns on', mdiImageMove, () => ($playKenBurnsStore = kenBurns ? 'off' : 'on'))}
				</div>
				{#if !isTouchDevice}
					<div class:invisible={!topShown || !folder}>
						{@render round('show-folder', 'Folder names', mdiInformationVariant, toggleName)}
					</div>
				{/if}
				{#if mark === undefined}
					<div class="size-11"></div>
				{:else}
					<div class:invisible={!heartShown}>
						{@render round('favorite-photo', markLabel(mark, $configStore.favoriteTypes), '', changeMark, flight ? flight.before : mark, flash === 'on' && !flight, false, { opens: true, onhold: () => chooseMark(), of: $viewedPhoto.id })}
					</div>
				{/if}
				{#if canDelete}
					<div class:invisible={!trashShown}>
						{@render round('delete-photo', 'Delete this photo', '', remove, undefined, false, trash.open, { color: DELETE_RED, onhold: askFolder, of: $viewedPhoto.id })}
					</div>
				{/if}
				<div class:invisible={!topShown}>
					{@render round('close-photo', 'Close the photo', mdiClose, () => !justOpened() && close())}
				</div>
			</div>
		{/if}
		{#if others && zoom === 1 && (playMenu || shows('play'))}
			<!-- In the middle, like that of the slideshow. A click just beside the button does nothing -->
			<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
			<div
				data-control="middle"
				data-play
				class="absolute top-1/2 left-1/2 -translate-1/2 p-2 transition-opacity"
				class:opacity-0={resting && !!pointer && $playingPhotos && !playMenu}
				onclick={(event) => use(event)}
				onpointerup={() => window.clearTimeout(holdTimer)}
				onpointercancel={() => window.clearTimeout(holdTimer)}
				onpointerleave={() => window.clearTimeout(holdTimer)}
				out:fade={leave}
			>
				{#if playMenu}
					<div id="play-menu" class="absolute bottom-full left-1/2 -translate-x-1/2" transition:fade={{ duration: 100 }}>
						<PlayMenu
							transition={playTransition}
							delay={playDelay}
							ontransition={(id) => ($playTransitionStore = id)}
							ondelay={(seconds) => ($playDelayStore = String(seconds))}
						/>
					</div>
				{/if}
				<div onpointerdown={holdPlay}>
					{@render round('play-photos', $playingPhotos ? 'Pause' : 'Play the photos', $playingPhotos ? mdiPause : playPhotos, togglePlay)}
				</div>
			</div>
		{/if}
		{#if flight}
			{#key flight}
				<MarkFlight mark={flight.mark} button="favorite-photo" onland={() => (flight = undefined)} />
			{/key}
		{/if}
		{#if message}
			<p
				id="photo-message"
				role="status"
				class="pointer-events-none absolute left-1/2 w-max max-w-[90vw] -translate-x-1/2 rounded-lg bg-frame-panel px-4 py-2 text-center text-frame-panel-text"
				style="bottom: {(deletedPhotos?.isLineShown() ? 11 : 6.25) + lift}rem"
			>
				{message}
			</p>
		{/if}
	</div>
	{#if asking}
		<DeleteQuestion title={asking.title} plan={asking.plan} problem={asking.problem} word="photo" oncancel={() => (asking = undefined)} ondelete={deleteFolder} />
	{/if}
{/if}

<style>
	#photo-viewer {
		touch-action: none;
		-webkit-touch-callout: none;
	}
	.gliding {
		transition: transform var(--glide) ease-out;
	}
	/* Adds up the light of both photos, so that it doesn't get darker halfway */
	.passing {
		mix-blend-mode: plus-lighter;
	}
	.ken-burns.on :global(button),
	:global(#photo-viewer #show-folder[aria-pressed='true']),
	:global(#film-strip-button[aria-pressed='true']) {
		background: var(--primary-color);
		color: var(--secondary-color);
	}
	.zoomed {
		cursor: grab;
	}
	.dragging {
		cursor: grabbing;
	}
	.backdrop {
		background: rgb(0 0 0 / 0.88);
	}
	:global([data-theme='day']) .backdrop {
		background: rgb(247 245 240 / 0.9);
	}
</style>
