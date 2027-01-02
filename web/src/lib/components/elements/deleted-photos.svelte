<script lang="ts">
	import * as api from '$lib/index';
	import { flushSync, onMount, tick, untrack } from 'svelte';
	import { fade } from 'svelte/transition';
	import { mdiChevronDown, mdiChevronUp, mdiClose, mdiHeartMultiple, mdiMagnify, mdiMovieOpenOutline, mdiShieldCheck, mdiShieldOutline } from '@mdi/js';
	import Icon from './icon.svelte';
	import SearchList from './search-list.svelte';
	import { favoriteTypes, isEverything } from '$lib/constants/favorites';
	import { isNear } from '$lib/constants/near';
	import { goBackTo, settled } from '$lib/hooks/galleryHistory';
	import { watchMouse } from '$lib/hooks/mouseOver';
	import { configStore } from '$lib/stores/config.store';
	import { shieldPending, shieldPressed, shieldProblem } from '$lib/stores/shield.store';
	import { adminReturns, chosenFound, deleteProblem, deletingMany, fileJobRunning, fileWanted, folderWanted, galleryOpen, menuButtonShown, photoDeleted, removedPhotos, searchOpen, searchWanted, type Found, stripLift, undoLineShown, videosLeaving, videosOpen, viewedPhoto, viewedVideo, wallOpen } from '$lib/stores/viewer.store';
	import { forgetWaiting } from '$lib/hooks/deleteVideos';

	interface Props {
		/** Shows a photo that was put back with Undo */
		onundo: (photo: string) => void;
		/** Whether the symbol shows on a large photo or a video. Without it, it depends on the menu button. */
		symbol?: boolean;
		/** How much higher the line with Undo is, because the trash can below it is */
		lift?: string;
	}
	let { onundo, symbol }: Props = $props();

	const UNDO_MS = 2000; // on a large photo
	const UNDO_GALLERY_MS = 3000;
	const UNDO_MOVE_MS = 15000; // the server can still do it until folders that are empty now are removed
	const PROGRESS_MS = 500;
	const ERROR_MS = 6000;
	const COUNT_MS = 5000; // the number is asked for at most this often
	const FADE_AFTER_MS = 3000; // like the quick menu
	const LIST_FADE_MS = 30000; // with a list of names to read, or the box waiting for a text
	const FADE_MS = 2250; // the same as in the style below

	// The line with Undo
	let last: { item: string; photo: string; inGallery?: boolean; moved?: boolean } | undefined; // the photo that was just deleted, or what was moved
	let line: 'undo' | 'error' | 'job' | undefined = $state();
	let undoText = $state('');
	let undoMs = UNDO_MS;
	let job: api.Job | undefined = $state.raw(); // while many files are deleted or put back
	let stopping = $state(false);
	export const isLineShown = () => !!line;
	let error = $state('');
	let working = $state(false);
	let onLine = false;
	let lineTimer: number | undefined;

	// The symbol at the top left, and its menu: the shield, the filter and the list of deleted media
	let count = $state(0);
	// In the slideshow, a mouse has to come close to it. A finger or the Tab key shows it with the menu button.
	let mouseAway = $state(!window.matchMedia('(hover: none)').matches);
	const isTouchDevice = window.matchMedia('(hover: none) and (pointer: coarse)').matches;
	// Like the other buttons of a large photo
	const leave = $derived({ duration: isTouchDevice && symbol !== undefined ? 200 : 0 });
	const MIDDLE = 1.8; // of the symbol, in rem from both edges
	const canPutBack = $derived(count > 0 && $shieldPending === undefined);

	const shield = $derived($shieldPending ?? !!$configStore.defaultOnly);
	const hasShield = $derived(!!$configStore.defaultSource || shield);
	const types = $derived(favoriteTypes($configStore));
	let wanted: string[] | undefined = $state.raw(); // the filter, until it is saved
	const filter = $derived(wanted ?? $configStore.favoriteFilter ?? []);
	const everything = $derived(types.length > 1 && isEverything(filter, $configStore));

	const forWall = $derived($wallOpen && !$galleryOpen && !!$configStore.hasVideos);
	let videosWanted: boolean | undefined = $state(); // the switch for its videos, until it is saved

	// Only the types that something here has are listed
	const videosHere = $derived($galleryOpen && $videosOpen);
	const bothHere = $derived(forWall && (videosWanted ?? !!$configStore.wallVideos)); // on the Picture Wall
	const place = $derived(`${videosHere} ${bothHere} ${shield} ${$configStore.defaultSource} ${$configStore.defaultVideoSource} ${$configStore.photoSources} ${$configStore.videoSources}`);
	let there: { place: string; types: string[] } | undefined = $state.raw();
	const typesThere = $derived(there?.place === place ? there.types : undefined);
	// Those that nothing here has filter nothing
	// Outside of the photo and video folders, it is always in all folders
	const inFolders = $derived($galleryOpen && !$viewedPhoto && !$viewedVideo);
	const everythingName = $derived(inFolders ? 'Everything Marked in Folder' : 'Everything Marked');
	const names = $derived(everything && typesThere?.length !== 0 ? (inFolders && $configStore.favoritesFlat ? 'Everything Marked in All Folders' : everythingName) : types.filter(({ id }) => filter.includes(id) && (typesThere?.includes(id) ?? true)).map(({ name }) => name).join(', '));
	const listedTypes = $derived(types.filter(({ id }) => typesThere?.includes(id)));
	const symbolVisible = $derived(symbol ?? ($menuButtonShown && ($galleryOpen || !mouseAway)));
	let filterProblem = $state('');
	let everywhereWanted: boolean | undefined = $state(); // until it is saved
	const everywhere = $derived(everywhereWanted ?? !!$configStore.favoritesFlat);
	let videosProblem = $state('');

	// Asked for with the button already, so that the menu opens with the right list
	$effect(() => {
		if (types.length && (open || symbolVisible) && $shieldPending === undefined) updateTypes(place, bothHere ? [false, true] : [videosHere]);
	});

	// The sources that are on at the admin page. Turning one off here is for all screens.
	let sources: { photos: api.SourceChoice[]; videos: api.SourceChoice[] } = $state.raw({ photos: [], videos: [] });
	let sourcesOpen = $state(false);
	let sourcesProblem = $state('');
	let sourcesWaiting = 0; // switches that aren't saved yet
	let sourcesSaving: Promise<unknown> = Promise.resolve(); // one after the other
	const sourceLists = $derived([
		// The only one has to stay on
		{ title: 'Photos', videos: false, items: sources.photos.length > 1 ? sources.photos : [] },
		{ title: 'Videos', videos: true, items: sources.videos }
	].filter(({ items }) => !shield && items.length));
	const sourcesListed = $derived(sourceLists.flatMap(({ items }) => items));
	const sourcesOff = $derived(sourcesListed.filter(({ on }) => !on).length);
	// For the symbol, which also tells that sources are off
	const filterLabel = $derived([names, sourcesOff && `${sourcesOff} source${sourcesOff === 1 ? '' : 's'} off`].filter(Boolean).join(', '));

	$effect(() => {
		void [$configStore.photoSources, $configStore.videoSources];
		if ((open || symbolVisible) && !shield && $shieldPending === undefined) untrack(updateSources);
	});

	async function updateSources() {
		if (sourcesWaiting) return; // the last of them does this
		try {
			const now = await api.getSources();
			if (!sourcesWaiting) sources = now;
		} catch (err) {
			console.warn('Could not find out which sources there are:', err);
		}
	}

	function toggleSource({ name, on }: api.SourceChoice, videos: boolean) {
		onActivity();
		sourcesProblem = '';
		const kind = videos ? 'videos' : 'photos';
		sources = { ...sources, [kind]: sources[kind].map((x) => (x.name === name ? { name, on: !on } : x)) };
		sourcesWaiting++;
		sourcesSaving = sourcesSaving.then(async () => {
			let config: Awaited<ReturnType<typeof api.turnSource>> | undefined;
			try {
				config = await api.turnSource(name, !on, videos);
			} catch (err) {
				sourcesProblem = `Not saved. ${(err as Error).message}`;
			}
			if (--sourcesWaiting) return;
			// Only after the last one, so that not each of them starts the slideshow over
			try {
				configStore.ps(config ?? (await api.saveDeviceSettings({})));
			} catch (err) {
				console.warn(err);
			}
			updateSources();
		});
	}

	async function toggleSources() {
		onActivity();
		sourcesOpen = !sourcesOpen;
		if (!sourcesOpen) return;
		sourcesProblem = '';
		await tick();
		root.querySelector('#sources-list')?.scrollIntoView({ block: 'nearest' });
	}

	let typesAsked = 0;
	async function updateTypes(place: string, kinds: boolean[]) {
		const current = ++typesAsked;
		let found: string[] | undefined;
		try {
			found = (await Promise.all(kinds.map(api.getTypesThere))).flat();
		} catch (err) {
			console.warn('Could not find out which types there are:', err);
		}
		if (current !== typesAsked) return;
		// Without an answer, it is better to list too many
		if (found || untrack(() => !typesThere)) there = { place, types: found ?? $configStore.favoriteTypes ?? [] };
	}

	// The box for searching. A list below it shows the first names that it finds, and the gallery all of them.
	let text = $state('');
	const searchLabel = $derived($configStore.hasVideos ? 'Search photos and videos' : 'Search photos and folders');
	let focused = false;
	let typing = $state(false); // something was typed, and the menu doesn't fade until the box is left
	const LIVE_FROM = 3; // characters, from which on the list shows while typing
	const LIVE_MS = 200; // after the last key
	let listed = $state(''); // the text that the list is for
	let liveTimer: number | undefined;
	// On a phone, there is only room for the box and the results beside the keyboard
	const compact = $derived((typing || !!listed) && isTouchDevice);
	let visibleHeight = $state(window.innerHeight); // above the keyboard

	onMount(() => {
		const view = window.visualViewport;
		const measure = () => (visibleHeight = view?.height ?? window.innerHeight);
		measure();
		view?.addEventListener('resize', measure);
		return () => view?.removeEventListener('resize', measure);
	});

	function onText() {
		typing = true;
		onActivity();
		window.clearTimeout(liveTimer);
		liveTimer = window.setTimeout(searchLive, LIVE_MS);
	}

	function searchLive() {
		const wanted = text.trim();
		listed = wanted.length >= LIVE_FROM ? wanted : '';
	}

	/** A photo or video opens over what is on screen, and a folder in the gallery, at its real place */
	async function choose(found: Found) {
		const search = api.searchId(listed);
		close();
		if (!found.folder) return ($fileWanted = { found, search });
		await closeViewed();
		if ($galleryOpen && $videosOpen !== found.video) await goBackTo(1);
		$videosOpen = found.video;
		$folderWanted = { id: found.id, video: found.video };
		$galleryOpen = true;
	}

	/** Opens the gallery with all results */
	async function showFound(wanted: string) {
		close();
		await closeViewed();
		$searchWanted = wanted;
		$galleryOpen = true;
	}

	/** Without going back to what was open before. Its entry in the history has to be gone before the gallery opens. */
	async function closeViewed() {
		$chosenFound = $fileWanted = $viewedPhoto = $viewedVideo = undefined;
		await settled();
	}

	function onSearch(event: SubmitEvent) {
		event.preventDefault();
		const wanted = text.trim();
		if (wanted) showFound(wanted);
	}

	function onFocus(event: FocusEvent) {
		focused = event.type === 'focus';
		if (!focused) typing = false;
		onActivity();
	}
	let savingFilter = false;

	async function toggleVideos() {
		onActivity();
		videosProblem = '';
		videosWanted = !(videosWanted ?? $configStore.wallVideos);
		try {
			configStore.ps(await api.saveDeviceSettings({ wallVideos: videosWanted }));
		} catch (err) {
			videosProblem = `Not saved. ${(err as Error).message}`;
		}
		videosWanted = undefined;
	}

	async function toggleType(type: string) {
		onActivity();
		filterProblem = '';
		// Those that don't show in the menu are turned off too, or they would filter once something gets that mark
		saveFilter(listedTypes.map(({ id }) => id).filter((id) => filter.includes(id) !== (id === type)));
	}

	/** In the folders, whether everything of the filter shows in one list, or only what is in the open folder */
	async function toggleEverywhere() {
		onActivity();
		filterProblem = '';
		everywhereWanted = !everywhere;
		try {
			configStore.ps(await api.saveDeviceSettings({ favoritesFlat: everywhereWanted }));
		} catch (err) {
			filterProblem = `Not saved. ${(err as Error).message}`;
		}
		everywhereWanted = undefined;
	}

	function toggleEverything() {
		onActivity();
		filterProblem = '';
		saveFilter(everything ? [] : types.map(({ id }) => id));
	}

	async function saveFilter(next: string[]) {
		wanted = next;
		if (savingFilter) return;
		savingFilter = true;
		try {
			// Again if another one was pressed meanwhile
			for (let saved; wanted && saved !== wanted; ) {
				saved = wanted;
				const config = await api.saveDeviceSettings({ favoriteFilter: saved });
				if (saved === wanted) configStore.ps(config);
			}
		} catch (err) {
			filterProblem = `Not saved. ${(err as Error).message}`;
		} finally {
			wanted = undefined;
			savingFilter = false;
		}
	}

	function onPointer(event: PointerEvent) {
		if (event.pointerType === 'touch') return (mouseAway = false);
		const middle = MIDDLE * parseFloat(getComputedStyle(document.documentElement).fontSize);
		mouseAway = !isNear(event.clientX - middle, event.clientY - middle);
	}

	function onTab(event: KeyboardEvent) {
		if (event.key === 'Tab') mouseAway = false;
	}
	let countedAt = -Infinity;
	let open = $state(false);
	let listOpen = $state(false); // the deleted media, at the end of the menu
	let items: api.DeletedPhoto[] = $state.raw([]);
	let problem = $state('');
	let fading = $state(false);
	let fadeTimer: number | undefined;
	let root: HTMLElement;

	/** After each delete. `total` is how many can be put back. */
	export function deleted(item: string, photo: string, total: number) {
		last = { item, photo };
		undoText = 'Photo deleted';
		undoMs = UNDO_MS;
		showLine('undo', undoMs);
		count = total;
		if (open && listOpen) load();
	}

	$effect(() => {
		const now = $photoDeleted;
		if (!now) return;
		untrack(() => {
			$photoDeleted = undefined;
			deleted(now.item, now.photo, now.count);
			last = { item: now.item, photo: now.photo, inGallery: true };
			undoMs = UNDO_GALLERY_MS;
			showLine('undo', undoMs);
		});
	});

	$effect(() => undoLineShown.set(!!line));

	const files = (number: number, videos = false) =>
		`${number.toLocaleString()} ${videos ? 'video' : 'file'}${number === 1 ? '' : 's'}`;

	/** Videos can be large, so it shows how much of them is done */
	const progress = ({ kind, done, failed, total, videos, size, copied }: api.Job) => {
		const percent = `${Math.min(99, Math.floor((100 * copied) / (size || 1)))}%`;
		if (videos && total === 1) return percent;
		return `${(done + failed).toLocaleString()} of ${files(total, videos)}${videos || kind === 'move' || kind === 'unmove' ? (size ? `, ${percent}` : '') : ''}`;
	};

	/** Shows how far it is until it ends, and returns the end. The server goes on also without this. */
	async function follow(started: api.Job) {
		$fileJobRunning = true;
		try {
			return await followToEnd(started);
		} finally {
			$fileJobRunning = false;
		}
	}

	async function followToEnd(started: api.Job) {
		let now = started;
		stopping = false;
		for (let missed = 0; now.running; ) {
			job = now;
			line = 'job';
			window.clearTimeout(lineTimer);
			await new Promise((resolve) => window.setTimeout(resolve, PROGRESS_MS));
			try {
				now = await api.getJob();
				missed = 0;
			} catch (err) {
				if (++missed < 10) continue;
				job = undefined;
				hideLine();
				throw err;
			}
			if (now.id !== started.id) break; // another screen has started one meanwhile
		}
		job = undefined;
		hideLine();
		count = now.count;
		const ids = new Set(now.id === started.id ? now.photos : []);
		if (now.videos) {
			// Those that were deleted don't come back until they are put back
			if (now.kind === 'undelete') $videosLeaving = new Set([...$videosLeaving].filter((id) => !ids.has(id)));
			else if (now.id === started.id && now.done < now.total) {
				$videosLeaving = new Set([...$videosLeaving].filter((id) => ids.has(id)));
				forgetWaiting();
			}
		}
		if (now.arrived) {
			// With their new ids, they are like other photos
			const arrived = new Set(now.id === started.id ? now.arrived : []);
			$videosLeaving = new Set([...$videosLeaving].filter((id) => !arrived.has(id)));
			$removedPhotos = new Set([...$removedPhotos, ...ids].filter((id) => !arrived.has(id)));
			return now;
		}
		$removedPhotos =
			now.kind === 'delete'
				? new Set([...$removedPhotos, ...ids])
				: new Set([...$removedPhotos].filter((id) => !ids.has(id)));
		if (open && listOpen) load();
		return now;
	}

	const failures = ({ failed, reason, kind, videos }: api.Job) =>
		failed ? ` ${files(failed, videos)} ${kind === 'undelete' ? 'could not be put back' : 'stayed in place'}. ${reason}.`.replace('..', '.') : '';

	$effect(() => {
		const why = $deleteProblem;
		if (!why) return;
		untrack(() => {
			$deleteProblem = '';
			error = why;
			showLine('error', ERROR_MS);
		});
	});

	$effect(() => {
		const started = $deletingMany;
		if (started) untrack(() => followDelete(started));
	});

	async function followDelete(started: api.Job) {
		$deletingMany = undefined;
		try {
			const ended = await follow(started);
			if (ended.arrived) {
				if (!ended.done) {
					error = ended.reason || 'Stopped. Nothing was moved.';
					return showLine('error', ERROR_MS);
				}
				const stopped = !ended.failed && ended.done < ended.total ? ' Stopped before the end.' : '';
				last = { item: ended.item, photo: '', moved: true };
				undoText = `${ended.kind === 'rename' ? 'Renamed' : 'Moved'} to ${ended.label?.replaceAll('/', ' / ')}.${failures(ended) || stopped}`;
				if (!ended.failed && ended.reason) undoText += ` ${ended.reason}.`;
				undoMs = UNDO_MOVE_MS;
				return showLine('undo', undoMs);
			}
			if (!ended.done) {
				error = ended.reason || (ended.videos ? 'Stopped. No video was deleted.' : 'Nothing was deleted.');
				return showLine('error', ERROR_MS);
			}
			last = { item: ended.item, photo: '' };
			undoText = ended.videos && ended.total === 1 ? 'Video deleted' : `${files(ended.done, ended.videos)} deleted.${failures(ended)}`;
			undoMs = UNDO_GALLERY_MS;
			showLine('undo', undoMs);
		} catch (err) {
			error = (err as Error).message;
			showLine('error', ERROR_MS);
		}
	}

	function showLine(what: typeof line, duration: number) {
		line = what;
		window.clearTimeout(lineTimer);
		// It can't disappear just before a click
		if (!onLine) lineTimer = window.setTimeout(() => (line = undefined), duration);
	}

	function onLineHover(event: PointerEvent) {
		onLine = event.type === 'pointerenter' && event.pointerType !== 'touch';
		if (line && line !== 'job') showLine(line, line === 'undo' ? undoMs : ERROR_MS);
	}

	function hideLine() {
		line = undefined;
		onLine = false;
		window.clearTimeout(lineTimer);
	}

	// Another screen or the admin page may have changed it
	$effect(() => {
		if ((symbol || $menuButtonShown) && $shieldPending === undefined) updateCount();
	});

	async function updateCount() {
		if (performance.now() - countedAt < COUNT_MS) return;
		countedAt = performance.now();
		try {
			const current = shieldChanges;
			const total = await api.countDeletedPhotos();
			if (current !== shieldChanges) return;
			if (total === undefined) countedAt = Infinity; // not signed in, until the admin page was open
			count = total ?? 0;
		} catch (err) {
			console.warn('Could not count the deleted media:', err);
		}
	}

	$effect(() => {
		if ($adminReturns) countedAt = -Infinity;
	});

	async function putBack(item: string) {
		const answer = await api.undeletePhoto(item);
		if ('kind' in answer) {
			const ended = await follow(answer);
			if (ended.failed || ended.done < ended.total)
				throw new Error(`${files(ended.done, ended.videos)} put back.${failures(ended)} The rest is still in the list.`);
			items = items.filter(({ id }) => id !== item);
			return '';
		}
		const { photo, count: total } = answer;
		$removedPhotos = new Set([...$removedPhotos].filter((id) => id !== photo));
		count = total;
		items = items.filter(({ id }) => id !== item);
		if (last?.item === item && line === 'undo') hideLine();
		return photo;
	}

	async function moveBack(item: string) {
		const ended = await follow(await api.undoMove(item));
		if (ended.failed || ended.done < ended.total) throw new Error(`${files(ended.done, ended.videos)} moved back.${failures(ended)}`);
		return '';
	}

	async function undo() {
		if (!last || working) return;
		const { item, inGallery, moved } = last;
		working = true;
		window.clearTimeout(lineTimer);
		try {
			const photo = await (moved ? moveBack(item) : putBack(item));
			if (last.item === item) hideLine();
			if (photo && !inGallery) onundo(photo);
		} catch (err) {
			error = (err as Error).message;
			showLine('error', ERROR_MS);
		} finally {
			working = false;
		}
	}

	async function undelete(item: string) {
		onActivity();
		if (working) return;
		working = true;
		problem = '';
		try {
			await putBack(item);
		} catch (err) {
			problem = (err as Error).message;
		} finally {
			working = false;
			onActivity();
		}
	}

	async function load() {
		const current = shieldChanges;
		try {
			const answer = await api.getDeletedPhotos();
			if (current !== shieldChanges) return;
			items = answer;
			count = items.length;
		} catch (err) {
			if (current === shieldChanges) problem = (err as Error).message;
		}
	}

	function toggle() {
		if (open) return close();
		problem = filterProblem = sourcesProblem = '';
		listOpen = sourcesOpen = false;
		items = [];
		text = api.searchText($searchOpen);
		// Over a photo or a video, a new search begins
		if ($viewedPhoto || $viewedVideo) text = '';
		focusBefore = document.activeElement;
		open = true;
		flushSync(); // an iPhone only shows its keyboard if the box gets the focus during the tap
		const box = root.querySelector<HTMLInputElement>('#search-text');
		box?.focus({ preventScroll: true });
		box?.select();
		onActivity();
	}

	async function toggleList() {
		onActivity();
		listOpen = !listOpen;
		if (!listOpen) return;
		problem = '';
		await load();
		await tick();
		root.querySelector('#deleted-list')?.scrollIntoView({ block: 'nearest' });
	}

	let focusBefore: Element | null = null;

	function close() {
		// So that the keys scroll the gallery again
		if (open && root.contains(document.activeElement)) (focusBefore as HTMLElement | null)?.focus?.({ preventScroll: true });
		open = fading = focused = typing = false;
		listed = '';
		window.clearTimeout(liveTimer);
		window.clearTimeout(fadeTimer);
	}

	function onActivity() {
		fading = false;
		window.clearTimeout(fadeTimer);
		if (!open || mouseOver || typing) return;
		fadeTimer = window.setTimeout(() => {
			fading = true;
			fadeTimer = window.setTimeout(close, FADE_MS);
		}, listed || focused ? LIST_FADE_MS : FADE_AFTER_MS);
	}

	// The list stays while the mouse is on it or on its button
	let mouseOver = false;
	function onMouseOver(over: boolean) {
		mouseOver = over;
		onActivity();
	}

	// Chrome also reports movement when only the photos under the pointer change
	let mouseAt = '';
	function onPointerMove(event: PointerEvent) {
		const at = `${event.screenX},${event.screenY}`;
		if (at !== mouseAt) onActivity();
		mouseAt = at;
	}

	// The previews need the session of the admin page, so they can't be plain addresses. Each loads
	// when it is about to be seen.
	function preview(image: HTMLImageElement, id: string) {
		let url = '';
		let gone = false;
		const observer = new IntersectionObserver(
			async ([entry]) => {
				if (!entry.isIntersecting) return;
				observer.disconnect();
				const blob = await api.getDeletedPreview(id).catch(() => undefined);
				if (!blob || gone) return;
				image.src = url = URL.createObjectURL(blob);
			},
			{ root: image.closest('#filter-menu'), rootMargin: '200px' }
		);
		observer.observe(image);
		return {
			destroy() {
				gone = true;
				observer.disconnect();
				if (url) URL.revokeObjectURL(url);
			}
		};
	}

	// The shield decides what is in the list, so an answer from before it has changed no longer counts
	let shieldChanges = 0;
	$effect(() => {
		if ($shieldPending === undefined) {
			if (untrack(() => open && listOpen)) load();
			return;
		}
		shieldChanges++;
		if (untrack(() => line) !== 'job') hideLine();
		items = [];
		text = listed = '';
		window.clearTimeout(liveTimer);
		count = 0;
		countedAt = -Infinity;
	});

	// A press outside of the open list, or on the fading one, does nothing else
	let ignoreClick = false;

	function onPress(event: PointerEvent) {
		ignoreClick = false;
		if (!open || event.button) return;
		if (!root.contains(event.target as Node)) {
			ignoreClick = true;
			close();
		} else if (fading) {
			ignoreClick = true;
			onActivity();
		}
	}

	function onClick(event: MouseEvent) {
		if (ignoreClick) {
			event.preventDefault();
			event.stopPropagation();
		}
		ignoreClick = false;
	}

	function onKey(event: KeyboardEvent) {
		if (!open || event.key !== 'Escape') return;
		event.stopImmediatePropagation(); // the photo behind it stays open
		close();
	}

	// The Alt key opens and closes the menu when it is let go, unless anything else was done while it was down
	let altAlone = false;
	const notAlone = () => (altAlone = false);

	function onAltDown(event: KeyboardEvent) {
		if (event.key !== 'Alt') return notAlone();
		if (!event.repeat) {
			altAlone =
				!event.ctrlKey && !event.shiftKey && !event.metaKey && !document.querySelector('dialog[open]');
		}
		if (altAlone) event.preventDefault(); // else some browsers go to their own menu
	}

	function onAltUp(event: KeyboardEvent) {
		if (event.key !== 'Alt' || !altAlone) return;
		altAlone = false;
		event.preventDefault();
		if (!open && !canPutBack) updateCount(); // it may not have been asked for yet
		toggle();
	}

	onMount(() => {
		const others = ['pointerdown', 'wheel', 'blur'];
		for (const name of others) window.addEventListener(name, notAlone, { capture: true, passive: true });
		window.addEventListener('keydown', onAltDown, true);
		window.addEventListener('keyup', onAltUp, true);
		window.addEventListener('pointerdown', onPress, true);
		window.addEventListener('click', onClick, true);
		window.addEventListener('keydown', onKey, true);
		const inList = (element: Element) => !!element.closest('#filter-menu, #filter-button');
		const stopWatching = watchMouse(inList, onMouseOver);
		return () => {
			stopWatching();
			for (const name of others) window.removeEventListener(name, notAlone, true);
			window.removeEventListener('keydown', onAltDown, true);
			window.removeEventListener('keyup', onAltUp, true);
			window.removeEventListener('pointerdown', onPress, true);
			window.removeEventListener('click', onClick, true);
			window.removeEventListener('keydown', onKey, true);
			for (const timer of [lineTimer, fadeTimer, liveTimer]) window.clearTimeout(timer);
		};
	});

	// Buttons don't take the focus, so that the space bar stays for the photos
	const keepFocus = (event: MouseEvent) => event.preventDefault();
</script>

<svelte:window onpointermovecapture={onPointer} onpointerdowncapture={onPointer} onkeydowncapture={onTab} />

<!-- Clicks and swipes in here are not for the slideshow -->
<div bind:this={root} data-quick-settings data-deleted-photos>
	{#if line}
		<div
			id="undo-line"
			role="status"
			class:in-gallery={$galleryOpen && !$viewedPhoto && !$viewedVideo}
			style:--lift="{$viewedVideo ? 4.5 : $stripLift}rem"
			class="fixed left-1/2 z-1150 flex w-max max-w-[calc(100vw-2rem)] -translate-x-1/2 items-center gap-4 rounded-lg px-4 py-1"
			onpointerenter={onLineHover}
			onpointerleave={onLineHover}
		>
			{#if line === 'undo'}
				<span class="py-2">{undoText}</span>
				<button type="button" class="undo" disabled={working} onmousedown={keepFocus} onclick={undo}>Undo</button>
			{:else if line === 'job' && job}
				<span class="py-2">
					{{ delete: 'Deleting', move: 'Moving', rename: 'Renaming', unmove: 'Moving back' }[job.kind as string] ?? 'Putting back'}: {progress(job)}
				</span>
				<button
					type="button"
					class="undo"
					disabled={stopping}
					onmousedown={keepFocus}
					onclick={() => {
						stopping = true;
						if (job) api.stopJob(job.id).catch(() => (stopping = false));
					}}
				>
					{stopping ? 'Stopping' : 'Stop'}
				</button>
			{:else}
				<span class="py-2">{error}</span>
			{/if}
		</div>
	{/if}

	{#if symbolVisible || open}
		<button
			type="button"
			id="filter-button"
			class="fixed top-3 left-3 z-1150 grid size-[2.1rem] cursor-pointer place-items-center rounded-lg bg-frame-secondary/50 text-frame-primary before:absolute before:-inset-[0.45rem] hover:bg-frame-secondary/80 pointer-coarse:before:-inset-[0.6rem]"
			aria-label={open ? 'Close the filter menu' : filterLabel ? `Filter: ${filterLabel}` : 'Filter menu'}
			aria-expanded={open}
			title={filterLabel ? `Filter: ${filterLabel}` : 'Filter menu'}
			onmousedown={keepFocus}
			onclick={toggle}
			out:fade={leave}
		>
			<Icon path={open ? mdiClose : mdiMagnify} size="1.4rem" ariaHidden />
			{#if filterLabel && !open}<span class="dot"></span>{/if}
		</button>
	{/if}

	{#if open}
		<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
		<div
			id="filter-menu"
			role="dialog"
			aria-label="Filter"
			tabindex="-1"
			class:fading
			class:compact
			style:max-height={isTouchDevice && !compact ? `calc((${visibleHeight}px - 5rem) / var(--scale))` : undefined}
			class="fixed top-16 left-3 z-1150 max-h-[calc(100dvh-5rem)] flex w-96 max-w-[calc(100vw-1.5rem)] flex-col gap-4 overflow-y-auto overscroll-contain rounded-xl bg-frame-panel/75 backdrop-blur-[10px] p-4 text-frame-panel-text shadow-2xl"
			onpointermove={onPointerMove}
			onscroll={onActivity}
			onwheel={onActivity}
		>
			<div class="flex gap-2">
			{#if hasShield}
				<button
					type="button"
					id="shield"
					role="switch"
					aria-checked={shield}
					aria-label="Only show default source"
					title="Only show default source"
					onmousedown={keepFocus}
					onclick={() => {
						onActivity();
						$shieldPressed = true;
					}}
				>
					<Icon path={shield ? mdiShieldCheck : mdiShieldOutline} size="1.6rem" ariaHidden />
				</button>
			{/if}
			<form role="search" onsubmit={onSearch}>
				<input
					type="search"
					id="search-text"
					bind:value={text}
					maxlength="200"
					autocomplete="off"
					autocapitalize="off"
					spellcheck="false"
					enterkeyhint="search"
					aria-label={searchLabel}
					placeholder={searchLabel}
					onfocus={onFocus}
					onblur={onFocus}
					oninput={onText}
				/>
				<button type="submit" aria-label="Search" title="Search" disabled={!text.trim()} onmousedown={keepFocus}>
					<Icon path={mdiMagnify} size="1.4rem" ariaHidden />
				</button>
			</form>
			</div>
			{#if listed}
				<div id="found" class="overflow-y-auto overscroll-contain" style="max-height: calc({visibleHeight}px - {compact ? 4.5 : 10.5}rem)" onscroll={onActivity}>
					<SearchList search={api.searchId(listed)} onchoose={choose} onall={() => showFound(listed)} />
				</div>
			{/if}
			{#if hasShield && $shieldProblem}<p role="alert" class="text-sm font-semibold">{$shieldProblem}</p>{/if}
			{#if forWall && !compact && !listed}
			<div>
				<button
					type="button"
					id="wall-videos"
					class="switch"
					role="switch"
					aria-checked={videosWanted ?? !!$configStore.wallVideos}
					onmousedown={keepFocus}
					onclick={toggleVideos}
				>
					<Icon path={mdiMovieOpenOutline} size="1.6rem" class="flex-none" ariaHidden />
					<span class="flex-auto">Include videos</span>
					<span class="track"></span>
				</button>
				{#if videosProblem}<p role="alert" class="mt-2 text-sm font-semibold">{videosProblem}</p>{/if}
			</div>
			{/if}
			{#if listedTypes.length && !compact && !listed}
			<div>
			<h2 class="text-lg font-semibold">Show only</h2>
			<div class="mt-2 flex flex-col gap-2">
				{#if types.length > 1}
					<button
						type="button"
						id="everything-marked"
						class="switch"
						role="switch"
						aria-checked={everything}
						onmousedown={keepFocus}
						onclick={toggleEverything}
					>
						<Icon path={mdiHeartMultiple} size="1.6rem" class="flex-none" ariaHidden />
						<span class="flex-auto">{everythingName}</span>
						<span class="track"></span>
					</button>
				{/if}
				{#if inFolders && names}
					<button
						type="button"
						id="everywhere"
						class="switch small"
						role="switch"
						aria-checked={everywhere}
						onmousedown={keepFocus}
						onclick={toggleEverywhere}
					>
						<span class="flex-auto">{types.length > 1 ? '... in All Folders' : 'Marked in All Folders'}</span>
						<span class="track"></span>
					</button>
				{/if}
				{#each listedTypes as { id, name, icon } (id)}
					<button
						type="button"
						class="switch"
						role="switch"
						data-type={id}
						aria-checked={filter.includes(id)}
						onmousedown={keepFocus}
						onclick={() => toggleType(id)}
					>
						<Icon path={icon} size="1.6rem" class="flex-none" ariaHidden />
						<span class="flex-auto">{name}</span>
						<span class="track"></span>
					</button>
				{/each}
			</div>
			<p id="filter-hint" role="status" class="mt-2 text-sm opacity-75">
				{#if !names}
					All are off, so everything shows. These switches are for all screens.
				{:else if $galleryOpen}
					{everywhere ? 'Shows what is marked in all folders.' : 'Shows what is marked on the open page.'} The slideshow and the Picture Wall use the same types, on all screens.
				{:else}
					Only what is marked with these shows here, in the folders and {$wallOpen ? 'in the slideshow' : 'on the Picture Wall'}, on all screens.
				{/if}
			</p>
			{#if filterProblem}<p role="alert" class="mt-2 text-sm font-semibold">{filterProblem}</p>{/if}
			</div>
			{/if}
			{#if sourceLists.length && !compact && !listed}
			<div id="sources">
			<button type="button" class="switch" aria-expanded={sourcesOpen} onmousedown={keepFocus} onclick={toggleSources}>
				<span class="flex-auto">Sources{sourcesOff ? ` (${sourcesOff} off)` : ''}</span>
				<Icon path={sourcesOpen ? mdiChevronUp : mdiChevronDown} size="1.6rem" class="flex-none" ariaHidden />
			</button>
			{#if sourcesOpen}
			<div id="sources-list">
				{#if sourcesProblem}<p role="alert" class="mt-2 text-sm font-semibold">{sourcesProblem}</p>{/if}
				{#each sourceLists as { title, videos, items } (title)}
					<h3 class="mt-2 text-sm opacity-75" id="sources-{title}">{title}</h3>
					<div class="mt-1 flex flex-col gap-2" role="group" aria-labelledby="sources-{title}">
					{#each items as source (source.name)}
						<button
							type="button"
							class="switch"
							role="switch"
							aria-checked={source.on}
							onmousedown={keepFocus}
							onclick={() => toggleSource(source, videos)}
						>
							<span class="min-w-0 flex-auto wrap-anywhere">{source.name}</span>
							<span class="track"></span>
						</button>
					{/each}
					</div>
				{/each}
				<p class="mt-2 text-sm opacity-75">These switches are for all screens.</p>
			</div>
			{/if}
			</div>
			{/if}
			{#if (canPutBack || (listOpen && problem)) && !compact && !listed}
			<div id="deleted-photos">
			<button type="button" class="switch" aria-expanded={listOpen} onmousedown={keepFocus} onclick={toggleList}>
				<span class="flex-auto">Deleted media ({count.toLocaleString()})</span>
				<Icon path={listOpen ? mdiChevronUp : mdiChevronDown} size="1.6rem" class="flex-none" ariaHidden />
			</button>
			{#if listOpen}
			<div id="deleted-list">
			{#if problem}<p role="alert" class="mt-2 text-sm font-semibold">{problem}</p>{/if}
			<ul class="mt-2 flex flex-col gap-2">
				{#each items as { id, name, folder, files: number } (id)}
					<li class="flex items-center gap-3">
						<img class="preview" use:preview={id} alt="" draggable="false" />
						<span class="min-w-0 flex-auto">
							<span class="block truncate" title={name}>{name}</span>
							<span class="block truncate text-sm opacity-75" title={folder}>{number > 1 ? `${files(number)} in ` : ''}{folder}</span>
						</span>
						<button
							type="button"
							class="undelete"
							aria-label="Undelete {name}"
							disabled={working}
							onmousedown={keepFocus}
							onclick={() => undelete(id)}
						>
							Undelete
						</button>
					</li>
				{/each}
			</ul>
			</div>
			{/if}
			</div>
			{/if}
		</div>
	{/if}
</div>

<style>
	.fading {
		opacity: 0;
		transition: opacity 2.25s linear;
	}
	#filter-menu {
		--scale: 1;
		touch-action: pan-y;
	}
	/* Over the bar at the top, beside the button that closes it */
	#filter-menu.compact {
		top: 0.4rem;
		right: 0.5rem;
		left: 3.2rem;
		width: auto;
		padding: 0.15rem;
	}
	form {
		position: relative;
		flex: 1;
		min-width: 0;
	}
	/* At least 16px, or an iPhone zooms the page in */
	#search-text {
		width: 100%;
		height: 2.75rem;
		padding: 0 3rem 0 0.75rem;
		border: 0;
		border-radius: 0.5rem;
		outline-offset: -2px;
		appearance: none;
		background: color-mix(in srgb, currentColor 14%, transparent);
		color: inherit;
		font-size: max(1rem, 16px);
	}
	#search-text::placeholder {
		color: inherit;
		opacity: 0.65;
	}
	#search-text:focus {
		outline: 2px solid currentColor;
	}
	#search-text::-webkit-search-cancel-button {
		display: none;
	}
	form button {
		position: absolute;
		inset: 0 0 0 auto;
		display: grid;
		place-items: center;
		width: 2.75rem;
		cursor: pointer;
	}
	form button:disabled {
		cursor: default;
		opacity: 0.5;
	}
	/* Phones, upright or sideways: everything in it at 70%, in the same place. Not while typing. */
	@media (pointer: coarse) and (max-width: 599px), (pointer: coarse) and (max-height: 599px) {
		#filter-menu:not(.compact) {
			--scale: 0.7;
			top: calc(4rem / var(--scale));
			left: calc(0.75rem / var(--scale));
			max-width: calc((100vw - 1.5rem) / var(--scale));
			max-height: calc((100dvh - 5rem) / var(--scale));
			zoom: var(--scale);
		}
		/* What is typed is still 16px on the screen */
		#filter-menu:not(.compact) #search-text {
			font-size: calc(16px / var(--scale));
		}
		#filter-menu:not(.compact) #search-text::placeholder {
			font-size: 1rem;
		}
	}
	.switch {
		display: flex;
		align-items: center;
		gap: 0.75rem;
		width: 100%;
		min-height: 2.75rem;
		padding: 0.35rem 0.75rem;
		border-radius: 0.5rem;
		text-align: left;
		cursor: pointer;
		background: color-mix(in srgb, currentColor 14%, transparent);
	}
	.switch.small {
		width: auto;
		min-height: 2.25rem;
		margin-left: 2.35rem;
		padding-block: 0.2rem;
		font-size: 0.875rem;
	}
	.small .track {
		scale: 0.85;
		transform-origin: right;
	}
	#shield {
		display: grid;
		flex: none;
		place-items: center;
		width: 2.75rem;
		height: 2.75rem;
		border-radius: 0.5rem;
		cursor: pointer;
		background: color-mix(in srgb, currentColor 14%, transparent);
	}
	#shield[aria-checked='false'] {
		background: #8e3b3b;
		color: #fff;
	}
	.track {
		position: relative;
		flex: none;
		width: 2.4rem;
		height: 1.35rem;
		border-radius: 1rem;
		background: color-mix(in srgb, currentColor 30%, transparent);
	}
	.track::after {
		position: absolute;
		top: 0.2rem;
		left: 0.2rem;
		width: 0.95rem;
		height: 0.95rem;
		border-radius: 50%;
		background: var(--panel-text-color);
		content: '';
		transition: translate 0.15s;
	}
	[aria-checked='true'] .track {
		background: var(--panel-accent-color);
	}
	[aria-checked='true'] .track::after {
		background: var(--panel-color);
		translate: 1.05rem;
	}
	.dot {
		position: absolute;
		top: -0.15rem;
		right: -0.15rem;
		width: 0.65rem;
		height: 0.65rem;
		border-radius: 50%;
		background: var(--panel-text-color);
		box-shadow: 0 0 0 1px var(--panel-color);
	}
	/* Above the names of a large photo's folders, and the controls of a video */
	#undo-line {
		bottom: calc(6.5rem + var(--lift));
		background: rgb(0 0 0 / 80%);
		color: #fff;
		text-shadow: 0 0 3px rgb(0 0 0 / 80%);
	}
	/* Below the controls, which stay usable while many files are deleted */
	#undo-line.in-gallery {
		bottom: 1.5rem;
	}
	.undo {
		padding: 0.5rem;
		font-weight: 600;
		cursor: pointer;
		text-decoration: underline;
		text-underline-offset: 0.2em;
	}
	.undelete {
		flex: none;
		padding: 0.5rem 0.75rem;
		border-radius: 0.5rem;
		cursor: pointer;
		background: color-mix(in srgb, currentColor 14%, transparent);
	}
	/* A touch screen would keep it after a tap */
	@media (hover: hover) {
		.undelete:hover {
			background: color-mix(in srgb, currentColor 24%, transparent);
		}
	}
	.preview {
		flex: none;
		width: 3.5rem;
		height: 3.5rem;
		border-radius: 0.4rem;
		object-fit: cover;
		background: color-mix(in srgb, currentColor 14%, transparent);
	}
</style>
