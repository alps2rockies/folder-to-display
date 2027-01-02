<script module lang="ts">
</script>

<script lang="ts">
	import * as api from '$lib/index';
	import { onMount, tick, untrack } from 'svelte';
	import { MediaQuery } from 'svelte/reactivity';
	import {
		mdiArrowLeft,
		mdiArrowUp,
		mdiCheckboxBlankOutline,
		mdiCheckboxMarked,
		mdiFolderOutline,
		mdiImageBrokenVariant,
		mdiInformationVariant,
		mdiMovieOffOutline,
		mdiTrashCanOutline
	} from '@mdi/js';
	import Mark from '../elements/mark.svelte';
	import MarkMenu from './mark-menu.svelte';
	import { RIGHT_FOR_TYPES, favoriteType, favoriteTypes, markLabel, nextMark, isEverything } from '$lib/constants/favorites';
	import Icon from '../elements/icon.svelte';
	import { deleteVideo } from '$lib/hooks/deleteVideos';
	import { canPlay, lengthText } from '$lib/constants/video';
	import DeleteQuestion from './delete-question.svelte';
	import IndexLine from './index-line.svelte';
	import IndexQuestion from './index-question.svelte';
	import MoveQuestion from './move-question.svelte';
	import RenameQuestion from './rename-question.svelte';
	import { galleryLayout, sizeForTile, sizeSteps, stepOf, tilesBetween } from '$lib/constants/gallery';
	import { ONE_BUTTON } from '$lib/constants/modeButtons';
	import { modes } from '$lib/modes';
	import { galleryState, goBackTo, onStep, push, putAt, settled, stayInGallery, type Step } from '$lib/hooks/galleryHistory';
	import { DELETE_RED, MAC_NOTCH, RED_MS, TRASH_MS } from '$lib/constants/pinch';
	import { holdButton } from '$lib/hooks/holdButton';
	import { configStore } from '$lib/stores/config.store';
	import { saveSizes, setSize, sizeOf } from '$lib/stores/folderSizes';
	import { keepZoomLevel, zoomLevel } from '$lib/stores/zoomLevels';
	import { adminOpen, adminReturns, chosenFound, deletingMany, folderLineShown, folderQuestionOpen, folderWanted, galleryAmong, galleryAtTop, galleryBars, galleryOpen, markChanged, markChoice, menuAt, holdingShield, photoDeleted, playingPhotos, removedPhotos, searchOpen, searchWanted, undoLineShown, videoPlaying, videosLeaving, videosOpen, viewedPhoto, viewedVideo, wheelTaken, thirdTwoFingerTap, type DeleteEntry } from '$lib/stores/viewer.store';
	import { Thumbnails } from './thumbnails';

	const IDLE_MS = 10 * 60000; // without any input, the slideshow goes on
	const RETRY_MS = 3000; // while the server is still looking for photos
	const SAVE_MS = 500;
	const MIN_NAMED = 60; // smaller photos have no room for their name, in pixels
	const RESULT_TILE = 165; // the width of the tiles that a search begins with, in pixels
	const MIN_FOLDER_ICON = 90;
	const BARS_MS = 1600; // without any movement of the mouse, the controls go away
	const TOP_AREA = 5.5; // where the mouse shows the bar at the top, in rem
	const LONG_PRESS_MS = 500;
	const HEADING = 2; // above the folders and photos of a search or a filter, in rem
	const LONG_PRESS_MOVE = 10; // in pixels
	const BARS_SCROLL = 10; // in pixels, that a finger scrolls until they go away or come back
	const SETTLE_MS = 300; // photos that have just moved can't be deleted yet
	const CACHE_MS = 1500;
	const CACHE_HOLD_MS = 4000; // the text about the cache stays this long, so that it doesn't flash
	const PINCH_STEP = Math.log(1.18);
	const PINCH_UP = Math.log(1.3); // how much closer the fingers come to go up a folder
	const TOUCHPAD_STEP = 40; // in pixels
	const TAP_MS = 350; // the longest that a tap with two fingers can be
	const TAP_MOVE = 15; // in pixels, because fingers are never quite still
	const SWIPE_EDGE = 24; // in pixels, where the system's own swipe back begins
	const SWIPE_START = 12; // in pixels, until its direction is clear
	const SWIPE_SLANT = 1.2; // how much further it goes sideways than up or down
	const SWIPE_LENGTH = 50; // in pixels, that goes up a folder

	let folder: api.GalleryFolder = $state.raw({ path: [], folders: [], photos: [], filtered: false });
	let id = ''; // of the folder on screen, or empty for the top
	let start = ''; // the folder that a search has found or that is marked, if the way began there
	let trail: Step[] = []; // the way to the search that it was found with
	let loaded = $state(false);
	let message = $state('');
	let offer: 'all' | 'whole' | undefined = $state(); // the button below it
	let wholeAt = ''; // the folder that shows everything in spite of the filter, until it is left
	let request = 0;
	let shownBy = 0; // the request for what is on screen
	let stopped = false;
	let retryTimer: number | undefined;
	const places = new Map<string, number>(); // how far each folder was scrolled

	// It starts over when this changes
	const home = $videosOpen; // this is the gallery of the videos
	const topName = home ? 'Video Folders' : 'Photo Folders';
	// A search also finds folders of the other gallery, and these open here too. Their ids begin with this.
	const OTHER = home ? 'photos:' : 'videos:';
	const isOther = (folder: string) => folder.startsWith(OTHER);
	const bare = (folder: string) => (isOther(folder) ? folder.slice(OTHER.length) : folder);
	let videos = $state(home); // whether the folder on screen is one of videos
	const wordFor = (video?: boolean) => (video ? 'video' : 'photo');
	const word = $derived(wordFor(videos));
	const viewing = $derived(!!($viewedPhoto || $viewedVideo));
	const thumbnails = new Thumbnails();
	// Their folders have sizes of their own
	const sizeKey = (folder: string) => (isOther(folder) !== home ? 'videos:' : '') + bare(folder);

	let list: HTMLElement;
	let crumbs: HTMLElement;
	let width = $state(0);
	let height = $state(0);
	let scrolled = $state(0);

	let chosen: ReadonlySet<string> = $state.raw(new Set());
	const chosenCount = $derived(chosen.size);
	let size = $state($configStore.gallerySize ?? 8); // of this folder
	let resultSize: number | undefined; // of the results, which begin with the size of the last search
	const steps = $derived(sizeSteps(width, height));
	const step = $derived(stepOf(size, steps, width, height));
	// The controls are over the photos. On a phone, a selection adds a second row to the bar at the top.
	const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
	const isNarrow = $derived(width <= 640);
	const secondRow = $derived(isNarrow && chosenCount > 0);
	const oneButton = new MediaQuery(ONE_BUTTON);
	const buttons = $derived((oneButton.current ? 1 : $modes.length) + 1); // at the top right, with the one of the menu
	// The text about the cache is in the middle, unless the buttons at the right reach that far, in rem
	const taken = $derived(0.6 + buttons * (isNarrow ? 2.6 : 3) + (!isNarrow && chosenCount ? 20.8 : 0));
	const halfNotice = window.matchMedia('(hover: none) and (pointer: coarse)').matches ? 8.8 : 11.6; // half the width of that text
	const crowded = $derived(isNarrow || width / 2 + halfNotice * rem > width - taken * rem);
	const above = $derived(((secondRow ? 2.8 : 0) + 3.6) * rem);
	const below = 5 * rem;
	// At the top, each source can have its own heading
	const sources = $derived($configStore.groupBySource && (folder.sources?.length ?? 0) > 1 ? folder.sources! : []);
	const folders = $derived(sources.length ? folder.folders.toSorted((a, b) => a.group! - b.group!) : folder.folders);
	const heading = $derived($searchOpen || folder.filtered || sources.length ? HEADING * rem : 0);
	// First all folders and then all files, in the order of the lists
	const groups = $derived.by(() => {
		const { photos } = folder;
		if (!$searchOpen) {
			const bySource = sources.map((title, i) => ({ title, count: folders.filter((x) => x.group === i).length }));
			return [
				...(sources.length ? bySource.filter((x) => x.count) : [{ title: 'Folders', count: folders.length }]),
				{ title: videos ? 'Videos' : 'Photos', count: photos.length }
			];
		}
		const [inFolders, files] = [folders, photos].map((list) => list.filter((x) => x.video).length);
		return [
			{ title: 'Photo Folders', count: folders.length - inFolders },
			{ title: 'Video Folders', count: inFolders },
			{ title: 'Photos', count: photos.length - files },
			{ title: 'Videos', count: files }
		];
	});
	const layout = $derived(
		galleryLayout(steps[step], groups.map((x) => x.count), { width, height, above, below, heading })
	);
	/** Those near the screen, with their places in the list that these sections share */
	function between(from: number, to: number) {
		let before = 0;
		return layout.sections.slice(from, to).flatMap((section) => {
			const first = before;
			before += section.count;
			const near = tilesBetween(section, scrolled - height / 2, scrolled + height * 2);
			return near.map((x) => ({ ...x, index: first + x.index, tile: section.tile }));
		});
	}
	const folderSections = $derived($searchOpen ? 2 : groups.length - 1);
	const folderTiles = $derived(between(0, folderSections));
	const photoTiles = $derived(between(folderSections, groups.length));

	async function loadKind(wanted: string, video: boolean): Promise<api.GalleryFolder> {
		const answer = await api.getGalleryFolder(bare(wanted), video, undefined, api.isSearch(wanted) ? undefined : bare(wholeAt));
		const named = <T extends { id: string }>(x: T) => (video === home || !x.id ? x : { ...x, id: OTHER + x.id });
		return {
			...answer,
			path: answer.path.map(named),
			from: answer.from && named(answer.from),
			folders: answer.folders.map((x) => ({ ...named(x), video })),
			photos: answer.photos.map((x) => ({ ...x, video }))
		};
	}

	/** A folder, or what a search has found in both galleries. Also says what is only listed in part. */
	async function load(wanted: string) {
		const search = api.isSearch(wanted);
		const kinds = search ? [false, true] : [isOther(wanted) !== home];
		const answers = await Promise.all(kinds.map((video) => loadKind(wanted, video)));
		const cut = answers.flatMap(({ folders, photos, total = 0, totalFolders = 0 }, i) =>
			[
				[folders.length, totalFolders, `${wordFor(kinds[i])} folders`] as const,
				[photos.length, total, `${wordFor(kinds[i])}s`] as const
			].flatMap(([shown, all, what]) => (all > shown ? `the first ${shown.toLocaleString()} of ${all.toLocaleString()} ${what}` : []))
		);
		const answer = {
			...answers[0],
			folders: answers.flatMap((x) => x.folders),
			photos: answers.flatMap((x) => x.photos),
			unread: answers.reduce((sum, x) => sum + (x.unread ?? 0), 0),
			filtered: answers.some((x) => x.filtered)
		};
		return { answer, cut, video: search ? home : kinds[0] };
	}

	// The server reads the dates when photos are first sorted by them. They are in the order of their names until then.
	const DATES_MS = 1000; // until it is asked again, and then longer each time
	const DATES_MOST_MS = 10000;
	let unread = $state(0);

	function waitForDates(wanted: string, left: number, current: number, wait = DATES_MS) {
		unread = left;
		retryTimer = window.setTimeout(async () => {
			const answer = await load(wanted).then((x) => x.answer, () => undefined);
			if (stopped || current !== request) return;
			if (answer && !answer.unread) show(wanted, true);
			else waitForDates(wanted, answer?.unread ?? left, current, Math.min(DATES_MOST_MS, wait * 1.5));
		}, wait);
	}

	/** Why there is nothing to show, and whether the server is still looking */
	async function getProblem(wanted: string) {
		if (!api.isSearch(wanted)) return api.getProblem(isOther(wanted) !== home);
		const both = await Promise.all([api.getProblem(), api.getProblem(true)]);
		return { problem: '', looking: both.some((x) => x.looking) };
	}

	async function show(wanted: string, keepPlace = false, from = start, before = trail) {
		window.clearTimeout(retryTimer);
		const current = ++request;
		const isOld = () => stopped || current !== request;
		try {
			const { answer, cut, video } = await load(wanted);
			if (isOld()) return;
			message = '';
			unread = 0;
			offer = undefined;
			leaving = false;
			if (!answer.whole) wholeAt = '';
			if (!answer.folders.length && !answer.photos.length) {
				const { problem, looking } = await getProblem(wanted);
				if (isOld()) return;
				message =
					problem ||
					(api.isSearch(wanted)
						? nothingFound(wanted, answer.filtered)
						: answer.filtered
							? `Nothing on this page is marked${everything ? '' : ` as ${filter.map((x) => favoriteType(x, $configStore)?.name).join(' or ')}`}.`
							: `There are no ${wordFor(video)}s here.`);
				if (!problem && answer.filtered && !api.isSearch(wanted)) offer = answer.inMarked || $configStore.favoritesFlat ? 'whole' : 'all';
				if (looking) retryTimer = window.setTimeout(() => show(wanted, true, from, before), RETRY_MS);
			}
			if (answer.unread) waitForDates(wanted, answer.unread, current);
			const top = keepPlace ? list.scrollTop : (places.get(wanted) ?? 0);
			if (!keepPlace && loaded) places.set(id, list.scrollTop);
			// The way to a folder that was found leads through that search, like the history of the browser
			const whole = answer.from && from === answer.from.id && answer.path[1]?.id !== from ? [answer.from] : [];
			const way = [answer.path[0], ...whole, ...answer.path.slice(1)];
			const at = from ? way.findIndex((x) => x.id === from) : -1;
			const path = at >= 0 ? [...before, ...way.slice(at)] : before.length && !from ? before : answer.path;
			folder = { ...answer, path };
			videos = video;
			trashed = new Set([...trashed].filter((x) => x === deletingPhoto));
			start = from;
			trail = before;
			shownBy = current;
			$galleryAmong = answer.everywhere ? 'all' : answer.whole ? 'folder' : 'marked';
			if (tellNone && filter.length && !answer.filtered) say('Nothing is marked with this yet, so everything shows.');
			tellNone = false;
			gone = new Set();
			$searchOpen = api.isSearch(wanted) ? wanted : '';
			if (!keepPlace && cut.length) say(`Showing ${cut.join(' and ')}.`);
			settledAt = performance.now();
			if (id !== wanted) clearChosen();
			else if (chosen.size) {
				const there = new Set([...answer.folders, ...answer.photos].map((x) => x.id));
				chosen = new Set([...chosen].filter((x) => there.has(x)));
			}
			if (api.isSearch(wanted)) size = resultSize ??= zoomLevel('results') ?? sizeForTile(RESULT_TILE, width || window.innerWidth, height || window.innerHeight);
			else if (id !== wanted || !loaded) {
				size = sizeOf(answer.path.map((x) => sizeKey(x.id))) ?? $configStore.gallerySize ?? 8;
			}
			id = wanted;
			loaded = true;
			await tick();
			place(top);
			if (!keepPlace) showBars();
			crumbs.scrollLeft = crumbs.scrollWidth;
			if (!list.contains(document.activeElement) && document.activeElement?.id !== 'search-text') list.focus({ preventScroll: true });
		} catch (err) {
			if (isOld()) return;
			unread = 0;
			// The slideshow asks for the token
			if (err instanceof api.TokenNeeded) return ($galleryOpen = false);
			// The last photo of the folder may have been deleted
			const entries = galleryState().gallery ?? 0;
			if ((keepPlace || leaving) && entries > 1) {
				leaving = true;
				return goBackTo(entries - 1);
			}
			message = (err as Error).message;
			loaded = true;
		}
	}

	// Folders open by going through the history, which has one entry for each folder of the path
	function open(wanted: string) {
		const from = $searchOpen || $galleryAmong === 'all' ? wanted : start;
		const before = $galleryAmong === 'all' ? folder.path : trail;
		return push({ folder: wanted, start: from, trail: before }).then(() => show(wanted, false, from, before));
	}

	const nothingFound = (search: string, filtered: boolean) =>
		`Nothing was found for “${api.searchText(search)}”.` +
		(filtered ? ' The filter at the top left is on.' : '');

	/** Opens a page with what it finds, one step below the folder on screen, or in place of the search before it */
	async function search(text: string) {
		const top = [{ id: '', name: topName }];
		const above = trail.length ? trail.slice(0, -1) : folder.path.length ? folder.path : top;
		const wanted = api.searchId(text);
		const before = [...above, { id: wanted, name: `Search: ${text}` }];
		places.delete(wanted);
		await putAt(above.length + 1, { folder: wanted, trail: before });
		resultSize = undefined;
		await show(wanted, false, '', before);
	}

	/** Opens a folder that a search has found at its real place, as if each one on the way to it had been opened */
	async function openPlace(wanted: string) {
		try {
			const { path } = await api.getGalleryFolder(wanted, home);
			if (stopped) return;
			await goBackTo(1);
			for (const { id } of path.slice(1)) push({ folder: id });
			await settled();
			if (stopped) return;
			places.delete(wanted);
			await show(wanted, false, '', []);
		} catch (err) {
			if (stopped) return;
			say((err as Error).message);
			if (!loaded) show('');
		}
	}

	function openWanted() {
		const [place, text] = [$folderWanted, $searchWanted];
		if (place && place.video !== home) return; // the other gallery opens next
		$folderWanted = undefined;
		$searchWanted = '';
		if (place) openPlace(place.id);
		else search(text);
	}

	let ready = false; // the gallery has its first entry in the history
	$effect(() => {
		if (!($folderWanted || $searchWanted) || !ready) return;
		untrack(openWanted);
	});
	const goUp = () => folder.path.length > 1 && goBackTo(folder.path.length - 1);
	let leaving = false; // a folder that was deleted, and those above it with nothing else in them

	function onHistory() {
		const { gallery, folder: entry = '', start: from = '', trail: before = [] } = galleryState();
		const wanted = entry === 'favorites' ? '' : entry; // the page that older versions had for them
		if (!gallery) stayInGallery();
		else if (wanted !== id || from !== start || before.length !== trail.length) show(wanted, false, from, before);
	}

	// Another filter in the menu at the top left
	const filter = $derived($configStore.favoriteFilter ?? []);
	const everything = $derived(filter.length > 0 && isEverything(filter, $configStore));
	const filterNow = $derived(filter.join());
	const typesNow = $derived(`${$configStore.favoriteTypes}`);
	const listNow = $derived(`${filter.length > 0 && !!$configStore.favoritesFlat}`); // what is marked in all folders
	let tellNone = false;
	let before: string[] = [];
	$effect(() => {
		const now = [filterNow, typesNow, listNow];
		const [byFilter, byTypes, byList] = now.map((x, i) => !!before.length && before[i] !== x);
		before = now;
		if (!byTypes && !byFilter && !byList) return;
		untrack(() => {
			clearChosen();
			places.clear();
			place(0);
			tellNone = byFilter;
			wholeAt = '';
			// The list is at the top. That step shows it.
			if (byList && listNow === 'true' && id && !viewing && !($searchOpen && byFilter)) goBackTo(1);
			else show(id, true);
		});
	});

	// Another order, from this screen or another one. What is selected stays.
	const orderNow = $derived($configStore.folderOrder ?? 'name');
	let orderBefore = '';
	$effect(() => {
		const changed = orderBefore && orderBefore !== orderNow;
		orderBefore = orderNow;
		if (!changed) return;
		untrack(() => {
			places.clear();
			if (!viewing) place(0);
			show(id, true);
		});
	});

	// With or without headings for the sources, the tiles at the top are in other places
	const groupedNow = $derived(!!$configStore.groupBySource);
	let groupedBefore: boolean | undefined;
	$effect(() => {
		const changed = groupedBefore !== undefined && groupedBefore !== groupedNow;
		groupedBefore = groupedNow;
		if (!changed) return;
		untrack(() => {
			places.delete('');
			if (!id && !viewing) tick().then(() => place(0));
		});
	});

	// Other sources. A folder that is still there stays open, and otherwise the one above it opens.
	const sourcesNow = $derived(`${$configStore.photoSources} ${$configStore.videoSources}`);
	let sourcesBefore = '';
	$effect(() => {
		const changed = sourcesBefore && sourcesBefore !== sourcesNow;
		sourcesBefore = sourcesNow;
		if (changed && !$configStore.defaultOnly) untrack(() => show(id, true));
	});

	/** What is marked in all folders, like with the switch in that menu */
	async function showEverywhere() {
		try {
			configStore.ps(await api.saveDeviceSettings({ favoritesFlat: true }));
		} catch (err) {
			say((err as Error).message);
		}
	}

	function showWhole() {
		wholeAt = id;
		show(id, true);
	}

	let justMarked: ReadonlySet<string> = $state.raw(new Set());
	let redTimer: number | undefined;

	function setMarks(marks: ReadonlyMap<string, string>) {
		const update = <T extends { id: string; mark: string }>(items: T[]) =>
			items.map((x) => (marks.has(x.id) ? { ...x, mark: marks.get(x.id)! } : x));
		folder = { ...folder, folders: update(folder.folders), photos: update(folder.photos) };
	}

	// They show it at once, so that the next click goes on from there
	async function setMark(folders: string[], photos: string[], mark: string) {
		const ids = new Set([...folders, ...photos]);
		const all = () => [...folder.folders, ...folder.photos].filter((x) => ids.has(x.id));
		const kindOf = new Map(all().map((x) => [x.id, !!x.video]));
		const before = new Map(all().map((x) => [x.id, x.mark]));
		setMarks(new Map([...ids].map((x) => [x, mark])));
		justMarked = mark ? ids : new Set();
		window.clearTimeout(redTimer);
		redTimer = window.setTimeout(() => (justMarked = new Set()), RED_MS);
		// Photos and videos have lists of their own
		const saved = [false, true].map(async (video) => {
			const [some, files] = [folders, photos].map((list) => list.filter((x) => kindOf.get(x) === video));
			if (!some.length && !files.length) return true;
			try {
				await api.markFavorites(some.map(bare), files, mark, video);
				return true;
			} catch (err) {
				// Unless they were clicked again meanwhile
				setMarks(new Map(all().filter((x) => !!x.video === video && x.mark === mark).map((x) => [x.id, before.get(x.id) ?? ''])));
				justMarked = new Set();
				say((err as Error).message);
				return false;
			}
		});
		const done = (await Promise.all(saved)).every(Boolean);
		findGone(ids);
		return done;
	}

	$effect(() => {
		const change = $markChanged;
		if (!change) return;
		untrack(() => {
			$markChanged = undefined;
			const ids = [change.photo, OTHER + change.photo]; // folders have both kinds of ids
			setMarks(new Map(ids.map((id) => [id, change.mark])));
			findGone(new Set(ids));
		});
	});

	const typesInUse = $derived(favoriteTypes($configStore));
	// These are no longer part of what the filter shows, but stay until the folder is opened again
	let gone: ReadonlySet<string> = $state.raw(new Set());
	let goneAsked = 0;
	const MOST_ASKED = 5000;

	/** Asks for it after a change, because a photo can also belong to them by its folder, and a folder by what is in it */
	async function findGone(changed: ReadonlySet<string>) {
		if (!folder.filtered) return;
		const current = ++goneAsked;
		const shown = folder;
		const all = [...shown.folders, ...shown.photos];
		if (!$searchOpen) return void (gone = new Set(all.filter((x) => !filter.includes(x.mark)).map((x) => x.id)));
		const asked = all.length > MOST_ASKED ? new Set([...gone, ...changed]) : new Set(all.map((x) => x.id));
		try {
			const left = await Promise.all(
				[false, true].map(async (video) => {
					const [folders, photos] = [shown.folders, shown.photos].map((list) => list.filter((x) => asked.has(x.id) && !!x.video === video).map((x) => x.id));
					if (!folders.length && !photos.length) return [];
					const found = new Set(await api.stillShown(folders.map(bare), photos, video));
					return [...folders, ...photos].filter((x) => found.has(bare(x)));
				})
			);
			if (stopped || current !== goneAsked || request !== shownBy) return;
			const still = new Set(left.flat());
			gone = new Set([...asked].filter((x) => !still.has(x)));
		} catch (err) {
			console.warn(err); // they only don't get darker
		}
	}

	const chosenItems = $derived({
		folders: chosen.size ? folder.folders.filter((x) => chosen.has(x.id)) : [],
		photos: chosen.size ? folder.photos.filter((x) => chosen.has(x.id)) : []
	});
	// The type that all of them are, or empty for none or several
	const chosenMark = $derived.by(() => {
		const marks = new Set([...chosenItems.folders, ...chosenItems.photos].map((x) => x.mark));
		return marks.size === 1 ? [...marks][0] : '';
	});
	const chosenVideos = $derived([...chosenItems.folders, ...chosenItems.photos].filter((x) => x.video).length);
	// The server deletes photos and videos separately, and no folders of videos
	const canDeleteChosen = $derived(!chosenVideos || (chosenVideos === chosenCount && !chosenItems.folders.length));
	// Holding the symbol on a tile with a finger opens the list of types
	function chooseMarkOf(id: string, mark: string, video: boolean, isFolder = false) {
		const button = list.querySelector(`[data-cell="${CSS.escape(id)}"] .heart`);
		if (!button) return;
		$markChoice = {
			at: button.getBoundingClientRect(),
			heldOn: 'symbol',
			mark,
			photo: isFolder ? undefined : id,
			video,
			onchoose: (type) => (isFolder ? setMark([id], [], type) : setMark([], [id], type))
		};
	}

	// A right click on a tile opens it too, with what its trash can does. Only for that tile, also if others are selected.
	let menuFor = $state('');
	$effect(() => {
		const at = $menuAt;
		if (at && !viewing) untrack(() => openMenu(at));
	});
	$effect(() => {
		if (!$markChoice) menuFor = '';
	});

	function openMenu(at: DOMRect) {
		$menuAt = undefined;
		const id = document.elementFromPoint(at.x, at.y)?.closest<HTMLElement>('#gallery [data-menu]')?.dataset.cell;
		const inside = folders.find((x) => x.id === id);
		const photo = inside ? undefined : folder.photos.find((x) => x.id === id);
		const item = inside ?? photo;
		if (!id || !item || trashed.has(id) || $markChoice) return;
		const video = !!item.video;
		const deletes: DeleteEntry[] = [];
		if (deletable && inside && !video) deletes.push({ text: 'Delete folder', action: () => ask([inside], []) });
		else if (deletable && photo && video) deletes.push({ text: 'Delete video', action: () => deleteOneVideo(id) });
		else if (deletable && photo) {
			deletes.push({ text: 'Delete photo', action: () => deletePhoto(id) }, { text: 'Delete folder', action: () => askFolderOf(id, photo.where) });
		}
		$markChoice = {
			at,
			heldOn: 'picture',
			mark: item.mark,
			photo: inside ? undefined : id,
			video,
			onchoose: (type) => (inside ? setMark([id], [], type) : setMark([], [id], type)),
			deletes
		};
		menuFor = id;
	}

	let marking = $state(false); // the list of types is open

	async function markChosen(mark: string) {
		const { photos } = chosenItems;
		const folders = chosenItems.folders.filter((x) => !x.whole);
		const left = chosenItems.folders.length - folders.length; // whole sources, which can't be marked
		marking = false;
		if (!folders.length && !photos.length) return say("A whole source can't be marked");
		if (!(await setMark(folders.map((x) => x.id), photos.map((x) => x.id), mark))) return;
		const count = (folders.length + photos.length).toLocaleString();
		const text = mark ? `${count} marked as ${favoriteType(mark, $configStore)?.name}` : `${count} no longer marked`;
		say(left ? `${text}, but not ${left > 1 ? 'the whole sources' : 'the whole source'}` : text);
		clearChosen();
	}

	// Folders and photos can be deleted by those who may delete photos in the large view, but no whole source
	let signedIn = $state(false); // which is enough to index
	let canDelete = $state(false);
	const deletable = $derived(canDelete && folder.path.length > 0);
	let asking: { title: string; ids: string[]; video: boolean; plan?: api.DeletePlan; problem?: string } | undefined = $state.raw();

	function clearChosen() {
		chosen = new Set();
		marking = false;
		asking = indexing = moving = renaming = undefined;
	}

	let lastChosen = '';

	function choose(id: string) {
		const now = new Set(chosen);
		if (!now.delete(id)) now.add(id);
		chosen = now;
		lastChosen = id;
	}

	/** Also selects everything between this one and the last one, in the order on screen */
	function chooseUpTo(id: string) {
		const ids = [...folders, ...folder.photos].map((x) => x.id);
		const [from, to] = [ids.indexOf(lastChosen), ids.indexOf(id)].sort((a, b) => a - b);
		if (!chosen.size || from < 0) {
			if (!chosen.has(id)) choose(id);
		} else chosen = new Set([...chosen, ...ids.slice(from, to + 1)]);
	}

	const HELD = '.trash, .heart'; // holding these does something else, and doesn't select the tile
	const cellOf = (event: Event) => {
		const target = event.target as Element;
		return target.closest(HELD) ? undefined : target.closest<HTMLElement>('.cell')?.dataset.cell;
	};

	// Once something is selected, a click with Shift and a tap select anywhere on a tile
	function onListClick(event: MouseEvent) {
		const id = cellOf(event);
		if (!id || !chosen.size || !(event.shiftKey || byTouch)) return;
		event.preventDefault();
		event.stopPropagation();
		if (event.shiftKey) chooseUpTo(id);
		else choose(id);
	}

	// On a touch screen, the boxes only show after pressing and holding a tile. Holding another one then does
	// the same as Shift.
	let hold: { x: number; y: number; timer: number } | undefined;
	let wasHeld = false;

	function onHoldStart(event: PointerEvent) {
		stopHold();
		const id = cellOf(event);
		if (!id || event.pointerType !== 'touch' || !event.isPrimary) return;
		const timer = window.setTimeout(() => {
			wasHeld = true;
			chooseUpTo(id);
		}, LONG_PRESS_MS);
		hold = { x: event.clientX, y: event.clientY, timer };
	}

	function onHoldMove(event: PointerEvent) {
		if (hold && Math.hypot(event.clientX - hold.x, event.clientY - hold.y) > LONG_PRESS_MOVE) stopHold();
	}

	function stopHold() {
		window.clearTimeout(hold?.timer);
		hold = undefined;
	}

	const onPress = () => (wasHeld = false);

	// The end of pressing and holding is not a tap, also when the bar for the selection has come under the finger
	function onAnyClick(event: MouseEvent) {
		if (!wasHeld) return;
		wasHeld = false;
		event.preventDefault();
		event.stopPropagation();
	}

	function selecting(node: HTMLElement) {
		node.addEventListener('click', onListClick, true); // before the tile opens
		node.addEventListener('pointerdown', onHoldStart);
		node.addEventListener('pointermove', onHoldMove);
		node.addEventListener('pointerup', stopHold);
		node.addEventListener('pointercancel', stopHold);
	}

	async function ask(folders: { id: string; name: string }[], photos: string[], video = false) {
		if (asking) return;
		const title =
			folders.length === 1 && !photos.length
				? `Delete the folder “${folders[0].name}”?`
				: `Delete ${[...countText(folders.length, 'folder'), ...countText(photos.length, wordFor(video))].join(' and ')}?`;
		const ids = [...folders.map((x) => x.id), ...photos];
		const question = (asking = { title, ids, video });
		try {
			const plan = await api.planDelete(folders.map((x) => bare(x.id)), photos, video);
			if (asking === question) asking = { title, ids, video, plan };
		} catch (err) {
			if (asking === question) asking = { title, ids, video, problem: (err as Error).message };
		}
	}

	const askChosen = () =>
		ask(chosenItems.folders, chosenItems.photos.map((x) => x.id), chosenVideos > 0);

	const countText = (number: number, name: string) => (number ? [`${number.toLocaleString()} ${name}${number > 1 ? 's' : ''}`] : []);

	// Moving to another folder of the same source, and renaming a folder. The line at the bottom then shows how far it is.
	let moving: { what: string; folders: string[]; photos: string[]; video: boolean } | undefined = $state.raw();
	let renaming: { id: string; name: string; video: boolean } | undefined = $state.raw();
	// Whole sources stay where they are, and the server moves photos and videos separately
	const canMoveChosen = $derived((!chosenVideos || chosenVideos === chosenCount) && !chosenItems.folders.some((x) => x.whole));
	const canRenameChosen = $derived(chosenCount === 1 && chosenItems.folders.length === 1 && !chosenItems.folders[0].whole);

	function askMove() {
		const { folders, photos } = chosenItems;
		const video = chosenVideos > 0;
		const what =
			folders.length === 1 && !photos.length
				? `the folder “${folders[0].name}”`
				: [...countText(folders.length, 'folder'), ...countText(photos.length, wordFor(video))].join(' and ');
		moving = { what, folders: folders.map((x) => bare(x.id)), photos: photos.map((x) => x.id), video };
	}

	function askRename() {
		const [{ id, name, video }] = chosenItems.folders;
		renaming = { id: bare(id), name, video: !!video };
	}

	function followMove(job: api.Job) {
		$deletingMany = job;
		clearChosen();
	}

	async function deletePlanned(plan: string) {
		const question = asking;
		try {
			$deletingMany = await api.deleteMany(plan, question?.video);
			// The folder on screen is one of them if the trash can of a photo was held down
			const here = question?.ids.includes(id) ? [...folder.folders, ...folder.photos].map((x) => x.id) : [];
			trashed = new Set([...trashed, ...(question?.ids ?? []), ...here]);
			clearChosen();
		} catch (err) {
			if (asking === question && question) asking = { ...question, problem: (err as Error).message };
		}
	}

	// One photo, without a question
	let deletingPhoto = '';
	// These have shrunk into their trash cans, until the folder is loaded without them
	let trashed: ReadonlySet<string> = $state.raw(new Set());
	let closing = $state(false); // the others move together
	let closingTimer: number | undefined;
	let settledAt = 0;
	let notice = $state('');
	let noticeTimer: number | undefined;

	function say(text: string) {
		notice = text;
		window.clearTimeout(noticeTimer);
		noticeTimer = window.setTimeout(() => (notice = ''), 6000);
	}

	// For holding the trash can of a photo down
	async function askFolderOf(photo: string, where?: string) {
		try {
			const { folder: name, folderId } = await api.getPhotoAround(photo);
			if (!folderId) return say("A whole photo source can't be deleted");
			// In a search and in one list, photos come from many folders
			ask([{ id: home ? OTHER + folderId : folderId, name: where?.split('/').slice(0, -1).join(' / ') ?? name }], []);
		} catch (err) {
			say((err as Error).message);
		}
	}

	async function deletePhoto(id: string, event?: MouseEvent) {
		// The second click of a double click would delete the photo that has moved here
		if ((event && event.detail > 1) || deletingPhoto || performance.now() - settledAt < SETTLE_MS) return;
		deletingPhoto = id;
		trashed = new Set([...trashed, id]);
		const shrunk = new Promise((resolve) => window.setTimeout(resolve, TRASH_MS));
		try {
			const { version } = await api.getPhotoAround(id);
			const { id: item, count } = await api.deletePhoto(id, version);
			await shrunk;
			$removedPhotos = new Set([...$removedPhotos, id]);
			$photoDeleted = { item, photo: id, count };
		} catch (err) {
			trashed = new Set([...trashed].filter((x) => x !== id));
			say((err as Error).message);
		} finally {
			deletingPhoto = '';
		}
	}

	function deleteOneVideo(id: string, event?: MouseEvent) {
		if ((event && event.detail > 1) || performance.now() - settledAt < SETTLE_MS) return; // see above
		deleteVideo(id);
	}

	// Making the copies of what is selected before anyone looks at it
	let indexing: { photos: number; problem?: string } | undefined = $state.raw();
	let indexLine: IndexLine;
	let indexLineShown = $state(false);

	// Only photos have copies to make
	const toIndex = () => ({
		folders: chosenItems.folders.filter((x) => !x.video),
		photos: chosenItems.photos.filter((x) => !x.video)
	});

	function askIndex() {
		const { folders, photos } = toIndex();
		indexing = { photos: folders.reduce((sum, { count, hidden }) => sum + count + hidden, 0) + photos.length };
	}

	async function startIndex(large: boolean) {
		const question = indexing;
		const { folders, photos } = toIndex();
		try {
			const job = await api.startIndex(folders.map((x) => bare(x.id)), photos.map((x) => x.id), large);
			clearChosen();
			indexLine.follow(job);
		} catch (err) {
			if (indexing === question && question) indexing = { ...question, problem: (err as Error).message };
		}
	}

	// The controls go away while someone looks at the photos: with a mouse after a while without moving it, on
	// a touch screen by scrolling down. With a mouse, the bar at the top only shows when it is moved up there.
	const touchOnly = window.matchMedia('(hover: none)').matches;
	let byTouch = touchOnly;
	let topTimer: number | undefined;
	let zoomTimer: number | undefined;
	let zoomVisible = $state(true); // and the line about indexing
	let pointerOn = ''; // the bar that the mouse is on
	let mouseAt = '';
	const held = $derived(chosen.size > 0 || !!asking || !!indexing || !!moving || !!renaming);
	// Without enough tiles to reach the bottom of the window, nothing is gained by hiding the bar
	const full = $derived(layout.height - below > height);
	const topShown = $derived($galleryBars || held);
	const zoomShown = $derived(zoomVisible || held);
	const inUse = () =>
		held ||
		!!document.querySelector('#quick-settings, #filter-menu, [data-bar] :focus-visible, [data-bar]:focus-visible');

	function showTop() {
		$galleryBars = true;
		window.clearTimeout(topTimer);
		if (byTouch) return;
		topTimer = window.setTimeout(() => (pointerOn === 'top' || !full || inUse() ? showTop() : ($galleryBars = false)), BARS_MS);
	}

	function showZoom() {
		zoomVisible = true;
		window.clearTimeout(zoomTimer);
		if (byTouch) return;
		zoomTimer = window.setTimeout(() => (pointerOn === 'bottom' || inUse() ? showZoom() : (zoomVisible = false)), BARS_MS);
	}

	function showBars() {
		showTop();
		showZoom();
	}

	$effect(() => {
		void held; // both when it begins and when it ends
		untrack(showBars);
	});

	$effect(() => {
		if (!full) untrack(showTop);
	});

	function onPointer(event: PointerEvent) {
		if (event.pointerType === 'touch') {
			byTouch = true;
			pointerOn = '';
			window.clearTimeout(topTimer);
			return window.clearTimeout(zoomTimer);
		}
		const at = `${event.screenX},${event.screenY}`;
		if (at === mouseAt) return; // Chrome also reports movement when only the photos under the pointer change
		mouseAt = at;
		byTouch = false;
		const atTop = event.clientY < TOP_AREA * rem;
		const onBar = !!(event.target as Element | null)?.closest?.('[data-quick-settings], [data-bar]:not(.corner)');
		pointerOn = onBar ? (atTop ? 'top' : 'bottom') : '';
		if (atTop) showTop();
		showZoom();
	}

	let turnedAt = 0; // where the finger last changed its direction
	let goingDown = false;
	let placedAt = 0; // when it was scrolled by this page and not by the finger

	function onScroll() {
		const before = scrolled;
		scrolled = list.scrollTop;
		if (!byTouch) return;
		if (performance.now() - placedAt < 150) return (turnedAt = scrolled);
		const down = scrolled > before;
		if (down !== goingDown) turnedAt = before;
		goingDown = down;
		if (!down && (scrolled < above || turnedAt - scrolled > BARS_SCROLL)) showTop();
		else if (down && scrolled - turnedAt > BARS_SCROLL && scrolled > BARS_SCROLL && full && !inUse()) $galleryBars = false;
		// The slider shows both ways, and for a moment after that. At the top it stays, like when a folder opens.
		showZoom();
		if (scrolled > BARS_SCROLL) zoomTimer = window.setTimeout(() => (inUse() ? undefined : (zoomVisible = false)), BARS_MS);
	}

	function place(top: number) {
		placedAt = performance.now();
		list.scrollTop = top;
		scrolled = list.scrollTop;
	}

	// The photos stay in place when the bar at the top gets its second row
	let aboveBefore = 0;
	$effect(() => {
		const change = above - aboveBefore;
		if (aboveBefore && change) untrack(() => place(list.scrollTop + change));
		aboveBefore = above;
	});

	// While the server makes copies, for this screen or another one
	let caching = $state(false);
	let cachedAt = -Infinity;
	let cacheTimer: number | undefined;

	async function watchCache() {
		const resizing = await api.getCacheStatus().then((x) => x.resizing, () => 0);
		if (stopped) return;
		if (resizing) cachedAt = performance.now();
		caching = performance.now() - cachedAt < CACHE_HOLD_MS;
		cacheTimer = window.setTimeout(watchCache, CACHE_MS);
	}

	// Photos were deleted or put back
	let removedBefore = $removedPhotos;
	$effect(() => {
		const removed = $removedPhotos;
		if (removed === removedBefore) return;
		removedBefore = removed;
		untrack(() => {
			closing = true;
			window.clearTimeout(closingTimer);
			show(id, true).finally(() => (closingTimer = window.setTimeout(() => (closing = false), 300)));
		});
	});

	// What is in the middle of the screen stays there when the tiles change their size
	async function keepMiddle(change: () => void) {
		const middle = list.scrollTop + height / 2;
		const atTop = !list.scrollTop;
		const at = Math.max(0, layout.sections.findLastIndex(({ count, top }) => count && middle >= top));
		const before = layout.sections[at];
		const row = (middle - before.top) / (before.height || 1);
		change();
		await tick();
		const after = layout.sections[at];
		place(atTop ? 0 : after.top + row * after.height - height / 2);
	}

	let saveTimer: number | undefined;

	/** More than 0 is for more and smaller photos */
	function zoom(change: number, from = step) {
		const wanted = Math.max(0, Math.min(steps.length - 1, from + change));
		if (wanted === step) return;
		keepMiddle(() => (size = steps[wanted]));
		if ($searchOpen) {
			resultSize = size;
			return keepZoomLevel('results', size);
		}
		setSize(sizeKey(id), size);
		saveSoon();
	}

	// Larger photos are to the right
	function onSlider(event: Event & { currentTarget: HTMLInputElement }) {
		zoom(steps.length - 1 - event.currentTarget.valueAsNumber, 0);
	}

	let names = $state($configStore.galleryNames !== false);
	let namesChanged = false; // and not saved yet
	// Another screen can change it too
	$effect(() => {
		const now = $configStore.galleryNames !== false;
		if (!namesChanged) names = now;
	});

	function toggleNames() {
		names = !names;
		namesChanged = true;
		saveSoon();
	}

	function saveSoon() {
		window.clearTimeout(saveTimer);
		saveTimer = window.setTimeout(save, SAVE_MS);
	}

	async function save() {
		saveTimer = undefined;
		saveSizes();
		if (!namesChanged) return;
		const wanted = names;
		try {
			const config = await api.saveDeviceSettings({ galleryNames: wanted });
			if (names === wanted) namesChanged = false; // or it was pressed again, which saves again
			configStore.ps(config);
		} catch (err) {
			console.warn('Could not save whether names show:', err);
		}
	}

	// The wheel scrolls, and with Control it zooms. Pinching on a touchpad arrives as that too, in small steps.
	let turned = 0;
	function onWheel(event: WheelEvent) {
		if (!event.ctrlKey || viewing || $wheelTaken || inMenu(event)) return;
		event.preventDefault(); // or the browser would zoom the page
		const isMouse =
			event.deltaMode !== WheelEvent.DOM_DELTA_PIXEL || Math.abs(event.deltaY) >= 30 || event.deltaY % MAC_NOTCH === 0;
		if (isMouse) return zoom(Math.sign(event.deltaY));
		if (turned * event.deltaY < 0) turned = 0;
		turned += event.deltaY * 4; // a pinch sends only a few pixels
		const change = Math.trunc(turned / TOUCHPAD_STEP);
		turned -= change * TOUCHPAD_STEP;
		if (change) zoom(change);
	}

	const inMenu = (event: Event) => !!(event.target as Element | null)?.closest?.('[data-quick-settings]');

	// Two fingers zoom. Touch events, because pointer events end once a finger scrolls.
	let pinch: { distance: number; step: number } | undefined;
	const distance = ([a, b]: TouchList) => Math.max(40, Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY));

	let used = false; // the fingers have closed a photo or gone up a folder, and are still down
	let canGoUp = false; // the tiles already had their smallest size when the first finger came down

	function onTouch(event: TouchEvent) {
		if (event.type === 'touchstart' && event.touches.length === event.changedTouches.length) {
			used = false;
			canGoUp = step === steps.length - 1;
		}
		if (viewing || $holdingShield) used = true;
		if (event.touches.length > 1) stopHold();
		onSwipe(event);
		onTwoFingerTap(event);
		if (event.touches.length !== 2 || used || inMenu(event)) return (pinch = undefined);
		if (event.cancelable) event.preventDefault();
		if (!pinch) return (pinch = { distance: distance(event.touches), step });
		const change = Math.log(distance(event.touches) / pinch.distance);
		zoom(-Math.trunc(change / PINCH_STEP), pinch.step);
		if (step < steps.length - 1) canGoUp = false;
		// Like going back, but not out of the favorites, and not while that would lose a selection
		if (!canGoUp || change > -PINCH_UP || held || folder.path.length < 2) return;
		used = true;
		pinch = undefined;
		stopHold();
		goUp();
	}

	// A quick tap with two fingers goes up a folder
	let tap: { since: number; step: number; from: Map<number, Touch> } | undefined;

	function onTwoFingerTap(event: TouchEvent) {
		if (event.type === 'touchstart') {
			if (event.touches.length === event.changedTouches.length) tap = { since: event.timeStamp, step, from: new Map() };
			for (const touch of event.changedTouches) {
				const target = touch.target as Element;
				if (!list.contains(target) || target.closest(HELD)) tap = undefined;
				tap?.from.set(touch.identifier, touch);
			}
		}
		if (!tap) return;
		const moved = [...event.changedTouches].some((touch) => {
			const from = tap!.from.get(touch.identifier);
			return !from || Math.hypot(touch.clientX - from.clientX, touch.clientY - from.clientY) > TAP_MOVE;
		});
		// Pinching with fingers that are close can change the size with little movement
		if (moved || step !== tap.step || event.type === 'touchcancel') return (tap = undefined);
		if (event.touches.length) return;
		const { since, from } = tap;
		tap = undefined;
		if (from.size === 2 && event.timeStamp - since < TAP_MS && !$thirdTwoFingerTap && canSwipe()) goUp();
	}

	// A finger that swipes to a side goes up a folder too, when it is lifted far enough from where it began
	let swipe: { x: number; y: number; direction: number } | undefined; // 1 is to the right, 0 isn't clear yet
	let swiped = $state(0); // how much of the way, from 0 to 1
	let toLeft = $state(false);

	function onSwipe(event: TouchEvent) {
		const [finger] = event.touches;
		if (event.type === 'touchend' && swiped === 1 && canSwipe()) {
			used = true;
			goUp();
		}
		if (event.type === 'touchend' || event.type === 'touchcancel' || event.touches.length !== 1 || !canSwipe()) {
			swipe = undefined;
			return (swiped = 0);
		}
		if (event.type === 'touchstart') {
			const target = event.target as Element;
			const onList = list.contains(target) && !target.closest(HELD);
			const inside = finger.clientX >= SWIPE_EDGE && finger.clientX <= window.innerWidth - SWIPE_EDGE;
			swipe = onList && inside ? { x: finger.clientX, y: finger.clientY, direction: 0 } : undefined;
			return;
		}
		if (!swipe) return;
		const [x, y] = [finger.clientX - swipe.x, finger.clientY - swipe.y];
		if (!swipe.direction) {
			if (Math.hypot(x, y) < SWIPE_START) return;
			// Otherwise it scrolls, and goes on doing that. In between, it can still become a swipe.
			if (Math.abs(x) < Math.abs(y)) return (swipe = undefined);
			if (Math.abs(x) < SWIPE_SLANT * Math.abs(y)) return;
			swipe.direction = Math.sign(x);
			toLeft = x < 0;
			stopHold();
		}
		if (event.cancelable) event.preventDefault();
		swiped = Math.max(0, Math.min(1, (x * swipe.direction - SWIPE_START) / (SWIPE_LENGTH - SWIPE_START)));
	}

	const canSwipe = () => !used && !held && folder.path.length > 1;

	// The space bar moves by a page, and quick presses add up
	let pageAt: number | undefined;
	let pageTimer: number | undefined;
	function scrollPage(direction: number) {
		const end = list.scrollHeight - list.clientHeight;
		pageAt = Math.max(0, Math.min(end, (pageAt ?? list.scrollTop) + direction * list.clientHeight * 0.85));
		list.scrollTo({ top: pageAt, behavior: 'smooth' });
		window.clearTimeout(pageTimer);
		pageTimer = window.setTimeout(() => (pageAt = undefined), 500);
	}

	function onKey(event: KeyboardEvent) {
		showBars();
		if (viewing || asking || $folderQuestionOpen || $markChoice || indexing || moving || renaming || event.defaultPrevented || inMenu(event)) return;
		if (event.key.startsWith('Arrow')) return event.stopPropagation(); // they scroll, and aren't for the slideshow
		if (event.ctrlKey || event.altKey || event.metaKey) return;
		if (event.key === ' ') {
			// It also presses a button or ticks a box that was reached with Tab
			if ((event.target as Element).closest?.('[type="checkbox"], button:not([data-photo], [data-folder])')) return;
			event.preventDefault();
			event.stopPropagation();
			return scrollPage(event.shiftKey ? -1 : 1);
		}
		if (event.key === 'Escape') {
			if (event.repeat || document.getElementById('quick-settings')) return;
			if (marking) return (marking = false);
			if (chosen.size) return clearChosen();
			goUp();
		} else if (event.key === 'Backspace') goUp();
		else if (event.key.toLowerCase() === 'i' && !event.repeat) toggleNames();
		else if (event.key === '+') zoom(-1);
		else if (event.key === '-') zoom(1);
	}

	$effect(() =>
		galleryAtTop.set(loaded && !chosen.size && !asking && !$folderQuestionOpen && !$markChoice && !indexing && !moving && !renaming && !$viewedVideo && folder.path.length < 2)
	);

	// Sources, deleted files and the sign-in can have changed on the admin page
	const returnsBefore = $adminReturns;
	$effect(() => {
		if ($adminReturns === returnsBefore) return;
		untrack(() => show(id, true));
		api.getRights().then((rights) => {
			if (!stopped) ({ signedIn, canDelete } = rights);
		});
	});

	let idleTimer: number | undefined;
	function onInput() {
		window.clearTimeout(idleTimer);
		idleTimer = window.setTimeout(() => ($playingPhotos || $videoPlaying || $adminOpen ? onInput() : ($galleryOpen = false)), IDLE_MS);
	}

	// Buttons don't take the focus, so that the space bar stays for scrolling
	const keepFocus = (event: MouseEvent) => event.preventDefault();

	function thumbnail(place: HTMLElement, tile: { photo: string; video?: boolean; size: number }) {
		const image = place.querySelector('img')!;
		let current = '';
		let cancel: (() => void) | undefined;
		const isVisible = () => {
			const { top, bottom } = place.getBoundingClientRect();
			return bottom > 0 && top < window.innerHeight;
		};
		function update({ photo, video, size: pixels }: typeof tile) {
			const copy = pixels * window.devicePixelRatio > 400 ? 800 : 400;
			if (current === `${photo} ${copy}`) return;
			current = `${photo} ${copy}`;
			const before = cancel;
			cancel = thumbnails.want(photo, !!video, copy, isVisible, (url, format) => {
				const length = place.querySelector<HTMLElement>('.length');
				if (length && format?.length) length.textContent = lengthText(format.length);
				if (length && format && !canPlay(format)) place.dataset.unplayable = format.name ?? '';
				if (url) image.src = url;
				else if (!image.src) place.dataset.broken = '';
			});
			before?.();
		}
		image.onload = () => (image.style.opacity = '1');
		update(tile);
		return { update, destroy: () => cancel?.() };
	}

	onMount(() => {
		const inputs = ['pointerdown', 'pointermove', 'keydown', 'wheel', 'touchmove'];
		for (const name of inputs) window.addEventListener(name, onInput, { capture: true, passive: true });
		window.addEventListener('keydown', onKey, true);
		window.addEventListener('pointerdown', onPress, true);
		window.addEventListener('click', onAnyClick, true);
		for (const name of ['pointerdown', 'pointermove'] as const) window.addEventListener(name, onPointer, true);
		window.addEventListener('wheel', onWheel, { capture: true, passive: false });
		const touches = ['touchstart', 'touchmove', 'touchend', 'touchcancel'] as const;
		for (const name of touches) window.addEventListener(name, onTouch, { capture: true, passive: false });
		onInput();
		if (galleryState().gallery) goBackTo(1); // the shield has changed
		else push({ folder: '' });
		ready = true;
		if ($folderWanted || $searchWanted) openWanted();
		else show('');
		watchCache();
		api.getRights().then((rights) => {
			if (stopped) return;
			({ signedIn, canDelete } = rights);
			if (signedIn && !home) indexLine.resume();
		});
		const stopSteps = onStep(onHistory);
		return () => {
			stopped = true;
			$galleryAtTop = false;
			$galleryAmong = 'marked';
			$searchOpen = '';
			$chosenFound = $viewedVideo = undefined;
			stopSteps();
			for (const name of inputs) window.removeEventListener(name, onInput, true);
			window.removeEventListener('keydown', onKey, true);
			window.removeEventListener('pointerdown', onPress, true);
			window.removeEventListener('click', onAnyClick, true);
			for (const name of ['pointerdown', 'pointermove'] as const) window.removeEventListener(name, onPointer, true);
			for (const timer of [topTimer, zoomTimer, cacheTimer, noticeTimer, redTimer, closingTimer, hold?.timer]) window.clearTimeout(timer);
			$galleryBars = true;
			window.removeEventListener('wheel', onWheel, true);
			for (const name of touches) window.removeEventListener(name, onTouch, true);
			window.clearTimeout(idleTimer);
			window.clearTimeout(retryTimer);
			if (saveTimer) {
				window.clearTimeout(saveTimer);
				save();
			}
			saveSizes();
			thumbnails.end();
		};
	});

	// Turning the device or resizing the window
	let measured: { width: number; height: number } | undefined;
	function onResize(entry: { width: number; height: number }) {
		if (!measured) [width, height] = [entry.width, entry.height];
		else keepMiddle(() => ([width, height] = [entry.width, entry.height]));
		measured = entry;
	}

	function resizing(node: HTMLElement) {
		const observer = new ResizeObserver(() => onResize({ width: node.clientWidth, height: node.clientHeight }));
		observer.observe(node);
		return { destroy: () => observer.disconnect() };
	}
</script>

{#snippet checkbox(id: string, name: string)}
	{@const checked = chosen.has(id)}
	<button
		type="button"
		role="checkbox"
		class="corner check"
		data-bar
		class:shown={chosen.size}
		aria-checked={checked}
		aria-label="Select {name}"
		onmousedown={keepFocus}
		onclick={() => choose(id)}
	>
		<Icon path={checked ? mdiCheckboxMarked : mdiCheckboxBlankOutline} size="1.1rem" ariaHidden />
	</button>
{/snippet}

<section
	id="gallery"
	class="fixed inset-0 z-150 bg-frame-secondary text-frame-primary"
	class:undo-line={$undoLineShown || $folderLineShown}
	style:--button-count={buttons}
	class:index-line={indexLineShown}
	aria-label="Gallery"
>
	<!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
	<div
		bind:this={list}
		use:resizing
		use:selecting
		id="gallery-list"
		tabindex="-1"
		class:selecting={chosen.size}
		class:tools={names}
		class:closing
		class="relative h-full overflow-x-hidden overflow-y-scroll overscroll-contain outline-none"
		onscroll={onScroll}
		onclick={(event) => {
			if (byTouch && !(event.target as Element).closest('.cell')) showBars();
		}}
	>
		<div class="relative" style="height: {layout.height}px">
			{#if heading}
				{#each groups as { title, count }, i (i)}
					{#if count}
						<h2 style="top: {layout.sections[i].top - heading}px; height: {heading}px"><span class="truncate">{title}</span></h2>
					{/if}
				{/each}
			{/if}
			{#each folderTiles as { index, x, y, tile } (folders[index].id)}
				{@const { id, name, count, cover, mark, where, source, video, whole } = folders[index]}
				<div class="cell" data-cell={id} data-menu={whole ? undefined : ''} data-hold class:menu={menuFor === id} class:leaving={gone.has(id)} class:trashed={trashed.has(id)} style="left: {x}px; top: {y}px; width: {tile}px; height: {tile}px;">
				<button
					type="button"
					class="tile"
					data-folder={id}
					title={where ?? (source ? `${name} (${source})` : name)}
					use:thumbnail={{ photo: cover, video, size: tile }}
					onmousedown={keepFocus}
					onclick={() => open(id)}
				>
					<img alt="" draggable="false" />
					<span class="name">
						{#if tile >= MIN_FOLDER_ICON}
							<Icon path={mdiFolderOutline} size="0.75rem" class="flex-none" ariaHidden />
						{/if}
						<span class="min-w-0 flex-auto truncate">
							{#if names}{name}{#if source && !sources.length}<span class="source"> {source}</span>{/if}{/if}
						</span>
						<span class="flex-none">{count.toLocaleString()}</span>
					</span>
				</button>
				{@render checkbox(id, name)}
				{#if !whole}
					<button
						type="button"
						class="corner heart"
						class:on={mark}
						class:given={justMarked.has(id)}
						data-bar
						aria-label={markLabel(mark, $configStore, name)}
						title="{markLabel(mark, $configStore)}. {RIGHT_FOR_TYPES}"
						use:holdButton={{ opens: true, notMouse: true, onhold: () => chooseMarkOf(id, mark, !!video, true), of: id }}
						onmousedown={keepFocus}
						onclick={() => setMark([id], [], nextMark(mark, $configStore))}
					>
						<Mark {mark} size="1.1rem" given={justMarked.has(id)} splash={justMarked.size === 1} />
					</button>
				{/if}
				{#if deletable && !video}
					<button
						type="button"
						class="corner trash"
						data-bar
						aria-label="Delete the folder {name}"
						title="Delete this folder"
						onmousedown={keepFocus}
						onclick={() => ask([folders[index]], [])}
					>
						<Icon path={mdiTrashCanOutline} size="1.1rem" ariaHidden />
					</button>
				{/if}
				</div>
			{/each}
			{#each photoTiles as { index, x, y, tile } (folder.photos[index].id)}
				{@const { id, name, mark, where, video } = folder.photos[index]}
				<div class="cell" data-cell={id} data-menu data-hold class:menu={menuFor === id} class:leaving={gone.has(id)} class:trashed={trashed.has(id) || (video && $videosLeaving.has(id))} style="left: {x}px; top: {y}px; width: {tile}px; height: {tile}px;">
				<div
					class="tile"
					role="button"
					tabindex="0"
					data-photo={video ? undefined : id}
					data-video={video ? id : undefined}
					title={where ?? name}
					onclick={video ? () => ($viewedVideo = { id, name }) : undefined}
					onkeydown={video ? (event) => event.key === 'Enter' && ($viewedVideo = { id, name }) : undefined}
					use:thumbnail={{ photo: id, video, size: tile }}
				>
					<span class="broken"><Icon path={video ? mdiMovieOffOutline : mdiImageBrokenVariant} size="1.6rem" ariaHidden /></span>
					<img alt={name} draggable="false" />
					{#if video}
						<span class="about">
							<span class="unplayable" title="This video can't play on this device"><Icon path={mdiMovieOffOutline} size="0.9rem" ariaHidden /></span>
							<span class="length"></span>
						</span>
					{/if}
					{#if names && tile >= MIN_NAMED}<span class="name photo"><span class="min-w-0 truncate">{name}</span></span>{/if}
				</div>
				{@render checkbox(id, name)}
				<button
					type="button"
					class="corner heart"
					class:on={mark}
					class:given={justMarked.has(id)}
					data-bar
					aria-label={markLabel(mark, $configStore, name)}
					title="{markLabel(mark, $configStore)}. {RIGHT_FOR_TYPES}"
					onmousedown={keepFocus}
					use:holdButton={{ opens: true, notMouse: true, onhold: () => chooseMarkOf(id, mark, !!video), of: id }}
					onclick={() => setMark([], [id], nextMark(mark, $configStore))}
				>
					<Mark {mark} size="1.1rem" given={justMarked.has(id)} splash={justMarked.size === 1} />
				</button>
				{#if deletable}
					<button
						type="button"
						class="corner trash of-photo"
						use:holdButton={video ? undefined : { color: DELETE_RED, onhold: () => askFolderOf(id, where), of: id }}
						data-bar
						aria-label="Delete {name}"
						title={video ? 'Delete this video' : 'Delete this photo. Hold for 2 seconds to delete its folder.'}
						onmousedown={keepFocus}
						onclick={(event) => (video ? deleteOneVideo(id, event) : deletePhoto(id, event))}
					>
						<Icon path={mdiTrashCanOutline} size="1.1rem" ariaHidden />
					</button>
				{/if}
				</div>
			{/each}
		</div>
		{#if message}
			<div class="absolute inset-x-6 top-1/3 text-center text-lg">
				<p role="status">{message}</p>
				{#if offer}
					<button type="button" id="show-more" class="action mt-4" onmousedown={keepFocus} onclick={offer === 'all' ? showEverywhere : showWhole}>
						{offer === 'all' ? 'Show Marked in All Folders' : 'Show whole folder'}
					</button>
				{/if}
			</div>
		{/if}
	</div>
	{#if swiped}
		<div id="swipe-back" class:right={toLeft} class:full={swiped === 1} style="--swiped: {swiped}" aria-hidden="true">
			<Icon path={mdiArrowLeft} size="1.5rem" ariaHidden />
			<svg viewBox="0 0 100 100" fill="none" stroke="currentColor" stroke-width="7">
				<circle cx="50" cy="50" r="46" pathLength="1" stroke-dasharray="1 1" stroke-dashoffset={1 - swiped} />
			</svg>
		</div>
	{/if}
	<!-- The symbol for the filter menu, the way back to the slideshow and the menu button are over its corners -->
	<header style:--half-notice="{halfNotice}rem" class:away={!topShown} class:for-path={crowded && (notice || unread || caching)} class:in-middle={!crowded && (notice || unread || caching)}>
		<div class="way" data-bar>
			{#if folder.path.length > 1}
				<button type="button" id="gallery-up" class="tool" aria-label="One folder up" title="One folder up" onmousedown={keepFocus} onclick={goUp}>
					<Icon path={mdiArrowUp} size="1.4rem" ariaHidden />
				</button>
			{/if}
			<nav bind:this={crumbs} aria-label="Folders above">
				{#each folder.path as { id, name }, i (id)}
					{#if i}<span aria-hidden="true" class="opacity-60">/</span>{/if}
					{#if i < folder.path.length - 1}
						<button type="button" class="crumb" onmousedown={keepFocus} onclick={() => goBackTo(i + 1)}>{name}</button>
					{:else}
						<span class="crumb" aria-current="page">{name}</span>
					{/if}
				{:else}
					<span class="crumb">{loaded ? topName : ''}</span>
				{/each}
			</nav>
		</div>
		{#if chosen.size}
			<div class="chosen" data-bar>
				<span role="status">{chosen.size.toLocaleString()}{' '}<span class="word">selected</span></span>
				<div class="relative">
					<button
						type="button"
						id="mark-chosen"
						class="action"
						aria-label="Mark as a type of favorite"
						title="Mark as a type of favorite"
						aria-expanded={marking}
						onmousedown={keepFocus}
						onclick={() => (marking = !marking)}
					>
						<Mark mark={chosenMark} size="1.2rem" />
					</button>
					{#if marking}<MarkMenu types={typesInUse} current={chosenMark} onchoose={markChosen} />{/if}
				</div>
				{#if signedIn && chosenVideos < chosenCount}
					<button type="button" id="index-chosen" class="action" onmousedown={keepFocus} onclick={askIndex}>Index</button>
				{/if}
				{#if deletable && canMoveChosen}
					<button type="button" id="move-chosen" class="action" onmousedown={keepFocus} onclick={askMove}>Move</button>
				{/if}
				{#if deletable && canRenameChosen}
					<button type="button" id="rename-chosen" class="action" onmousedown={keepFocus} onclick={askRename}>Rename</button>
				{/if}
				{#if deletable && canDeleteChosen}
					<button type="button" id="delete-chosen" class="action" onmousedown={keepFocus} onclick={askChosen}>Delete</button>
				{/if}
				<button type="button" id="clear-chosen" class="action" onmousedown={keepFocus} onclick={clearChosen}>Clear</button>
			</div>
		{/if}
	</header>
	{#if notice || unread || caching}
		<p id="gallery-notice" role="status" class:for-path={crowded} style={crowded ? `right: ${taken}rem` : ''}>
			<span>{notice || (unread ? `Reading dates… ${unread.toLocaleString()} left` : '') || 'Caching files'}</span>
		</p>
	{/if}
	<div class="zoom" class:away={!zoomShown} data-bar>
		<!-- It gives the focus back, so that the space bar stays for scrolling -->
		<div class="track">
		<input
			type="range"
			id="gallery-size"
			aria-label="Size of the tiles"
			title="Size"
			min={0}
			max={steps.length - 1}
			value={steps.length - 1 - step}
			oninput={onSlider}
			onpointerup={() => list.focus({ preventScroll: true })}
		/>
		</div>
		<button
			type="button"
			id="gallery-names"
			class="tool"
			aria-label="Show the names"
			title="Show the names{touchOnly ? ' and buttons' : ''}"
			aria-pressed={names}
			onmousedown={keepFocus}
			onclick={toggleNames}
		>
			<Icon path={mdiInformationVariant} size="1.4rem" ariaHidden />
		</button>
	</div>
	<IndexLine bind:this={indexLine} bind:present={indexLineShown} shown={zoomShown} />
	{#if indexing}
		<IndexQuestion {...indexing} oncancel={() => (indexing = undefined)} onstart={startIndex} />
	{/if}
	{#if moving}
		<MoveQuestion what={moving.what} folders={moving.folders} photos={moving.photos} videos={moving.video} oncancel={() => (moving = undefined)} onstart={followMove} />
	{/if}
	{#if renaming}
		<RenameQuestion folder={renaming} videos={renaming.video} oncancel={() => (renaming = undefined)} onstart={followMove} />
	{/if}
	{#if asking}
		<DeleteQuestion title={asking.title} plan={asking.plan} problem={asking.problem} word={wordFor(asking.video)} oncancel={() => (asking = undefined)} ondelete={deletePlanned} />
	{/if}
</section>

<style>
	#gallery {
		--row: 3.6rem;
		--buttons: calc(0.6rem + var(--button-count) * var(--button-step)); /* the room for those at the top right */
		--undo-line: 0rem;
		--index-line: calc(1.5rem + var(--undo-line));
	}
	#gallery.undo-line {
		--undo-line: 3.6rem;
	}
	/* Over the photos, which stay visible and can be pressed between the controls */
	header {
		position: absolute;
		inset: 0 0 auto;
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		justify-content: flex-end;
		padding: 0 var(--buttons) 1.2rem 3.6rem;
		pointer-events: none;
		background: linear-gradient(
			color-mix(in srgb, var(--secondary-color) 88%, transparent) 45%,
			color-mix(in srgb, var(--secondary-color) 60%, transparent) 75%,
			transparent
		);
	}
	header,
	.zoom {
		transition:
			opacity 0.2s,
			visibility 0.2s;
	}
	header.away,
	.zoom.away {
		opacity: 0;
		visibility: hidden;
	}
	.way,
	.chosen {
		display: flex;
		align-items: center;
		height: var(--row);
		pointer-events: auto;
	}
	.way {
		flex: 1 1 0;
		min-width: 0;
		pointer-events: none;
	}
	.way > :global(*) {
		pointer-events: auto;
	}
	#swipe-back {
		position: fixed;
		top: 50%;
		left: 1rem;
		display: grid;
		place-items: center;
		width: 3rem;
		height: 3rem;
		border-radius: 50%;
		pointer-events: none;
		background: color-mix(in srgb, var(--secondary-color) 75%, transparent);
		opacity: calc(0.3 + 0.7 * var(--swiped));
		transform: translate(calc((var(--swiped) - 1) * 2rem), -50%);
	}
	#swipe-back.right {
		right: 1rem;
		left: auto;
		transform: translate(calc((1 - var(--swiped)) * 2rem), -50%);
	}
	#swipe-back.full {
		background: var(--primary-color);
		color: var(--secondary-color);
	}
	#swipe-back svg:last-child {
		position: absolute;
		inset: 0;
		transform: rotate(-90deg);
	}
	/* The text is smaller than elsewhere, and the symbols are not */
	nav,
	.chosen {
		font-size: var(--bar-text);
	}
	.chosen {
		flex: none;
		gap: 0.6rem;
		padding: 0 0.6rem;
		white-space: nowrap;
	}
	/* All buttons have to fit in the row of a phone */
	@media (max-width: 460px) {
		.chosen .word {
			position: absolute;
			clip-path: inset(50%);
		}
	}
	@media (min-width: 641px) {
		header {
			flex-wrap: nowrap;
		}
	}
	/* In the middle of the bar at the top, or in the place of the path. It stays there when the bar goes away. */
	#gallery-notice {
		position: absolute;
		inset: 0 0 auto;
		display: flex;
		align-items: center;
		justify-content: center;
		min-height: var(--row);
		pointer-events: none;
	}
	#gallery-notice span {
		padding: 0.15rem 0.6rem;
		border-radius: 0.4rem;
		background: color-mix(in srgb, var(--panel-color) 45%, transparent);
		color: var(--panel-text-color);
		font-size: 0.64rem;
		line-height: 1.3;
		text-shadow: 0 0 3px var(--panel-color);
	}
	/* As large as the titles in the bar, except on touch screens */
	@media not all and (hover: none) and (pointer: coarse) {
		#gallery-notice span {
			font-size: var(--bar-text);
		}
	}
	#gallery-notice.for-path {
		left: 5.7rem;
		justify-content: flex-start;
	}
	.for-path nav {
		visibility: hidden;
	}
	.in-middle nav {
		max-width: calc(50vw - 7.2rem - var(--half-notice));
	}
	nav {
		display: flex;
		flex: 0 1 auto;
		align-items: center;
		gap: 0.4rem;
		min-width: 0;
		overflow-x: auto;
		scrollbar-width: none;
		white-space: nowrap;
	}
	.zoom {
		position: absolute;
		right: 1.5rem;
		bottom: 1.5rem;
		display: flex;
		align-items: center;
		height: 2.75rem;
		gap: 0.3rem;
	}
	.zoom .tool {
		background: color-mix(in srgb, var(--secondary-color) 70%, transparent);
	}
	.zoom .tool[aria-pressed='true'] {
		background: color-mix(in srgb, var(--primary-color) 25%, var(--secondary-color) 60%);
	}
	.track {
		position: relative;
		display: flex;
		align-items: center;
		height: 100%;
		padding: 0 1rem;
		isolation: isolate;
	}
	/* Close around the slider, while a finger can also press beside it */
	.track::before {
		position: absolute;
		z-index: -1;
		inset: 0.65rem 0.5rem;
		border-radius: 0.75rem;
		background: color-mix(in srgb, var(--secondary-color) 70%, transparent);
		content: '';
	}
	/* Above the lines, where there is no room beside them */
	@media (max-width: 900px) {
		.zoom {
			right: 1rem;
			bottom: calc(1.5rem + var(--undo-line));
			transition:
				bottom 0.2s,
				opacity 0.2s,
				visibility 0.2s;
		}
		.index-line .zoom {
			bottom: calc(5.1rem + var(--undo-line));
		}
	}
	.crumb {
		padding: 0.4rem 0.3rem;
		line-height: 1.6;
	}
	button.crumb {
		cursor: pointer;
		text-decoration: underline;
		text-underline-offset: 0.2em;
	}
	.tool {
		display: grid;
		flex: none;
		width: 2.1rem;
		height: 2.1rem;
		place-items: center;
		border-radius: 0.5rem;
		cursor: pointer;
	}
	.tool[aria-pressed='true'] {
		background: color-mix(in srgb, currentColor 20%, transparent);
	}
	/* A touch screen would keep it after a tap, as if it was on */
	@media (hover: hover) {
		.tool:hover {
			background: color-mix(in srgb, currentColor 20%, transparent);
		}
	}
	#gallery-size {
		width: 13.2rem;
		accent-color: currentColor;
		touch-action: none;
	}
	/* Large enough for a finger, like the sliders in the quick menu */
	@media (pointer: coarse) {
		#gallery-size {
			height: 2.75rem;
		}
	}
	.cell {
		position: absolute;
	}
	.corner {
		position: absolute;
		top: 0;
		display: grid;
		width: min(2.1rem, 38%);
		aspect-ratio: 1;
		place-items: center;
		color: #fff;
		cursor: pointer;
		filter: drop-shadow(0 0 2px #000) drop-shadow(0 0 3px rgb(0 0 0 / 80%));
	}
	.trash,
	.check {
		right: 0;
	}
	.heart {
		left: 0;
	}
	.check {
		top: auto;
		bottom: 0;
	}
	.heart,
	.trash {
		--hold-inset: 8%;
	}
	/* Room for the box */
	.selecting .name {
		padding-right: min(2.1rem, 38%);
	}
	/* With a mouse, only on the one that it is on, until something is selected */
	@media (hover: hover) {
		.corner {
			width: min(2.1rem, 33%);
		}
		.check:not(.shown, :focus-visible) {
			opacity: 0;
		}
		.cell:hover .check {
			opacity: 1;
		}
		/* A tap goes to the photo until it shows */
		.heart:not(:focus-visible),
		.trash:not(:focus-visible) {
			opacity: 0;
			pointer-events: none;
		}
		.heart.on {
			opacity: 1;
		}
		.selecting .name,
		.cell:hover .name {
			padding-right: min(2.1rem, 33%);
		}
		.cell:hover .heart,
		.cell:hover .trash {
			opacity: 1;
			pointer-events: auto;
		}
	}
	@media (hover: none) {
		.check:not(.shown),
		.heart,
		.trash {
			display: none;
		}
		.tools:not(.selecting) :is(.heart, .trash) {
			display: grid;
		}
	}
	#gallery-list {
		touch-action: pan-y; /* the browser scrolls, and leaves swipes to a side to this page */
	}
	#gallery-list .heart.given {
		display: grid;
		opacity: 1;
	}
	/* The one that the list of the right click is for */
	.cell.menu::after {
		content: '';
		position: absolute;
		inset: 0;
		pointer-events: none;
		outline: 2px solid #fff;
		outline-offset: -2px;
		box-shadow: inset 0 0 0 3px rgb(0 0 0 / 70%);
	}
	/* The splash goes over the tiles beside it */
	.cell:has(.given) {
		z-index: 1;
	}
	/* Into the trash can at its top right */
	.trashed {
		pointer-events: none;
	}
	.trashed .tile {
		opacity: 0;
		transform: scale(0);
		transform-origin: calc(100% - 1.05rem) 1.05rem;
		transition:
			transform 0.33s ease-in,
			opacity 0.1s 0.23s;
	}
	#gallery-list .trashed :is(.heart, .check) {
		display: none;
	}
	#gallery-list .trashed .trash {
		display: grid;
		opacity: 0;
		animation: trashed 0.6s;
	}
	@keyframes trashed {
		0%,
		60% {
			opacity: 1;
		}
	}
	.closing .cell {
		transition:
			left 0.2s,
			top 0.2s;
	}
	@media (prefers-reduced-motion: reduce) {
		.trashed .tile,
		.closing .cell {
			transition: none;
		}
	}
	.leaving {
		opacity: 0.4;
	}
	.cell:has([aria-checked='true']) .tile {
		outline: 4px solid currentColor;
		outline-offset: -4px;
	}
	.cell:has([aria-checked='true']) img {
		filter: brightness(0.6);
	}
	.action {
		padding: 0.35rem 0.8rem;
		border-radius: 0.5rem;
		cursor: pointer;
		background: color-mix(in srgb, currentColor 18%, transparent);
	}
	h2 {
		position: absolute;
		left: 0;
		display: flex;
		align-items: center;
		max-width: 100%;
		padding: 0 0.6rem;
		font-size: 0.85rem;
		opacity: 0.8;
	}
	.tile {
		position: absolute;
		inset: 0;
		width: 100%;
		height: 100%;
		overflow: hidden;
		cursor: pointer;
		-webkit-touch-callout: none;
		user-select: none;
		background: color-mix(in srgb, currentColor 12%, transparent);
	}
	.tile:focus-visible {
		outline: 3px solid currentColor;
		outline-offset: -3px;
	}
	.tile img {
		position: absolute;
		inset: 0;
		width: 100%;
		height: 100%;
		object-fit: cover;
		opacity: 0;
		transition: opacity 0.12s;
	}
	.broken {
		position: absolute;
		inset: 0;
		display: none;
		place-items: center;
		opacity: 0.5;
	}
	.tile:global([data-broken]) .broken {
		display: grid;
	}
	/* At the bottom right, above the name, and beside the box while that shows */
	.about {
		position: absolute;
		bottom: 0.3rem;
		right: 0.3rem;
		display: flex;
		align-items: center;
		gap: 0.25rem;
		padding: 0.05rem 0.3rem;
		border-radius: 0.3rem;
		background: rgb(0 0 0 / 60%);
		color: #fff;
		font-size: 0.7rem;
		line-height: 1.4;
		pointer-events: none;
	}
	.about:not(:has(.length:not(:empty))) {
		display: none;
	}
	.about:has(~ .name) {
		bottom: 1.35rem;
	}
	.selecting .about,
	.cell:has([aria-checked='true']) .about {
		right: min(2.2rem, 38%);
	}
	@media (hover: hover) {
		.cell:hover .about {
			right: min(2.2rem, 33%);
		}
	}
	.unplayable {
		display: none;
	}
	.tile:global([data-unplayable]) .unplayable {
		display: block;
	}
	/* There is no room for both on a phone */
	.tile:global([data-unplayable]) .length {
		display: none;
	}
	.tile:global([data-unplayable]) img {
		filter: grayscale(0.8) brightness(0.6);
	}
	.name {
		position: absolute;
		inset: auto 0 0;
		display: flex;
		align-items: center;
		gap: 0.35rem;
		padding: 1rem 0.35rem 0.25rem;
		background: linear-gradient(transparent, rgb(0 0 0 / 75%));
		color: rgb(255 255 255 / 80%);
		font-size: 0.57rem;
		text-align: left;
	}
	.source {
		margin-left: 0.3em;
		font-size: 0.85em;
		opacity: 0.75;
	}
	.name.photo {
		pointer-events: none;
	}
	/* A selection gets its own line, as wide as the screen. */
	@media (max-width: 640px) {
		.way {
			flex-basis: 3rem; /* so that there is never room beside it */
		}
		.chosen {
			flex: 0 0 calc(100% + var(--buttons) + 2.4rem);
			order: 1;
			justify-content: flex-end;
			height: 2.8rem;
			margin: 0 calc(0.6rem - var(--buttons)) 0 -3rem;
			padding: 0;
			pointer-events: none;
		}
		.chosen {
			gap: 0.35rem;
			font-size: 0.765rem;
		}
		.chosen > :global(*) {
			pointer-events: auto;
		}
		.chosen .action {
			padding: 0.35rem 0.55rem;
		}
		header {
			row-gap: 0;
		}
		#gallery-size {
			width: 9.6rem;
		}
	}
	@media (max-width: 374px) {
		.chosen {
			gap: 0.2rem;
		}
		.chosen .action {
			padding-inline: 0.42rem;
		}
	}
</style>
