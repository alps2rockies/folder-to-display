<script lang="ts">
	import * as api from '$lib/index';
	import { onMount, tick, untrack } from 'svelte';
	import { configStore } from '$lib/stores/config.store';
	import { isTallAsset, isWideAsset } from '$lib/constants/asset-type';
	import { cropPosition } from '$lib/constants/crop';
	import { gridLayout, gridMovement } from '$lib/constants/grid';
	import { enter, leave, pickKind, type Kind } from '$lib/constants/transitions';
	import { gridTiming } from '$lib/constants/timing';
	import { gridPhotoCount, gridSizeTried, slideshowShown } from '$lib/stores/grid.store';
	import { followFavorites } from '$lib/hooks/favoriteFilter';
	import { adminOpen, removedPhotos, showPause, slideshowWaits } from '$lib/stores/viewer.store';
	import { authSecretStore, clientIdentifierStore } from '$lib/stores/persist.store';
	import { applyBaseFontSize } from '$lib/hooks/useTheme';
	import { page } from '$app/state';
	import KeyboardShortcuts from '../elements/keyboard-shortcuts.svelte';
	import ErrorElement from '../elements/error-element.svelte';
	import LoadingElement from '../elements/LoadingElement.svelte';
	import { openingDone } from '$lib/opening';
	import CacheMessage from '../elements/cache-message.svelte';
	import GridControls from './grid-controls.svelte';
	import { ProgressBarStatus } from '../elements/progress-bar.types';

	// A photo ready to display: its image is already downloaded and decoded
	interface Photo {
		asset: api.AssetResponseDto;
		url: string;
		size: number; // of the copy, from COPY_SIZES
	}

	// A photo on screen. With a span of 2 it also covers the cell to the right of `cell`, or below it
	// where tall photos take two.
	interface Tile {
		id: number;
		cell: number;
		column: number; // also of those that are off the screen
		row: number;
		span: 1 | 2;
		photo: Photo;
		kind: Kind;
		fade: number; // ms, until it is there
		zoomIn: boolean;
		direction: number; // of its slow movement, from 0 to 3
	}

	// A photo that was on screen before, and where
	interface Place {
		cell: number;
		span: 1 | 2;
		asset: api.AssetResponseDto;
	}

	const authsecret = page.url.searchParams.get('authsecret');
	if (authsecret && authsecret != $authSecretStore) authSecretStore.set(authsecret);
	api.init();

	// Longest edge of the copies the server makes for grids. The last one is its Max image size.
	const COPY_SIZES = [400, 800, Infinity];
	const RESIZE_WAIT_MS = 250;
	const REPORT_MS = 60000;
	const LOAD_MS = 200; // after the last change of the size, photos are loaded for it
	const KEEP_MS = 1500; // and those that have left the screen are kept, in case they come back
	const GLIDE_MS = 75; // how quickly the grid follows a new size
	const EMPTY_FADE_MS = 400; // for a photo in an empty place
	const MOST_RESIZED = 60; // photos. More of them are stretched a little on the way, which is less work.
	const SLOW_MS = 40; // for a frame
	const settings = $derived({ ...$configStore, gridSize: $gridSizeTried?.size ?? $configStore.gridSize });
	const wantedLayout = () => gridLayout(settings, window.innerWidth, window.innerHeight);
	let layout = $state.raw(wantedLayout());
	let version = 0; // goes up when the grid is laid out again
	const columns = $derived(layout.columns);
	const rows = $derived(layout.rows);
	const cellCount = $derived(columns * rows);
	const step = $derived(layout.doubles === 'tall' ? columns : 1); // from a photo's first cell to its second

	const MAX_WAITING = 8;
	const MAX_PAGES = 10; // to go back
	const MIN_TURN_MS = 500; // between whole pages, because faster flashing can be harmful
	const DOWNLOADS = 6; // at once

	let tiles: Tile[] = $state.raw([]);
	let outside: Tile[] = $state.raw([]); // those that a larger size has moved off the screen, for a while
	const timing = $derived(gridTiming(settings, tiles.length));
	const fadeMs = $derived(timing.fade * 1000);
	let status: ProgressBarStatus = $state(ProgressBarStatus.Playing);
	let cursorVisible = $state(false);
	let authError = $state(false);
	let failed = $state(false);
	let loading = $state(true);
	let waiting = $state(false); // photos are late: for empty cells, or for changes that are due
	let behind = false; // a change was due with no photo ready, until enough are ready again

	let queue: api.AssetResponseDto[] = []; // waiting to be downloaded
	let ready: Photo[] = []; // downloaded, waiting for a cell
	let filling: Promise<void> | undefined;
	let fillAgain = false;
	let fetching: Promise<void> | undefined;
	let repeats = false; // there are too few photos to fill the grid without repeating some
	let stopped = false;
	let splashEnded = false; // no photos are shown before that
	let order: number[] = []; // cells not yet changed in this round
	let busyUntil: number[] = [];
	let changedAt: number[] = [];
	let history: Place[][] = []; // what each change replaced, since the last whole page
	let pages: { places: Place[]; history: Place[][] }[] = []; // left by going forward
	let nextId = 1;
	const leaving = new Map<number, Kind>(); // how a removed tile leaves: like the one replacing it
	let sinceNarrow = 0; // photos downloaded since the last one that needs a single cell
	let turning: 'left' | 'right' | undefined; // to a whole other page, until the transition has ended
	let turnLoading: typeof turning = $state(); // the same, but only until the photos are there
	let filled = false; // the first photos are all on screen
	let timer: number | undefined;
	let cursorTimer: number | undefined;
	let resizeTimer: number | undefined;
	let loadTimer: number | undefined; // while the size still changes
	let keepTimer: number | undefined;
	let lastAt = { x: 0, y: 0 };

	function wantedSpan(asset: api.AssetResponseDto): 1 | 2 {
		const double =
			layout.doubles === 'wide'
				? isWideAsset(asset)
				: layout.doubles === 'tall' && isTallAsset(asset);
		return double ? 2 : 1;
	}

	function wantedSize(asset: api.AssetResponseDto) {
		const double = wantedSpan(asset) === 2;
		const width = (window.innerWidth / columns) * (double && layout.doubles === 'wide' ? 2 : 1);
		const height = (window.innerHeight / rows) * (double && layout.doubles === 'tall' ? 2 : 1);
		const pixels = Math.max(width, height) * window.devicePixelRatio * 1.5; // sharp even when cropped
		return COPY_SIZES.find((size) => pixels <= size)!;
	}

	async function download(asset: api.AssetResponseDto): Promise<Photo> {
		const size = wantedSize(asset);
		const address = api.getAssetStreamUrl(asset.id, $clientIdentifierStore);
		const blob = await api.downloadPhoto(async () => {
			const res = await fetch(size === Infinity ? address : `${address}&size=${size}`, {
				headers: { Authorization: 'Bearer ' + $authSecretStore }
			});
			if (!res.ok) throw new Error(`Photo ${asset.id}: status ${res.status}`);
			return res.blob();
		});
		const url = URL.createObjectURL(blob);
		const image = new Image();
		image.src = url;
		await image.decode();
		return { asset, url, size };
	}

	function inUse() {
		const ids = new Set(ready.map((x) => x.asset.id));
		for (const tile of [...tiles, ...outside]) ids.add(tile.photo.asset.id);
		return ids;
	}

	// Shared, so that simultaneous downloads don't each ask for a batch
	function fetchMore() {
		fetching ??= requestAssets().finally(() => (fetching = undefined));
		return fetching;
	}

	async function requestAssets() {
		const res = await api.getAssets({ clientIdentifier: $clientIdentifierStore });
		if (res.status != 200) {
			authError = res.status == 401;
			throw new Error(`Asset list: status ${res.status}`);
		}
		const used = inUse();
		queue = [...queue.filter((asset) => !used.has(asset.id)), ...res.data];
	}

	// Photos to download: enough for every empty cell, or else for the next changes
	function needed() {
		if (loadTimer !== undefined) return 0;
		if (!splashEnded) return cellCount - ready.length;
		if (turnLoading === 'right') return missingForPage();
		const empty = owners().filter((tile) => !tile).length;
		const soon = Math.ceil(3 / timing.gap); // for 3 seconds
		return empty || Math.max(soon, 3) - ready.length;
	}

	function checkWaiting() {
		if (needed() <= 0) behind = false;
		waiting = behind || !!turnLoading || (splashEnded ? owners().includes(undefined) : needed() > 0);
	}

	// Downloads what is needed. Calling it again meanwhile makes it check once more before it ends.
	function fill() {
		fillAgain = true;
		filling ??= (async () => {
			while (fillAgain && !stopped) {
				fillAgain = false;
				await downloadNeeded();
			}
			filling = undefined;
			behind = false;
			waiting = !!turnLoading; // nothing more is coming, except for a page
		})();
		checkWaiting();
		return filling;
	}

	// Downloads photos, a few at once, while more than those on their way are needed
	async function downloadNeeded() {
		try {
			let fetches = 0;
			const pending = new Map<string, Promise<Photo>>();
			const worker = async () => {
				while (!stopped) {
					if (pending.size >= needed()) {
						if (!pending.size) return;
						// Once the last cell is filled, more are needed for the next changes
						await Promise.race(pending.values()).catch(() => {});
						continue;
					}
					const used = inUse();
					let index = queue.findIndex((x) => !used.has(x.id) && !pending.has(x.id));
					if (index < 0 && repeats && queue.length) index = 0;
					if (index < 0) {
						// Everything queued is already on screen: ask for more, within reason
						if (!fetching && ++fetches > Math.ceil(cellCount / 25) + 4) {
							if (repeats || !queue.length) return;
							repeats = true;
							fetches = 0;
							continue;
						}
						await fetchMore();
						continue;
					}
					const [asset] = queue.splice(index, 1);
					// Asks for the next batch in time, so that a fast grid doesn't wait for it
					if (queue.length < 1 / timing.gap) fetchMore().catch(() => {});
					const downloading = download(asset);
					pending.set(asset.id, downloading);
					try {
						const photo = await downloading;
						if (stopped) return URL.revokeObjectURL(photo.url);
						ready.push(photo);
						sinceNarrow = wantedSpan(asset) === 1 ? 0 : sinceNarrow + 1;
						fetches = 0;
						fillEmptyCells(MAX_WAITING);
						checkWaiting();
					} catch (err) {
						console.warn('Skipping photo:', err);
					} finally {
						pending.delete(asset.id);
					}
				}
			};
			await Promise.all(Array.from({ length: DOWNLOADS }, worker));
		} catch (err) {
			console.warn(err);
			if (loading) failed = true;
		}
	}

	// The tile covering each cell
	function owners() {
		const covering: (Tile | undefined)[] = Array(cellCount).fill(undefined);
		for (const tile of tiles) {
			covering[tile.cell] = tile;
			if (tile.span === 2) covering[tile.cell + step] = tile;
		}
		return covering;
	}

	// Puts photos on screen in place of the tiles they cover, and returns those tiles
	function show(added: { cell: number; span: 1 | 2; photo: Photo }[]) {
		const covered = new Set(
			added.flatMap(({ cell, span }) => (span === 2 ? [cell, cell + step] : [cell]))
		);
		const removed = tiles.filter(
			(tile) => covered.has(tile.cell) || (tile.span === 2 && covered.has(tile.cell + step))
		);
		const kind = removed.length ? pickKind($configStore.transition, true) : 'crossfade';
		for (const { id } of removed) leaving.set(id, kind);
		tiles = [
			...tiles.filter((tile) => !removed.includes(tile)),
			...added.map((tile) => ({
				...tile,
				column: tile.cell % columns,
				row: Math.floor(tile.cell / columns),
				id: nextId++,
				kind,
				fade: removed.length ? fadeMs : Math.min(fadeMs, EMPTY_FADE_MS),
				zoomIn: Math.random() < 0.5,
				direction: Math.floor(Math.random() * 4)
			}))
		];
		const now = performance.now();
		for (const cell of covered) {
			changedAt[cell] = now;
			busyUntil[cell] = now + Math.max(fadeMs, 50);
		}
		// Free the old images once they are gone
		for (const { id, photo } of removed) {
			window.setTimeout(() => {
				URL.revokeObjectURL(photo.url);
				leaving.delete(id);
			}, fadeMs + 500);
		}
		return removed;
	}

	// Whether two cells one step apart are next to each other, and not on different edges
	const beside = (a: number, b: number) =>
		b >= 0 &&
		b < cellCount &&
		(layout.doubles === 'tall' || Math.floor(a / columns) === Math.floor(b / columns));

	// The other cell of a pair that a two-cell photo could take, or -1
	function partner(cell: number, isFree: (cell: number) => boolean) {
		const sides = Math.random() < 0.5 ? [cell + step, cell - step] : [cell - step, cell + step];
		return sides.find((side) => beside(cell, side) && isFree(side)) ?? -1;
	}

	// Finds photos in `ready` that fit exactly at this cell
	function placeAt(cell: number, covering: (Tile | undefined)[], now: number) {
		const idle = (i: number) => (busyUntil[i] ?? 0) <= now;
		const tile = covering[cell];
		const first = tile?.cell ?? cell;
		if (!idle(first) || (tile?.span === 2 && !idle(first + step))) return;
		const narrow = ready.filter((photo) => wantedSpan(photo.asset) === 1);

		// The photo that has waited longest goes first, if it fits here
		for (const photo of ready) {
			if (tile?.span === 2) {
				if (wantedSpan(photo.asset) === 2) return [{ cell: first, span: 2 as const, photo }];
				if (narrow.length > 1) {
					return narrow
						.slice(0, 2)
						.map((x, i) => ({ cell: first + i * step, span: 1 as const, photo: x }));
				}
			} else if (wantedSpan(photo.asset) === 1) {
				return [{ cell, span: 1 as const, photo }];
			} else {
				const other = partner(cell, (i) => covering[i]?.span !== 2 && idle(i));
				if (other >= 0) return [{ cell: Math.min(cell, other), span: 2 as const, photo }];
				// With only photos that take two, a leftover single cell would never change
				const alone = partner(cell, (i) => covering[i]?.span !== 2) < 0;
				if (alone && sinceNarrow > 20) return [{ cell, span: 1 as const, photo }];
			}
		}
	}

	// The cells for a new round, longest unchanged first. A little chance keeps it from becoming a
	// pattern, while every photo still stays for about the same time.
	function newRound() {
		const chance = timing.time * 1000 * 0.3;
		return Array.from({ length: cellCount }, (_, cell) => ({
			cell,
			turn: (changedAt[cell] ?? 0) + Math.random() * chance
		}))
			.sort((a, b) => a.turn - b.turn)
			.map(({ cell }) => cell);
	}

	// Changes a photo in a random place, each cell once per round; cells still fading are left alone
	function change() {
		const now = performance.now();
		if (!ready.length) behind = true;
		for (let pass = 0; pass < 2 && ready.length; pass++) {
			if (pass || !order.length) order = newRound();
			for (const cell of order) {
				const added = placeAt(cell, owners(), now);
				if (!added) continue;
				const used = added.map((x) => x.photo);
				ready = ready.filter((photo) => !used.includes(photo));
				history.push(
					show(added).map((old) => ({ cell: old.cell, span: old.span, asset: old.photo.asset }))
				);
				const covered = added.flatMap((x) => (x.span === 2 ? [x.cell, x.cell + step] : [x.cell]));
				order = order.filter((x) => !covered.includes(x));
				pass = 2;
				break;
			}
		}
		if (history.length > MAX_PAGES * cellCount) history.shift();
		fill();
	}

	function stopTimer() {
		window.clearTimeout(timer);
		timer = undefined;
	}

	// Changes are timed from the one before, so that their own work doesn't slow down the grid
	function schedule(from = performance.now()) {
		stopTimer();
		if (stopped || turning || $slideshowWaits || status === ProgressBarStatus.Paused) return;
		const due = Math.max(from + timing.gap * 1000, performance.now());
		timer = window.setTimeout(() => {
			change();
			schedule(due);
		}, due - performance.now());
	}

	// Or goes on, with a hold, a key or the sign
	function pause() {
		showPause(status === ProgressBarStatus.Paused ? 'play' : 'pause');
		status =
			status === ProgressBarStatus.Paused ? ProgressBarStatus.Playing : ProgressBarStatus.Paused;
		schedule();
	}

	// Fills a whole page with these photos in their order, or returns nothing if they aren't enough.
	// With `crop`, a photo that takes two may also get a single cell.
	function composePage(photos: Photo[], crop: boolean) {
		const left = [...photos];
		const taken: boolean[] = Array(cellCount).fill(false);
		const page: { cell: number; span: 1 | 2; photo: Photo }[] = [];
		for (let cell = 0; cell < cellCount; cell++) {
			if (taken[cell]) continue;
			const pair = !!layout.doubles && beside(cell, cell + step) && !taken[cell + step];
			let index = left.findIndex((photo) => pair || wantedSpan(photo.asset) === 1);
			if (index < 0 && crop && left.length) index = 0;
			if (index < 0) return;
			const [photo] = left.splice(index, 1);
			const span = pair ? wantedSpan(photo.asset) : 1;
			if (span === 2) taken[cell + step] = true;
			page.push({ cell, span, photo });
		}
		return page;
	}

	// With only photos that take two, single cells left over would otherwise wait too long
	const nextPage = () => composePage(ready, ready.length >= cellCount + MAX_WAITING);

	function missingForPage() {
		const cells = ready.reduce((sum, photo) => sum + wantedSpan(photo.asset), 0);
		return Math.max(cellCount - cells, nextPage() ? 0 : 1);
	}

	const placesOf = (shown: Tile[]): Place[] =>
		shown.map(({ cell, span, photo }) => ({ cell, span, asset: photo.asset }));

	// Changes the whole page. The current one stays until the photos for the other are loaded.
	async function turn(way: 'left' | 'right', load: () => Promise<boolean>) {
		if (turning || !filled) return;
		stopTimer();
		turning = turnLoading = way;
		checkWaiting();
		const before = version;
		const stale = () => stopped || before !== version; // laying out again also ends this
		let shown = false;
		try {
			shown = await load();
		} catch (err) {
			console.warn(err);
		}
		if (stale()) return;
		turnLoading = undefined;
		checkWaiting();
		if (shown) {
			order = [];
			fill();
			await new Promise((resolve) => window.setTimeout(resolve, Math.max(fadeMs, MIN_TURN_MS)));
			if (stale()) return;
		}
		turning = undefined;
		schedule();
	}

	function next() {
		turn('right', async () => {
			const before = version;
			await fill();
			if (stopped || before !== version) return false;
			const page = nextPage() ?? composePage(ready, true);
			if (!page) return false; // the server can't be reached
			const used = new Set(page.map((x) => x.photo));
			ready = ready.filter((photo) => !used.has(photo));
			pages = [...pages, { places: placesOf(tiles), history }].slice(-MAX_PAGES);
			history = [];
			show(page);
			return true;
		});
	}

	// The page before the last one, or else as it was before each cell changed once
	function previousPage() {
		const last = pages.at(-1);
		if (last) return { ...last, pages: pages.slice(0, -1) };
		let places = placesOf(tiles);
		const older = [...history];
		const undone = new Set<number>();
		while (older.length && undone.size < cellCount) {
			const replaced = older.pop()!;
			const cells = new Set(replaced.flatMap((x) => cellsOf(x)));
			places = [...places.filter((x) => !cellsOf(x).some((cell) => cells.has(cell))), ...replaced];
			for (const cell of cells) undone.add(cell);
		}
		return undone.size ? { places, history: older, pages } : undefined;
	}

	const cellsOf = ({ cell, span }: { cell: number; span: 1 | 2 }) =>
		span === 2 ? [cell, cell + step] : [cell];

	function back() {
		const previous = previousPage();
		if (!previous) return;
		turn('left', async () => {
			const before = version;
			const same = (x: Place) =>
				tiles.some((t) => t.cell === x.cell && t.span === x.span && t.photo.asset.id === x.asset.id);
			const wanted = previous.places.filter((x) => !same(x));
			const added: { cell: number; span: 1 | 2; photo: Photo }[] = [];
			const worker = async () => {
				for (let x = wanted.shift(); x && !stopped && before === version; x = wanted.shift()) {
					try {
						added.push({ cell: x.cell, span: x.span, photo: await download(x.asset) });
					} catch (err) {
						console.warn('Skipping photo:', err);
					}
				}
			};
			await Promise.all(Array.from({ length: DOWNLOADS }, worker));
			if (stopped || before !== version) {
				for (const { photo } of added) URL.revokeObjectURL(photo.url);
				return false;
			}
			if (!added.length) return false;
			({ history, pages } = previous);
			show(added);
			return true;
		});
	}

	// Puts downloaded photos into empty cells. Those that take two wait a little for two free neighbours.
	function fillEmptyCells(waiting: number) {
		if (!splashEnded) return;
		for (;;) {
			const covering = owners();
			const pairs = (a: number, b: number) => beside(a, b) && !covering[b];
			const free = covering.flatMap((tile, cell) => (tile ? [] : [cell]));
			if (!free.length || !ready.length) return;
			const pair = layout.doubles ? free.find((cell) => pairs(cell, cell + step)) : undefined;
			const alone = free.find(
				(cell) => !pairs(cell, cell + step) && !pairs(cell, cell - step)
			);
			let index = ready.findIndex(
				(photo) => wantedSpan(photo.asset) === 1 || pair !== undefined
			);
			if (index < 0) {
				if (ready.length <= waiting) return;
				index = 0;
			}
			const [photo] = ready.splice(index, 1);
			const double = wantedSpan(photo.asset) === 2 && pair !== undefined;
			show([{ cell: double ? pair : (alone ?? free[0]), span: double ? 2 : 1, photo }]);
			loading = false;
		}
	}

	// Fill the screen as photos arrive, then start changing them
	async function start() {
		const before = version;
		if (!splashEnded) {
			const showing = openingDone().then(() => {
				splashEnded = true;
				if (!stopped) fillEmptyCells(MAX_WAITING);
			});
			await fill();
			await showing;
		}
		await fill();
		if (stopped || before !== version) return; // laid out again meanwhile, which starts over
		fillEmptyCells(0);
		if (!tiles.length) failed = true;
		loading = false;
		report();
		sharpen();
		await fill();
		if (stopped || before !== version) return;
		filled = true;
		$slideshowShown = true;
		schedule();
	}

	// The admin page shows how many photos fit on this screen
	function report() {
		if (stopped || !tiles.length) return;
		const { gridSize, gridShape, gridWideCells } = settings;
		api
			.reportScreen({
				width: window.innerWidth,
				height: window.innerHeight,
				photos: tiles.length,
				gridSize,
				gridShape,
				gridWideCells
			})
			.catch((err) => console.warn(err));
	}

	// Fits the grid to the window and the settings. Photos stay beside each other, around the one at the mouse
	// or between the fingers. Those that have just left the screen come back to their places.
	function layOut() {
		const wanted = wantedLayout();
		if (stopped || JSON.stringify(wanted) === JSON.stringify(layout)) return;
		stopTimer();
		const middle = { x: window.innerWidth / 2, y: window.innerHeight / 2 };
		const at = $gridSizeTried?.at ?? (keepTimer === undefined ? middle : lastAt);
		lastAt = at; // also for going back to the size before
		const shift = (to: number, from: number, part: number) => Math.floor(part * to) - Math.floor(part * from);
		const x = shift(wanted.columns, columns, Math.min(0.999, at.x / window.innerWidth));
		const y = shift(wanted.rows, rows, Math.min(0.999, at.y / window.innerHeight));
		const before = frameNow();
		const sameDoubles = wanted.doubles === layout.doubles;
		const shown = [...tiles, ...outside].map((tile) => ({
			...tile,
			column: tile.column + x,
			row: tile.row + y,
			span: sameDoubles ? tile.span : (1 as const)
		}));
		layout = wanted;
		version++;
		order = [];
		history = [];
		pages = [];
		turning = turnLoading = undefined;
		filled = false;
		busyUntil = [];
		changedAt = [];
		repeats = false;
		const taken = new Set<number>();
		const [stay, off, covered]: Tile[][] = [[], [], []];
		for (const tile of shown) {
			const [w, h] = layout.doubles === 'tall' ? [1, tile.span] : [tile.span, 1];
			const { column, row } = tile;
			if (column < 0 || row < 0 || column + w > columns || row + h > rows) {
				off.push(tile);
				continue;
			}
			const cell = row * columns + column;
			const cells = cellsOf({ cell, span: tile.span });
			if (cells.some((i) => taken.has(i))) covered.push(tile);
			else stay.push({ ...tile, cell });
			for (const i of cells) taken.add(i);
		}
		tiles = stay;
		// Only the nearest ones, or a small size could leave too many
		const far = ({ column, row }: Tile) => Math.max(-column, column - columns, -row, row - rows);
		off.sort((a, b) => far(a) - far(b));
		outside = [...off, ...covered];
		release([...off.slice(MOST_OUTSIDE), ...covered]);
		window.clearTimeout(loadTimer);
		window.clearTimeout(keepTimer);
		loadTimer = window.setTimeout(() => {
			loadTimer = undefined;
			start();
		}, LOAD_MS);
		keepTimer = window.setTimeout(() => {
			keepTimer = undefined;
			release(outside);
		}, KEEP_MS);
		fillEmptyCells(MAX_WAITING);
		glideFrom({
			across: before.across,
			down: before.down,
			left: before.left - x * before.across,
			top: before.top - y * before.down
		});
	}

	// Photos that are off the screen for good. They come first when the next ones are needed.
	function release(gone: Tile[], again = true) {
		if (!gone.length) return;
		const ids = new Set(gone.map(({ id }) => id));
		outside = outside.filter(({ id }) => !ids.has(id));
		if (again) queue = [...gone.map(({ photo }) => photo.asset), ...queue];
		window.setTimeout(() => gone.forEach(({ photo }) => URL.revokeObjectURL(photo.url)), fadeMs + 500);
	}

	// The size of a frame with its border and where the first one is, in pixels, while the grid glides to a new size
	interface Frame {
		across: number;
		down: number;
		left: number;
		top: number;
	}
	const MOST_OUTSIDE = 150;
	const gap = $derived($configStore.borderSize ?? 2);
	let moving: HTMLElement | undefined = $state();
	let gliding: Frame | undefined; // undefined while it stands still
	let frame = 0;
	let frames: number[] = []; // how long each one took
	let tooSlow = 0; // 1: photos are always stretched, 2: the size jumps
	const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

	const finalFrame = (): Frame => ({
		across: ((moving?.clientWidth ?? window.innerWidth) + gap) / columns,
		down: ((moving?.clientHeight ?? window.innerHeight) + gap) / rows,
		left: 0,
		top: 0
	});
	const frameNow = () => gliding ?? finalFrame();

	async function glideFrom(from: Frame) {
		cancelAnimationFrame(frame);
		if (still || tooSlow > 1 || !tiles.length || !moving) return endGlide();
		gliding = from;
		await tick();
		if (stopped || gliding !== from || !moving) return;
		// Photos that were still being replaced would stay behind
		const shown = new Set([...tiles, ...outside].map(({ id }) => String(id)));
		for (const element of moving.children as Iterable<HTMLElement>)
			if (!shown.has(element.dataset.tile!)) element.style.visibility = 'hidden';
		draw(from);
		let last: number | undefined;
		const next = (now: number) => {
			if (!gliding || !moving) return;
			const to = finalFrame();
			if (last !== undefined) {
				frames.push(now - last);
				const left = Math.exp(-Math.min(50, now - last) / GLIDE_MS);
				const part = (key: keyof Frame) => to[key] + (gliding![key] - to[key]) * left;
				gliding = { across: part('across'), down: part('down'), left: part('left'), top: part('top') };
			}
			last = now;
			const { across, down, left, top } = gliding;
			const off = Math.max(Math.abs(across - to.across) * columns, Math.abs(down - to.down) * rows, Math.abs(left), Math.abs(top));
			if (off < 0.5) {
				measure();
				return endGlide();
			}
			draw(gliding);
			frame = requestAnimationFrame(next);
		};
		frame = requestAnimationFrame(next);
	}

	// A device that is too slow for it does without
	function measure() {
		if (frames.length < 8) return;
		const middle = frames.sort((a, b) => a - b)[Math.floor(frames.length / 2)];
		if (middle > SLOW_MS) tooSlow++;
		frames = [];
	}

	function draw({ across, down, left, top }: Frame) {
		const { style } = moving!;
		if (tooSlow || tiles.length + outside.length > MOST_RESIZED) {
			clear();
			const to = finalFrame();
			style.transform = `translate(${left}px, ${top}px) scale(${across / to.across}, ${down / to.down})`;
			return;
		}
		style.transform = '';
		for (const [name, value] of Object.entries({ across, down, left, top })) style.setProperty(`--${name}`, `${value}px`);
	}

	const rest = () => ({ across: `calc((100% + var(--gap)) / ${columns})`, down: `calc((100% + var(--gap)) / ${rows})`, left: '0px', top: '0px' });

	function clear() {
		for (const [name, value] of Object.entries(rest())) moving?.style.setProperty(`--${name}`, value);
	}

	function endGlide() {
		cancelAnimationFrame(frame);
		gliding = undefined;
		clear();
		if (moving) moving.style.transform = '';
	}

	// Replaces photos that were downloaded for smaller cells
	async function sharpen() {
		const before = version;
		for (const tile of tiles) {
			if (tile.photo.size >= wantedSize(tile.photo.asset)) continue;
			try {
				const photo = await download(tile.photo.asset);
				const old = tile.photo.url;
				if (stopped || before !== version || !tiles.some((x) => x.id === tile.id)) {
					URL.revokeObjectURL(photo.url);
					if (stopped || before !== version) return;
					continue;
				}
				tiles = tiles.map((x) => (x.id === tile.id ? { ...x, photo } : x));
				window.setTimeout(() => URL.revokeObjectURL(old), 500);
			} catch (err) {
				console.warn(err);
			}
		}
	}

	$effect(() => {
		void [settings.gridSize, $configStore.gridShape, $configStore.gridWideCells];
		untrack(layOut);
	});

	// A faster speed applies now, not only after a long wait that already started
	$effect(() => {
		void $configStore.gridSpeed;
		untrack(() => {
			if (timer !== undefined) schedule();
		});
	});

	// Photos on screen stay until it is their turn to change
	onMount(() =>
		followFavorites(
			() => [...queue, ...ready.map((photo) => photo.asset)].map(({ id }) => id),
			(gone) => {
				queue = queue.filter(({ id }) => !gone.has(id));
				for (const { asset, url } of ready) if (gone.has(asset.id)) URL.revokeObjectURL(url);
				ready = ready.filter(({ asset }) => !gone.has(asset.id));
				if (filled) fill();
			}
		)
	);

	// Photos that were deleted leave the grid at once, and going back skips them
	$effect(() => {
		const removed = $removedPhotos;
		if (removed.size) untrack(() => forget(removed));
	});

	function forget(removed: ReadonlySet<string>) {
		const stays = (asset: api.AssetResponseDto) => !removed.has(asset.id);
		const allStay = (places: Place[][]) => places.map((x) => x.filter(({ asset }) => stays(asset))).filter((x) => x.length);
		queue = queue.filter(stays);
		history = allStay(history);
		pages = pages.map((x) => ({ places: x.places.filter(({ asset }) => stays(asset)), history: allStay(x.history) }));
		const gone = [...ready, ...tiles.map((tile) => tile.photo)].filter(({ asset }) => !stays(asset));
		if (!gone.length) return;
		ready = ready.filter(({ asset }) => stays(asset));
		tiles = tiles.filter(({ photo }) => stays(photo.asset));
		release(outside.filter(({ photo }) => !stays(photo.asset)), false);
		window.setTimeout(() => gone.forEach(({ url }) => URL.revokeObjectURL(url)), fadeMs + 500);
		if (filled) fill().then(() => !stopped && fillEmptyCells(0));
	}

	// Waits while a photo or the gallery is open over it
	$effect(() => {
		const viewing = $slideshowWaits;
		untrack(() => {
			if (viewing) stopTimer();
			else if (filled) schedule();
		});
	});

	function onresize() {
		window.clearTimeout(resizeTimer);
		resizeTimer = window.setTimeout(layOut, RESIZE_WAIT_MS);
	}

	function showCursor() {
		cursorVisible = true;
		window.clearTimeout(cursorTimer);
		cursorTimer = window.setTimeout(() => (cursorVisible = false), 2000);
	}

	$effect(() => gridPhotoCount.set(tiles.length));
	$effect(() => applyBaseFontSize($configStore.baseFontSize));

	onMount(() => {
		clear();
		window.addEventListener('mousemove', showCursor);
		window.addEventListener('click', showCursor);

		const retry = window.setInterval(() => {
			if (failed && !$adminOpen) window.location.reload();
		}, 30000);

		const reporting = window.setInterval(report, REPORT_MS);

		start();

		return () => {
			stopped = true;
			window.removeEventListener('mousemove', showCursor);
			window.removeEventListener('click', showCursor);
			window.clearTimeout(timer);
			for (const x of [resizeTimer, loadTimer, keepTimer]) window.clearTimeout(x);
			cancelAnimationFrame(frame);
			window.clearTimeout(cursorTimer);
			window.clearInterval(retry);
			window.clearInterval(reporting);
			for (const photo of [...[...tiles, ...outside].map((tile) => tile.photo), ...ready]) {
				URL.revokeObjectURL(photo.url);
			}
		};
	});
</script>

<svelte:window {onresize} />

<section data-slideshow data-hold class="fixed grid h-dvh-safe w-screen touch-none bg-frame-secondary" class:cursor-none={!cursorVisible}>
	{#if failed}
		<ErrorElement {authError} message={authError ? '' : 'No photos could be loaded.'} />
	{:else}
		<div
			id="image_grid"
			class="absolute isolate h-dvh-safe w-screen overflow-hidden"
			style:--gap="{gap}px"
		>
			<!-- Each photo is placed by the size of one frame with its border, which changes smoothly, see glide -->
			<div
				bind:this={moving}
				class="absolute inset-0 origin-top-left"
			>
			{#each [...tiles, ...outside] as { id, column, row, span, photo, kind, fade, zoomIn, direction } (id)}
				{@const across = layout.doubles === 'tall' ? 1 : span}
				{@const down = layout.doubles === 'tall' ? span : 1}
				{@const movement = gridMovement(settings, zoomIn, direction)}
				<!-- A newer photo is stacked above the one it replaces, which stays until the transition ends -->
				<!-- The outer one keeps moving photos inside their place -->
				<div
					class="absolute overflow-hidden"
					style="left: calc(var(--left, 0px) + {column} * var(--across)); top: calc(var(--top, 0px) + {row} * var(--down));
						width: calc({across} * var(--across) - var(--gap)); height: calc({down} * var(--down) - var(--gap)); z-index: {id};"
					data-tile={id}
					data-span={span}
					data-photo={photo.asset.id}
				>
					<div
						class="h-full w-full bg-frame-secondary"
						in:enter={{ kind, duration: fade, inGrid: true }}
						out:leave={{ kind: leaving.get(id) ?? 'crossfade', duration: fadeMs, inGrid: true }}
					>
						<img
							class="h-full w-full {$configStore.imageFill ? 'object-cover' : 'object-contain'}"
							style:object-position={cropPosition($configStore)}
							class:moving={movement}
							class:still={status === ProgressBarStatus.Paused || $slideshowWaits}
							style:--from={movement?.from}
							style:--to={movement?.to}
							src={photo.url}
							alt={photo.asset.originalFileName}
						/>
					</div>
				</div>
			{/each}
			</div>
		</div>
		{#if loading}
			<LoadingElement />
		{/if}
		<CacheMessage {waiting} />
		<KeyboardShortcuts {next} {back} {pause} />
		{#if !loading && !$slideshowWaits}
			<GridControls {pause} paused={status === ProgressBarStatus.Paused} />
		{/if}
	{/if}
</section>

<style>
	/* Back and forth, because how long a photo stays isn't known when it appears */
	.moving {
		animation: move 20s ease-in-out infinite alternate;
	}
	.still {
		animation-play-state: paused;
	}
	@keyframes move {
		from {
			transform: var(--from);
		}
		to {
			transform: var(--to);
		}
	}
</style>
