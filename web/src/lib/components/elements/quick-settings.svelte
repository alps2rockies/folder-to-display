<script lang="ts">
	import * as api from '$lib/index';
	import { flushSync, onMount, untrack } from 'svelte';
	import { fade } from 'svelte/transition';
	import {
		mdiClose,
		mdiCog,
		mdiFullscreen,
		mdiFullscreenExit,
		mdiMenu,
		mdiShieldCheck,
		mdiShieldOffOutline,
		mdiThemeLightDark,
		mdiWeatherNight,
		mdiWhiteBalanceSunny
	} from '@mdi/js';
	import Icon from './icon.svelte';
	import ModeButtons from './mode-buttons.svelte';
	import Pinch from './pinch.svelte';
	import ColorSlider from './color-slider.svelte';
	import StepSlider from './step-slider.svelte';
	import { configStore } from '$lib/stores/config.store';
	import { splitZoom } from '$lib/stores/zoomLevels';
	import { canMove, FRAME_SHAPES, frameShape, GRID_SIZES } from '$lib/constants/grid';
	import { layouts } from '$lib/constants/pinch';
	import { WALL_SIZE, wallSizes } from '$lib/constants/wall';
	import { transitions } from '$lib/constants/transitions';
	import { gridSpeeds, gridTiming, photoTime, slideFade } from '$lib/constants/timing';
	import { shieldPending, shieldPressed, shieldProblem } from '$lib/stores/shield.store';
	import { gridPhotoCount } from '$lib/stores/grid.store';
	import { adminOpen, colorsTried, galleryAtTop, galleryBars, galleryOpen, holdingShield, menuButtonShown, markChoice, menuAt, namesHeld, rightDown, thirdTwoFingerTap, viewedPhoto, viewedVideo, wallOpen, wallSize } from '$lib/stores/viewer.store';
	import { accentColors, accentNames } from '$lib/hooks/accent';
	import { backgroundColors, backgrounds, inGallery } from '$lib/hooks/useTheme';
	import { currentMode } from '$lib/modes';
	import { opening, openingDone, openingShown } from '$lib/opening';
	import { openAdminPage } from '$lib/hooks/galleryHistory';
	import { NEXT_TAP_DISTANCE, NEXT_TAP_MS, NEXT_TWO_FINGERS_MS, RIGHT_CLICK_MS, TWO_FINGERS_MOVE, TWO_FINGERS_MS } from '$lib/constants/taps';
	import { watchMouse } from '$lib/hooks/mouseOver';

	const SAVE_DELAY_MS = 300;
	const SET_MS = 2500; // how long the button says that it is done
	const SHIELD_RETRY_MS = 3000;
	const SHIELD_FLASH_MS = 1000;
	const TAPS = 3; // in one place turn on the shield
	const SHIELD_OFF_MS = 3000; // how long Ctrl, Shift and the left button, or the button of the wheel, turn it off
	const CLICK_MS = RIGHT_CLICK_MS; // a longer press of the right button is no click, and shows the names on a large photo
	const RING_AFTER_MS = 150; // a click shows nothing
	const FINGERS_OFF_MS = 3000; // the same for two fingers
	const FINGERS_RING_AFTER_MS = 500;
	const FINGERS_MOVE = 15; // in pixels, because they are never quite still
	const RING_BACK_MS = 210; // for a full ring to run back
	const RING_SIZE = 5.5; // in rem
	const ABOVE_FINGER = 2; // rem, so that the finger doesn't cover the shield
	const HOLD_MOVE = 10; // in pixels
	const WHEEL_MOVE = 25; // pressing the wheel nudges the mouse
	const ESCAPES = 3; // that turn on the shield
	const GALLERY_ESCAPES = 2; // where Escape doesn't go up to another folder first
	const ESCAPE_MS = 500; // the longest time between two of them
	const BUTTON_HIDE_MS = 2000;
	const FADE_AFTER_MS = 3000; // without any activity, the menu starts to fade out
	const FADE_MS = 2250; // the same as in the style below
	const RECHECK_MS = 500; // while a list or an error keeps it open
	const LIST_OPEN_MS = 60000; // for browsers that don't say whether a list is open
	const NEXT_RIGHT_MS = 500; // from one right click to the next
	const TOUCH_HOLD_MS = 500;
	const CLOSED_BY_TOUCH_MS = 25000; // since the last touch. Without any for 30 seconds, a photo closes by itself.
	const TAP_END_MS = 400; // a tap can still click this long after the finger is up

	// Small steps for short times, larger ones up to an hour
	const times = [
		1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 15, 20, 25, 30, 40, 50, 60, 90, 120, 180, 300, 600, 900, 1800, 3600
	];
	// Each press of the mode button goes to the next one
	const modes = [
		{ theme: 'day', text: 'Day mode', icon: mdiWhiteBalanceSunny, next: 'night' },
		{ theme: 'night', text: 'Night mode', icon: mdiWeatherNight, next: 'auto' },
		{ theme: 'auto', text: 'Automatic mode (follows this device)', icon: mdiThemeLightDark, next: 'day' }
	];
	let root: HTMLElement;
	let panel: HTMLElement | undefined = $state();
	let open = $state(false);
	let buttonVisible = $state(false);
	let modeListOpen = $state(false);
	const buttonsShown = $derived(open || modeListOpen || ($galleryOpen ? $galleryBars : buttonVisible));
	$effect(() => menuButtonShown.set(buttonsShown));
	let message = $state('');
	let unsaved: api.ClientSettingsDto = $state({});
	let values = $derived({ ...$configStore, ...unsaved });
	const mode = $derived(modes.find((x) => x.theme === values.theme) ?? modes[1]);
	const accents = accentNames.map(([value, text], i) => [value, text, accentColors[i]] as const);
	// The gallery is black instead of blurred, without changing the setting
	const shownBackgrounds = $derived(
		backgrounds
			.filter(([value]) => !$galleryOpen || value !== 'blur')
			.map(([value, text]) => [value, text, backgroundColors[value] ?? ''] as const)
	);
	// They show at once, before they are saved
	$effect(() => {
		const { accent, background } = unsaved;
		colorsTried.set({
			...(accent && { accent }),
			...(background && { background })
		});
	});
	const background = $derived($galleryOpen ? inGallery(values.background) : values.background);
	const isGrid = $derived(values.layout === 'grid');
	// Zooming changes these too
	const onlyHere = $derived($currentMode === 'wall' ? 'The picture size is' : $galleryOpen ? '' : isGrid ? 'The layout and grid size are' : 'The layout is');
	const byDate = $derived((values.folderOrder ?? 'name') !== 'name');

	// The slider position nearest to a time that was typed on the admin page
	const timeStep = $derived.by(() => {
		const distances = times.map((x) => Math.abs(x - photoTime(values)));
		return distances.indexOf(Math.min(...distances));
	});

	const speedText = $derived.by(() => {
		const { speed, fade } = gridTiming(values, $gridPhotoCount || 1000);
		const chosen = values.gridSpeed ?? 4;
		return `${speed < chosen ? `at most ${speed}` : chosen}, ${formatSeconds(fade)} transition`;
	});

	const wallText = $derived(`${Math.round($wallSize || WALL_SIZE)} px`);
	const photosText = $derived(`${$gridPhotoCount} ${$gridPhotoCount === 1 ? 'photo' : 'photos'}`);

	// Safari on iPhone has no full screen for web pages, so the button is left out there
	const canFullscreen = document.fullscreenEnabled;
	let isFullscreen = $state(!!document.fullscreenElement);

	let hideTimer: number | undefined;
	let saveTimer: number | undefined;
	let saving = Promise.resolve();
	let direction: 'newest' | 'oldest' = $state('newest'); // comes back when the order by date is turned on again
	$effect(() => {
		const order = values.folderOrder;
		if (order === 'newest' || order === 'oldest') direction = order;
	});

	function onActivity() {
		buttonVisible = true;
		fading = false;
		window.clearTimeout(hideTimer);
		if (open) waitToFade();
		else hideTimer = window.setTimeout(() => (buttonVisible = false), BUTTON_HIDE_MS);
	}

	function waitToFade(wait = FADE_AFTER_MS) {
		hideTimer = window.setTimeout(() => {
			if (mouseOver || message || listIsOpen()) {
				heldOpen = true;
				return waitToFade(RECHECK_MS);
			}
			if (heldOpen) {
				heldOpen = false;
				return waitToFade();
			}
			fading = true;
			hideTimer = window.setTimeout(() => {
				close();
				buttonVisible = false;
			}, FADE_MS);
		}, wait);
	}
	let heldOpen = false;

	// The open menu stays while the mouse is on it. What happens elsewhere doesn't keep it open.
	let mouseOver = false;
	function onMouseOver(over: boolean) {
		mouseOver = over;
		heldOpen = false;
		if (open) onActivity();
	}

	function isForMenu(event: Event) {
		if (!open) return true;
		// The menu button keeps the focus after a click, but most keys are for the slideshow then
		if (event instanceof KeyboardEvent) return event.key === 'Tab' || !!panel?.contains(event.target as Node);
		return root.contains(event.target as Node);
	}

	function onWindowActivity(event: Event) {
		if (isForMenu(event)) onActivity();
	}

	// In the grid and on the wall, a tap opens a photo. So the buttons also show after two fingers, after holding one still,
	// after dragging the wall, and once a photo is closed.
	let touch = { x: 0, y: 0, since: 0, fingers: 0 }; // the last one
	const tapsOpen = () => !$viewedPhoto && !$viewedVideo && !$galleryOpen && !$adminOpen && ($wallOpen || isGrid);

	function onTouchStart(event: PointerEvent) {
		if (event.pointerType !== 'touch') return void (touch.since = -Infinity);
		if (event.isPrimary) touch = { x: event.clientX, y: event.clientY, since: event.timeStamp, fingers: 1 };
		else touch.fingers++;
	}

	function onTouchEnd(event: PointerEvent) {
		if (event.pointerType !== 'touch' || open || !tapsOpen()) return;
		const moved = Math.hypot(event.clientX - touch.x, event.clientY - touch.y) > HOLD_MOVE;
		const held = !moved && event.timeStamp - touch.since >= TOUCH_HOLD_MS;
		if (touch.fingers > 1 || held || (moved && $wallOpen)) onActivity();
	}

	let wasViewing = false;
	$effect(() => {
		const viewing = !!($viewedPhoto || $viewedVideo);
		// Not when it closes by itself
		if (wasViewing && !viewing && performance.now() - touch.since < CLOSED_BY_TOUCH_MS) untrack(() => tapsOpen() && onActivity());
		wasViewing = viewing;
	});

	// Browsers report no mouse movement in an open list, so the menu waits for it
	const canAskList = CSS.supports('selector(select:open)');
	let listTouched = 0; // when a list was last pressed, for the other browsers

	function listIsOpen() {
		if (canAskList) return !!root.querySelector('select:open');
		return performance.now() - listTouched < LIST_OPEN_MS && !!root.querySelector('select:focus');
	}

	function onListPress(event: Event) {
		if (event instanceof KeyboardEvent && ![' ', 'Enter', 'ArrowUp', 'ArrowDown'].includes(event.key)) return;
		if ((event.target as Element).matches('select')) listTouched = performance.now();
	}

	const onListChange = () => (listTouched = 0);

	// Chrome also reports movement when only the photos under the pointer change
	let mouseAt = '';
	function onMouseMove(event: MouseEvent) {
		const at = `${event.screenX},${event.screenY}`;
		if (at === mouseAt) return;
		mouseAt = at;
		if (rightAt && !(event.buttons & 2)) endRightPress(); // it was let go outside of the window
		onWindowActivity(event);
	}

	function onMenuActivity(event: Event) {
		if (event.type === 'pointermove' && (event as PointerEvent).pointerType !== 'touch') return; // see above
		if (open) onWindowActivity(event);
	}

	// A tap or key that brings the fading menu back does nothing else in it
	let fading = $state(false);
	let guarded = $state(false);
	let guardTimer: number | undefined;

	function onFadingPress(event: Event) {
		if (!fading || !panel?.contains(event.target as Node)) return;
		if (event instanceof KeyboardEvent) {
			if (event.key === 'Escape') return;
			event.preventDefault();
			event.stopPropagation();
			return onActivity();
		}
		window.clearTimeout(guardTimer);
		guarded = true;
	}

	function onPressEnd() {
		if (!guarded) return;
		window.clearTimeout(guardTimer);
		guardTimer = window.setTimeout(() => (guarded = false), TAP_END_MS);
	}

	// An error that arrives during the fade has to be seen
	$effect(() => {
		if (message && fading) untrack(onActivity);
	});

	function formatSeconds(seconds: number) {
		return seconds < 60 ? `${Math.round(seconds * 10) / 10}\u00a0s` : `${Math.round((seconds / 60) * 10) / 10}\u00a0min`;
	}

	let byButton = false; // that full screen ends

	async function toggleFullscreen() {
		try {
			if (document.fullscreenElement) {
				byButton = true;
				await document.exitFullscreen();
			} else {
				await document.documentElement.requestFullscreen({ navigationUI: 'hide' });
			}
			close();
		} catch (err) {
			message = `Full screen isn't available. ${(err as Error).message}`;
		}
	}

	function toggle() {
		if (open) return close();
		open = true;
		message = '';
		onActivity();
	}

	function close() {
		(document.activeElement as HTMLElement | null)?.blur();
		open = false;
		onActivity();
	}

	function change(changes: api.ClientSettingsDto) {
		onActivity(); // also while a button is held down
		saveSoon(changes);
	}

	function saveSoon(changes: api.ClientSettingsDto) {
		unsaved = { ...unsaved, ...changes };
		window.clearTimeout(saveTimer);
		saveTimer = window.setTimeout(save, SAVE_DELAY_MS);
	}

	async function onPinch(changes: api.ClientSettingsDto) {
		saveSoon(changes);
		await save();
		return open ? '' : message; // the open menu shows it itself
	}

	// A swipe that scrolls the menu can start on a slider, which moves the slider first. Undo that.
	let beforeTouch: api.ClientSettingsDto = {};
	const onTouch = () => (beforeTouch = { ...values });
	function onScrollInstead() {
		const moved = Object.entries(beforeTouch).filter(
			([key, value]) => value !== values[key as keyof api.ClientSettingsDto]
		);
		if (moved.length) change(Object.fromEntries(moved));
	}

	// One request at a time, so that an older reply can't undo a newer change
	function save() {
		window.clearTimeout(saveTimer);
		saving = saving.then(async () => {
			const changes = $state.snapshot(unsaved);
			if (!Object.keys(changes).length) return;
			const { zoom, others } = splitZoom(changes);
			try {
				if (Object.keys(zoom).length) configStore.zoom(zoom);
				if (Object.keys(others).length) configStore.ps(await api.saveDeviceSettings(others));
				message = '';
			} catch (err) {
				message = `Not saved. ${(err as Error).message}`;
			}
			// Keep anything that was changed again in the meantime
			unsaved = Object.fromEntries(
				Object.entries(unsaved).filter(
					([key, value]) => value !== changes[key as keyof api.ClientSettingsDto]
				)
			);
		});
		return saving;
	}

	// Ends the zoom of every browser, this one included
	let setForAll = $state(false);
	let setTimer: number | undefined;

	async function useEverywhere() {
		onActivity();
		await save();
		const { layout, gridSize } = values;
		const changes = $currentMode === 'wall' ? { wallSize: Math.round($wallSize || WALL_SIZE) } : isGrid ? { layout, gridSize } : { layout };
		try {
			configStore.ps(await api.saveDeviceSettings(changes));
			message = '';
			setForAll = true;
			window.clearTimeout(setTimer);
			setTimer = window.setTimeout(() => (setForAll = false), SET_MS);
		} catch (err) {
			message = `Not saved. ${(err as Error).message}`;
		}
	}

	const shield = $derived($shieldPending ?? !!$configStore.defaultOnly);
	let shieldTimer: number | undefined;

	// The photos leave the screen at once. New ones come when the server has saved it.
	function toggleShield() {
		$shieldPending = !shield;
		message = '';
		saveShield();
	}

	$effect(() => {
		if (!$shieldPressed) return;
		$shieldPressed = false;
		untrack(toggleShield);
	});
	$effect(() => shieldProblem.set(message && !open ? message : ''));

	function saveShield() {
		window.clearTimeout(shieldTimer);
		saving = saving.then(async () => {
			const wanted = $shieldPending;
			if (wanted === undefined) return;
			try {
				const config = await api.saveDeviceSettings({ defaultOnly: wanted });
				configStore.ps(config);
				if ($shieldPending !== wanted) return; // clicked again, which saves again
				message = '';
				$shieldPending = undefined;
			} catch (err) {
				if ($shieldPending !== wanted) return;
				// Without the token there are no photos either, and the page asks for it
				if (err instanceof api.TokenNeeded) return ($shieldPending = undefined);
				message = `Not saved. ${(err as Error).message}`;
				if (!wanted) return ($shieldPending = undefined);
				message += ' No photos are shown until it is.';
				shieldTimer = window.setTimeout(saveShield, SHIELD_RETRY_MS);
			}
		});
	}

	// Two quick right clicks, the back button of a mouse, three taps and three quick presses of Escape only turn it on, so that no accident can bring the other photos back
	let shieldFlash: 'on' | 'off' | undefined = $state();
	let flashTimer: number | undefined;

	let flashAt: { x: number; y: number } | undefined = $state.raw(); // or in the middle of the screen

	function shieldOn(at?: { x: number; y: number }) {
		if (!shield) toggleShield();
		flashAt = at;
		flash('on');
	}

	function flash(what: 'on' | 'off') {
		shieldFlash = what;
		window.clearTimeout(flashTimer);
		flashTimer = window.setTimeout(() => (shieldFlash = undefined), SHIELD_FLASH_MS);
	}

	const remToPx = (rem: number) => rem * parseFloat(getComputedStyle(document.documentElement).fontSize);

	// Where a shield is all on the screen
	function insideScreen(x: number, y: number) {
		const edge = remToPx(RING_SIZE / 2) + 8;
		const inside = (at: number, size: number) => Math.max(edge, Math.min(size - edge, at));
		return { x: inside(x, window.innerWidth), y: inside(y, window.innerHeight) };
	}

	const shieldReady = () => !!$configStore.defaultSource || shield;

	// Each press also does what it always does, such as closing a photo. In the gallery, those that do don't count.
	let escapes = 0;
	let lastEscape = 0;

	function countEscape() {
		const now = performance.now();
		if ($galleryOpen && (!$galleryAtTop || $viewedPhoto || open || modeListOpen || document.getElementById('filter-menu'))) {
			escapes = 0;
			return;
		}
		escapes = now - lastEscape < ESCAPE_MS ? escapes + 1 : 1;
		lastEscape = now;
		if (escapes < ($galleryOpen ? GALLERY_ESCAPES : ESCAPES) || !shieldReady()) return;
		escapes = 0;
		shieldOn();
	}

	function onEscape(event: KeyboardEvent) {
		if (event.key !== 'Escape' || event.repeat || event.ctrlKey || event.altKey || event.metaKey || event.shiftKey) return;
		endRightPress(); // letting go does nothing more
		$menuAt = undefined;
		countEscape();
	}
	// Already here, because the filter menu keeps the key from listeners that are added after its own
	window.addEventListener('keydown', onEscape, true);

	// A right press opens the list of types at the mouse: on a photo or video of the slideshow or the wall, on a tile of the
	// gallery, and anywhere on a large photo or a video. While it is held there, the names show too. Two quick right clicks
	// turn on the shield: the second one closes that list again.
	let rightUsed = false; // the last press was for one of these, so the browser's own menu stays closed
	let rightAt: { x: number; y: number } | undefined; // while it is down
	let forShield = false; // it is the second one
	let clickTimer: number | undefined; // while it may still be a click
	let lastRight: { x: number; y: number; time: number } | undefined;

	const isAgain = (x: number, y: number, time: number) =>
		!!lastRight && time - lastRight.time < NEXT_RIGHT_MS && Math.hypot(x - lastRight.x, y - lastRight.y) < NEXT_TAP_DISTANCE;

	function onRightClick({ clientX: x, clientY: y, timeStamp: time }: MouseEvent, again = isAgain(x, y, time)) {
		lastRight = again ? undefined : { x, y, time };
		if (!again || !shieldReady()) return;
		$viewedPhoto = $viewedVideo = undefined;
		shieldOn(insideScreen(x, y));
	}

	// All photos of the folder of a large photo. There, a right click still closes both.
	const inWholeFolder = () => !!$viewedPhoto && !!document.getElementById('folder-view');

	/** Opens the list, unless this is the second click or there is nothing for it. Returns whether the press is used. */
	function startRight({ target, clientX: x, clientY: y, timeStamp: time }: MouseEvent) {
		let at = target as Element | null;
		if ($markChoice && at?.id === 'mark-choice') {
			// Beside the open list, which goes away. Nothing under it can be found before.
			$markChoice = undefined;
			flushSync();
			at = document.elementFromPoint(x, y);
		}
		if (!at || $adminOpen || at.closest('[data-quick-settings]')) return false;
		const onPhoto = !!($viewedPhoto || $viewedVideo);
		const onTile = !onPhoto && $galleryOpen && !!at.closest('#gallery [data-menu]');
		if (!onTile && ((!onPhoto && $galleryOpen) || at.closest('input'))) return false;
		forShield = isAgain(x, y, time) && shieldReady();
		if (!forShield && !inWholeFolder()) $menuAt = new DOMRect(x, y);
		return true;
	}

	function onRightPress(event: PointerEvent) {
		endRightPress();
		$menuAt = undefined;
		rightUsed = forShield = false;
		if (event.button !== 2 && !event.ctrlKey) lastRight = undefined;
		if (event.pointerType === 'touch' || event.button !== 2) return;
		$rightDown = true; // before the list opens
		rightUsed = startRight(event);
		if (!rightUsed) return ($rightDown = false);
		rightAt = { x: event.clientX, y: event.clientY };
		clickTimer = window.setTimeout(() => {
			clickTimer = undefined;
			lastRight = undefined;
			$namesHeld = !!($viewedPhoto || $viewedVideo);
		}, CLICK_MS);
	}

	function onRightRelease(event: PointerEvent) {
		if (event.button !== 2) return;
		const from = rightAt;
		const wasClick = !!clickTimer;
		endRightPress();
		if (!from || !wasClick) return;
		if (inWholeFolder()) $viewedPhoto = undefined;
		else if (Math.hypot(event.clientX - from.x, event.clientY - from.y) > HOLD_MOVE) return;
		onRightClick(event, forShield);
	}

	function endRightPress() {
		window.clearTimeout(clickTimer);
		clickTimer = undefined;
		rightAt = undefined;
		$namesHeld = $rightDown = false;
	}

	// The list is not for what comes after it
	$effect(() => {
		void [$viewedPhoto?.id, $viewedVideo?.id, $galleryOpen, $wallOpen, $adminOpen];
		untrack(() => ($menuAt = undefined));
	});

	// A long press on a touch screen sends a contextmenu event too, but opens a photo. Browsers send it when the right button is pressed or only when it is released.
	let rightPress = false;

	function onContextMenu(event: MouseEvent) {
		if (offPress || rightUsed) return event.preventDefault(); // the first is for a Mac, with Control and a click
		const isRight = rightPress;
		rightPress = false;
		if (!isRight) return;
		// Control and a click on a Mac
		if (event.ctrlKey && startRight(event)) {
			event.preventDefault();
			if (inWholeFolder()) $viewedPhoto = undefined;
			return onRightClick(event, forShield);
		}
		if (!shieldReady() || (event.target as Element).closest('[data-quick-settings], input')) return;
		event.preventDefault();
		onRightClick(event);
	}

	const BACK_BUTTON = 3; // on the side of a mouse

	// Browsers go back at different ones of these events
	function onBackButton(event: MouseEvent) {
		if (event.button !== BACK_BUTTON || !($galleryOpen || shieldReady())) return;
		event.preventDefault();
		if (event.type !== 'mousedown') return;
		if ($galleryOpen) history.back(); // see galleryHistory
		else shieldOn(insideScreen(event.clientX, event.clientY));
	}

	// A double click that starts on the opening picture. At the second press, before it can open a photo.
	let onSplash = false;

	function onMouseDown(event: MouseEvent) {
		if (event.button === WHEEL_BUTTON && wheelHeld) return event.preventDefault(); // or the browser would start to scroll
		if (event.button !== 0 || byTouch) return;
		if (offPress) return event.preventDefault(); // or Shift would select text
		if (event.detail === 1) onSplash = !!document.getElementById('logo') && !(event.target as Element).closest('[data-opening]');
		if (event.detail !== 2 || !onSplash || !shieldReady()) return;
		onSplash = false;
		if ((event.target as Element).closest('[data-quick-settings], input')) return;
		ignoreClick = true;
		shieldOn(insideScreen(event.clientX, event.clientY));
	}

	interface Tap {
		x: number;
		y: number;
		time: number;
	}
	let press: Tap | undefined; // a finger that is down now
	let lastTap: Tap | undefined;
	let taps = 0; // quickly and in one place
	let viewingAtPress = false; // a photo or video was open
	let wasOpen = false; // the same for the first of these taps
	let byTouch = false; // the last press
	let ignoreClick = false; // of the second tap, which can land on a symbol that the first one made appear

	// Holding Ctrl, Shift and the left button turns the shield off, and does nothing else. So does holding the button of
	// the wheel, or two fingers.
	type Points = Map<number, { x: number; y: number }>; // by the id of the pointer
	let offPress: { from: Points; timer: number } | undefined;
	const fingers: Points = new Map();

	function onOffPress(event: PointerEvent) {
		stopOffPress();
		offPress = undefined;
		wheelHeld = false;
		const forWheel = event.pointerType === 'mouse' && event.button === WHEEL_BUTTON;
		const forShield = forWheel || (event.pointerType === 'mouse' && event.button === 0 && event.ctrlKey && event.shiftKey);
		const isTouch = event.pointerType === 'touch';
		if (isTouch && event.isPrimary) onFingersUp(); // no other one is down, even if its end was missed
		if ((event.target as Element).closest('[data-quick-settings], input')) return false;
		const at = { x: event.clientX, y: event.clientY };
		if (isTouch) fingers.set(event.pointerId, at);
		if (!(forShield || (isTouch && fingers.size === 2)) || !shield || !shieldReady()) return false;
		wheelHeld = forWheel;
		if (!isTouch) startOffPress(new Map([[event.pointerId, at]]), at, SHIELD_OFF_MS, RING_AFTER_MS);
		else {
			if ($viewedPhoto || document.querySelector('[role="dialog"]')) return false;
			const [a, b] = [...fingers.values()];
			const above = Math.min(a.y, b.y) - remToPx(RING_SIZE / 2 + ABOVE_FINGER);
			startOffPress(new Map(fingers), { x: (a.x + b.x) / 2, y: above }, FINGERS_OFF_MS, FINGERS_RING_AFTER_MS);
		}
		return true;
	}

	const WHEEL_BUTTON = 1;
	let wheelHeld = false; // with the shield on at first

	// It turns easily while it is pressed, which would change the layout, zoom or scroll
	function onHeldWheel(event: WheelEvent) {
		if (!wheelHeld) return;
		event.preventDefault();
		event.stopImmediatePropagation();
	}
	// Already here, so that it comes before all others, which are added when they are mounted
	window.addEventListener('wheel', onHeldWheel, { capture: true, passive: false });

	const endWheelHold = () => (wheelHeld = false);

	function startOffPress(from: Points, { x, y }: { x: number; y: number }, wait: number, ringAfter: number) {
		const timer = window.setTimeout(() => {
			if (!shield) return;
			toggleShield();
			unlocking = false;
			flash('off');
		}, wait);
		ringAt = insideScreen(x, y);
		ringMs = wait - ringAfter;
		ringTimer = window.setTimeout(() => {
			unlocking = true;
			$holdingShield = fingers.size > 0;
		}, ringAfter);
		offPress = { from, timer };
	}

	function onFingerUp(event: PointerEvent) {
		if (fingers.delete(event.pointerId) && !fingers.size) onFingersUp();
	}

	function onFingersUp() {
		fingers.clear();
		$holdingShield = false;
	}

	// A ring fills around the shield meanwhile. It runs back when the button is let go too early.
	let unlocking = $state(false);
	let ringAt = $state.raw({ x: 0, y: 0 });
	let ringMs = 0; // until it is full
	let ringTimer: number | undefined;
	let ring: Animation | undefined;

	function fillRing(circle: SVGCircleElement) {
		ring = circle.animate([{ strokeDashoffset: 1 }, { strokeDashoffset: 0 }], {
			duration: ringMs,
			fill: 'forwards'
		});
		return { destroy: () => (ring = undefined) };
	}

	function stopOffPress() {
		window.clearTimeout(offPress?.timer);
		window.clearTimeout(ringTimer);
		if (!ring || ring.playbackRate < 0) return;
		ring.onfinish = () => (unlocking = false);
		ring.updatePlaybackRate(-ringMs / RING_BACK_MS);
		ring.play();
	}

	function onOffMove(event: PointerEvent) {
		const from = offPress?.from.get(event.pointerId);
		const most = event.pointerType === 'touch' ? FINGERS_MOVE : wheelHeld ? WHEEL_MOVE : HOLD_MOVE;
		if (from && Math.hypot(event.clientX - from.x, event.clientY - from.y) > most) stopOffPress();
	}

	function onOffKey(event: KeyboardEvent) {
		if (event.key === 'Control' || event.key === 'Shift') stopOffPress();
	}

	const near = (a: Tap, b: Tap) =>
		b.time - a.time < NEXT_TAP_MS && Math.hypot(a.x - b.x, a.y - b.y) < NEXT_TAP_DISTANCE;
	const tapAt = (event: PointerEvent): Tap => ({ x: event.clientX, y: event.clientY, time: event.timeStamp });

	function onTapStart(event: PointerEvent) {
		onRightPress(event);
		ignoreClick = false;
		press = undefined;
		byTouch = event.pointerType === 'touch';
		viewingAtPress = !!($viewedPhoto || $viewedVideo);
		rightPress = false;
		if (onOffPress(event)) return (ignoreClick = !wheelHeld); // the wheel sends no click
		// On a Mac, Control and a click is a right click too
		rightPress = event.pointerType !== 'touch' && (event.button === 2 || event.ctrlKey);
		if (event.pointerType !== 'touch') return;
		const again = !!lastTap && near(lastTap, tapAt(event));
		// Taps on a symbol that was already showing are for that symbol, however quick they are
		const forOther =
			!event.isPrimary ||
			open ||
			!!(event.target as Element).closest('[data-quick-settings]') ||
			(!again && !!(event.target as Element).closest('[data-shown], input, button:not([data-control])'));
		if (forOther) lastTap = undefined;
		else press = tapAt(event);
	}

	function onTapEnd(event: PointerEvent) {
		onRightRelease(event);
		if (!press) return;
		const tap = tapAt(event);
		const again = !!lastTap && near(lastTap, press);
		const valid = near(press, tap);
		press = undefined;
		lastTap = valid ? tap : undefined;
		taps = again ? taps + 1 : 1;
		if (!again) wasOpen = viewingAtPress;
		if (!valid || !again || !shieldReady()) return;
		ignoreClick = true;
		if (taps < TAPS) return;
		lastTap = undefined;
		if (!wasOpen) $viewedPhoto = $viewedVideo = undefined; // the first tap has opened it
		shieldOn(insideScreen(tap.x, tap.y - remToPx(RING_SIZE / 2 + ABOVE_FINGER)));
	}

	// So do three quick taps with two fingers, anywhere. Touch events, because pointer events end once a finger scrolls.
	let twoFingers: { since: number; from: Map<number, Touch> } | undefined; // while they may still be a tap
	let twoFingerTaps = 0;
	let pressedEnds: AbortController | undefined;
	let lastTwoFingers = -Infinity; // when the last one ended

	function onTwoFingers(event: TouchEvent) {
		const { type, timeStamp, touches, changedTouches } = event;
		if (type === 'touchstart') {
			if (touches.length === changedTouches.length) {
				twoFingers = { since: timeStamp, from: new Map() };
				pressedEnds?.abort();
				pressedEnds = new AbortController();
				if (timeStamp - lastTwoFingers > NEXT_TWO_FINGERS_MS) twoFingerTaps = 0;
				$thirdTwoFingerTap = twoFingerTaps === TAPS - 1 && shieldReady();
			}
			for (const touch of changedTouches) {
				twoFingers?.from.set(touch.identifier, touch);
				// What was pressed can go away meanwhile, such as a tile, and then the page doesn't get the end
				const { target } = touch;
				const onEnd = (end: Event) => !(target as Element).isConnected && onTwoFingers(end as TouchEvent);
				for (const name of ['touchend', 'touchcancel']) target.addEventListener(name, onEnd, { signal: pressedEnds?.signal });
			}
			return;
		}
		if (!twoFingers) return;
		const { since, from } = twoFingers;
		const moved = [...changedTouches].some(({ identifier, clientX, clientY }) => {
			const start = from.get(identifier);
			return !start || Math.hypot(clientX - start.clientX, clientY - start.clientY) > TWO_FINGERS_MOVE;
		});
		const ended = type !== 'touchmove' && !touches.length;
		if (!moved && type !== 'touchcancel' && !ended) return;
		twoFingers = undefined;
		if (moved || !ended || type === 'touchcancel' || from.size !== 2 || timeStamp - since > TWO_FINGERS_MS) return void (twoFingerTaps = 0);
		lastTwoFingers = timeStamp;
		if (++twoFingerTaps < TAPS || !$thirdTwoFingerTap) return;
		twoFingerTaps = 0;
		const [a, b] = [...from.values()];
		shieldOn(insideScreen((a.clientX + b.clientX) / 2, Math.min(a.clientY, b.clientY) - remToPx(RING_SIZE / 2 + ABOVE_FINGER)));
	}

	function onTapCancel() {
		press = lastTap = undefined;
		endRightPress();
	}

	function onClick(event: MouseEvent) {
		if (ignoreClick) event.stopPropagation();
		ignoreClick = false;
	}

	async function openAdmin(event: MouseEvent) {
		event.preventDefault();
		await save();
		await openingDone(); // or what opens after it would open over the admin page
		close();
		await openAdminPage();
	}

	onMount(() => {
		const onPointerDown = (event: PointerEvent) => {
			if (open && !root.contains(event.target as Node)) close();
		};
		const onKeyDown = (event: KeyboardEvent) => {
			if (open && event.key === 'Escape') close();
		};
		const activity = ['click', 'keydown', 'input'];
		activity.forEach((name) => window.addEventListener(name, onWindowActivity));
		const stopWatching = watchMouse((element) => root.contains(element), onMouseOver);
		window.addEventListener('mousemove', onMouseMove);
		// These don't show the menu button, but keep the menu open. Scrolling doesn't bubble.
		const presses = ['pointerdown', 'keydown'];
		presses.forEach((name) => window.addEventListener(name, onFadingPress, true));
		const menuActivity = ['pointerdown', 'pointermove', 'wheel', 'scroll'];
		menuActivity.forEach((name) => window.addEventListener(name, onMenuActivity, true));
		window.addEventListener('pointerup', onPressEnd, true);
		window.addEventListener('pointercancel', onPressEnd, true);
		window.addEventListener('pointerdown', onPointerDown);
		// Before the slideshow or the menu handle them
		window.addEventListener('pointerdown', onTouchStart, true);
		window.addEventListener('pointerup', onTouchEnd, true);
		window.addEventListener('pointerdown', onTapStart, true);
		window.addEventListener('pointerup', onTapEnd, true);
		window.addEventListener('pointercancel', onTapCancel, true);
		window.addEventListener('pointermove', onOffMove, true);
		const touchEvents = ['touchstart', 'touchmove', 'touchend', 'touchcancel'] as const;
		for (const name of touchEvents) window.addEventListener(name, onTwoFingers, { capture: true, passive: true });
		const ends = ['pointerup', 'pointercancel'] as const;
		for (const name of ends) window.addEventListener(name, stopOffPress, true);
		for (const name of ends) window.addEventListener(name, onFingerUp, true);
		window.addEventListener('keyup', onOffKey, true);
		for (const name of [...ends, 'blur']) window.addEventListener(name, endWheelHold, true);
		window.addEventListener('blur', stopOffPress);
		window.addEventListener('blur', endRightPress);
		window.addEventListener('click', onClick, true);
		window.addEventListener('contextmenu', onContextMenu);
		window.addEventListener('mousedown', onMouseDown, true);
		if ($shieldPending) saveShield(); // the address asks for it
		const backEvents = ['mousedown', 'mouseup', 'auxclick'] as const;
		backEvents.forEach((name) => window.addEventListener(name, onBackButton, true));
		const onFullscreen = () => {
			isFullscreen = !!document.fullscreenElement;
			// The browser keeps the press of Escape that ends full screen, so it is counted here
			if (!isFullscreen && !byButton) countEscape();
			byButton = false;
		};
		window.addEventListener('keydown', onKeyDown);
		document.addEventListener('fullscreenchange', onFullscreen);
		return () => {
			activity.forEach((name) => window.removeEventListener(name, onWindowActivity));
			stopWatching();
			window.removeEventListener('mousemove', onMouseMove);
			presses.forEach((name) => window.removeEventListener(name, onFadingPress, true));
			menuActivity.forEach((name) => window.removeEventListener(name, onMenuActivity, true));
			window.removeEventListener('pointerup', onPressEnd, true);
			window.removeEventListener('pointercancel', onPressEnd, true);
			window.clearTimeout(guardTimer);
			window.removeEventListener('pointerdown', onPointerDown);
			window.removeEventListener('pointerdown', onTouchStart, true);
			window.removeEventListener('pointerup', onTouchEnd, true);
			window.removeEventListener('pointerdown', onTapStart, true);
			window.removeEventListener('pointerup', onTapEnd, true);
			window.removeEventListener('pointercancel', onTapCancel, true);
			window.removeEventListener('pointermove', onOffMove, true);
			for (const name of touchEvents) window.removeEventListener(name, onTwoFingers, true);
			for (const name of ends) window.removeEventListener(name, stopOffPress, true);
			for (const name of ends) window.removeEventListener(name, onFingerUp, true);
			window.removeEventListener('wheel', onHeldWheel, true);
			window.removeEventListener('keyup', onOffKey, true);
			for (const name of [...ends, 'blur']) window.removeEventListener(name, endWheelHold, true);
			window.removeEventListener('blur', stopOffPress);
			window.removeEventListener('blur', endRightPress);
			stopOffPress();
			window.removeEventListener('click', onClick, true);
			window.removeEventListener('contextmenu', onContextMenu);
			window.removeEventListener('mousedown', onMouseDown, true);
			backEvents.forEach((name) => window.removeEventListener(name, onBackButton, true));
			window.removeEventListener('keydown', onKeyDown);
			window.removeEventListener('keydown', onEscape, true);
			document.removeEventListener('fullscreenchange', onFullscreen);
			window.clearTimeout(hideTimer);
			window.clearTimeout(saveTimer);
			window.clearTimeout(setTimer);
			window.clearTimeout(shieldTimer);
			window.clearTimeout(flashTimer);
		};
	});
</script>

{#snippet checkbox(key: 'kenBurns' | 'imageFill' | 'keepTop' | 'wallMotion' | 'gridWideCells' | 'groupBySource', text: string, disabled = false)}
	<label class="flex items-center gap-3" class:opacity-50={disabled}>
		<input
			class="size-5"
			type="checkbox"
			checked={values[key]}
			{disabled}
			onchange={(event) => change({ [key]: event.currentTarget.checked })}
		/>
		{text}
	</label>
{/snippet}

{#snippet forAllScreens(what: string)}
	<button type="button" id="use-everywhere" class="action text-sm" aria-label="Use this {what} on all screens" onclick={useEverywhere}>
		<span role="status">{setForAll ? 'All screens will have it within a minute' : 'Use on all screens'}</span>
	</button>
{/snippet}

{#snippet frameShapes()}
	<label class="block">
		<span class="flex justify-between">Frame shape<output>{frameShape(values).text}</output></span>
		<input
			class="w-full"
			type="range"
			min="0"
			max={FRAME_SHAPES.length - 1}
			value={FRAME_SHAPES.indexOf(frameShape(values))}
			aria-valuetext={frameShape(values).text}
			oninput={(event) => change({ gridShape: FRAME_SHAPES[event.currentTarget.valueAsNumber].value })}
		/>
	</label>
{/snippet}

{#snippet borderSizes()}
	<label class="block">
		<span class="flex justify-between">Border size<output>{values.borderSize}</output></span>
		<input
			class="w-full"
			type="range"
			min="0"
			max="40"
			value={values.borderSize}
			oninput={(event) => change({ borderSize: event.currentTarget.valueAsNumber })}
		/>
	</label>
{/snippet}

{#if unlocking || shieldFlash === 'off'}
	<div
		id="shield-ring"
		class="pointer-events-none fixed z-1200 grid -translate-1/2 place-items-center rounded-full bg-frame-secondary/60 text-frame-primary"
		style="left: {ringAt.x}px; top: {ringAt.y}px; width: {RING_SIZE}rem; height: {RING_SIZE}rem"
		out:fade={{ duration: unlocking ? 0 : 250 }}
	>
		<Icon path={unlocking ? mdiShieldCheck : mdiShieldOffOutline} size="3rem" ariaHidden />
		<svg class="absolute inset-0 -rotate-90" viewBox="0 0 100 100" fill="none" stroke="currentColor" stroke-width="6" aria-hidden="true">
			<circle cx="50" cy="50" r="46" opacity="0.2" />
			{#if unlocking}
				<circle use:fillRing cx="50" cy="50" r="46" pathLength="1" stroke-dasharray="1 1" stroke-dashoffset="1" />
			{:else}
				<circle cx="50" cy="50" r="46" />
			{/if}
		</svg>
	</div>
{:else if shieldFlash}
	<div
		id="shield-flash"
		class="pointer-events-none fixed top-1/2 left-1/2 z-1200 grid size-28 -translate-1/2 place-items-center rounded-full bg-frame-secondary/60 text-frame-primary"
		style={flashAt && `left: ${flashAt.x}px; top: ${flashAt.y}px; width: ${RING_SIZE}rem; height: ${RING_SIZE}rem`}
	>
		<Icon path={mdiShieldCheck} size={flashAt ? '3rem' : '4.5rem'} ariaHidden />
	</div>
{:else if message && $shieldPending && !open}
	<p
		id="shield-message"
		class="pointer-events-none fixed top-1/2 left-1/2 z-200 w-max max-w-[90vw] -translate-1/2 text-center [@media(hover:none)_and_(pointer:coarse)]:text-xl text-frame-primary"
	>
		{message}
	</p>
{/if}

<Pinch {values} onchange={onPinch} />

<div bind:this={root} data-quick-settings>
	{#if buttonsShown}
		<!-- The invisible edge around it keeps it easy to tap -->
		<button
			class:fading={fading && !$galleryOpen}
			class="fixed top-3 right-3 z-200 grid size-[2.1rem] cursor-pointer place-items-center rounded-lg bg-frame-secondary/50 text-frame-primary before:absolute before:-inset-[0.45rem] hover:bg-frame-secondary/80"
			aria-label={open ? 'Close quick settings' : 'Quick settings'}
			aria-expanded={open}
			onclick={toggle}
		>
			<Icon path={open ? mdiClose : mdiMenu} size="1.4rem" ariaHidden />
		</button>
	{/if}
	<!-- While the opening picture shows, they are above it -->
	<ModeButtons
		shown={buttonsShown && !($opening && $openingShown)}
		fading={fading && !$galleryOpen}
		bind:listOpen={modeListOpen}
		onpress={close}
	/>

	{#if open}
		<div
			id="quick-settings"
			bind:this={panel}
			class:fading
			class:guarded={fading || guarded}
			role="dialog"
			aria-label="Quick settings"
			tabindex="-1"
			onpointerdowncapture={onTouch}
			onpointercancel={onScrollInstead}
			onpointerdown={onListPress}
			onkeydown={onListPress}
			onchange={onListChange}
			class="fixed top-[calc(3.6rem/var(--scale))] right-[calc(0.75rem/var(--scale))] z-200 flex w-88 max-w-[calc(100vw-1.5rem)] flex-col gap-3 overflow-y-auto overscroll-contain rounded-xl bg-frame-panel/75 backdrop-blur-[10px] p-4 text-base text-frame-panel-text shadow-2xl"
		>
			<div>
				<div class="flex items-start gap-2">
					<h2 class="min-w-0 flex-auto self-center text-lg font-semibold wrap-break-word">
						Quick settings
					</h2>
					{#if canFullscreen}
						<button
							type="button"
							id="full-screen"
							class="action flex-none"
							title="Full screen"
							aria-label="Full screen"
							aria-pressed={isFullscreen}
							onclick={toggleFullscreen}
						>
							<Icon path={isFullscreen ? mdiFullscreenExit : mdiFullscreen} size="1.5rem" ariaHidden />
						</button>
					{/if}
					<button
						type="button"
						id="mode"
						class="action flex-none"
						title={mode.text}
						aria-label={mode.text}
						onclick={() => change({ theme: mode.next })}
					>
						<Icon path={mode.icon} size="1.5rem" ariaHidden />
					</button>
					<a
						id="settings"
						class="action flex-none"
						href="/admin"
						title="Settings"
						aria-label="Settings"
						onclick={openAdmin}
					>
						<Icon path={mdiCog} size="1.5rem" ariaHidden />
					</a>
				</div>
				<p class="mt-1 text-sm opacity-75">Changes apply to all screens{onlyHere ? `. ${onlyHere} only for this browser` : ''}.</p>
			</div>

			<div class="flex flex-col gap-2">
				<ColorSlider
					id="background"
					label="Background"
					colors={shownBackgrounds}
					value={background}
					onchange={(background) => change({ background })}
				/>
				<ColorSlider
					id="accent"
					label="Accent"
					colors={accents}
					value={values.accent}
					onchange={(accent) => change({ accent })}
				/>
			</div>

			<!-- The rest is only about the slideshow, and some of it about the Picture Wall too -->
			{#if $currentMode === 'wall'}
				<StepSlider
					id="wall-size"
					name="Picture size"
					steps={wallSizes}
					value={$wallSize || WALL_SIZE}
					valueText={wallText}
					onchange={(size) => {
						onActivity();
						$wallSize = size;
					}}
				>
					<span class="flex justify-between">Picture size<output>{wallText}</output></span>
				</StepSlider>
				{@render forAllScreens('picture size')}
				{@render frameShapes()}
				{@render borderSizes()}
				<div class="flex flex-wrap gap-6">
					{@render checkbox('imageFill', 'Fill')}
					{@render checkbox('keepTop', 'Keep top', !values.imageFill)}
					{@render checkbox('wallMotion', 'Ken Burns')}
				</div>
			{:else if $galleryOpen}
				<div>
					<div class="row min-h-9">
						<label class="flex items-center gap-3">
							<input
								id="by-date"
								class="size-5"
								type="checkbox"
								checked={byDate}
								onchange={(event) => change({ folderOrder: event.currentTarget.checked ? direction : 'name' })}
							/>
							Order by date
						</label>
						{#if byDate}
							<select
								id="date-order"
								style="width: 9rem"
								aria-label="Order by date"
								value={values.folderOrder}
								onchange={(event) => change({ folderOrder: event.currentTarget.value as 'newest' | 'oldest' })}
							>
								<option value="newest">Newest first</option>
								<option value="oldest">Oldest first</option>
							</select>
						{/if}
					</div>
				</div>
				{@render checkbox('groupBySource', 'Group by source')}
			{:else}
			<label class="row">
				Layout
				<select
					value={values.layout}
					onchange={(event) => change({ layout: event.currentTarget.value })}
				>
					{#each layouts as [value, text] (value)}
						<option {value}>{text}</option>
					{/each}
				</select>
			</label>

			{#if isGrid}
				<StepSlider
					id="grid-size"
					name="Grid size"
					steps={GRID_SIZES}
					value={values.gridSize ?? 5}
					valueText={photosText}
					onchange={(gridSize) => change({ gridSize })}
				>
					<span class="flex justify-between">Grid size<output>{photosText}</output></span>
				</StepSlider>
				{@render forAllScreens('layout and grid size')}
				<StepSlider
					id="grid-speed"
					name="Photos every 10 s"
					steps={gridSpeeds}
					value={values.gridSpeed ?? 4}
					valueText={speedText}
					onchange={(gridSpeed) => change({ gridSpeed })}
				>
					Photos every 10 s: {speedText}
				</StepSlider>
			{:else}
				{@render forAllScreens('layout')}
				<label class="block">
					Time each photo stays: {formatSeconds(photoTime(values))}
					<input
						id="photo-time"
						class="w-full"
						type="range"
						min="0"
						max={times.length - 1}
						value={timeStep}
						aria-valuetext={formatSeconds(photoTime(values))}
						oninput={(event) => change({ photoTime: times[event.currentTarget.valueAsNumber] })}
					/>
				</label>
				<label class="block">
					Animation length: {formatSeconds(values.fadeTime ?? 1)}{slideFade(values) < (values.fadeTime ?? 1)
						? `, limited to ${formatSeconds(slideFade(values))}`
						: ''}
					<input
						id="fade-time"
						class="w-full"
						type="range"
						min="0"
						max="5"
						step="0.1"
						value={values.fadeTime}
						oninput={(event) => change({ fadeTime: event.currentTarget.valueAsNumber })}
					/>
				</label>
			{/if}
			{#if isGrid}{@render frameShapes()}{/if}
			<label class="row">
				Transition
				<select
					id="transition"
					value={isGrid && values.transition === 'crossfade' ? 'fade' : values.transition}
					onchange={(event) => change({ transition: event.currentTarget.value })}
				>
					{#each transitions as [value, text] (value)}
						{#if !(isGrid && value === 'crossfade')}<option {value}>{text}</option>{/if}
					{/each}
				</select>
			</label>
			{#if values.layout !== 'single'}{@render borderSizes()}{/if}
			<div>
				<div class="flex flex-wrap gap-6">
					{@render checkbox('imageFill', 'Fill')}
					{@render checkbox('keepTop', 'Keep top', !values.imageFill)}
					{@render checkbox('kenBurns', 'Ken Burns', !canMove(values))}
					{#if isGrid}{@render checkbox('gridWideCells', '2-Up')}{/if}
				</div>
				{#if !canMove(values)}
					<p class="mt-1 text-sm opacity-75">Ken Burns is off at grid size 17 and up</p>
				{/if}
			</div>
			{/if}

			<p role="status" class="text-sm font-semibold empty:hidden">{message}</p>
		</div>
	{/if}
</div>

<style>
	.fading {
		opacity: 0;
		transition: opacity 2.25s linear;
	}
	.guarded > :global(*) {
		pointer-events: none;
	}
	.row {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 0.75rem;
	}
	select {
		width: 7.5rem;
		flex: none;
		padding: 0.35rem 0.5rem;
		border: 1px solid #777;
		border-radius: 0.4rem;
		background: var(--panel-field-color);
		color: inherit;
	}
	.action {
		padding: 0.5rem;
		border-radius: 0.5rem;
		text-align: center;
		cursor: pointer;
		background: color-mix(in srgb, currentColor 14%, transparent);
	}
	.action:hover {
		background: color-mix(in srgb, currentColor 24%, transparent);
	}
	#quick-settings {
		/* Everything in it at 90%, but still as high as the window allows */
		--scale: 0.9;
		zoom: var(--scale);
		max-height: calc((100vh - 4.6rem) / var(--scale));
		accent-color: var(--panel-accent-color);
		color-scheme: dark;
	}
	/* Phones, upright or sideways */
	@media (pointer: coarse) and (max-width: 599px), (pointer: coarse) and (max-height: 599px) {
		#quick-settings {
			--scale: 0.81;
		}
	}
	:global([data-theme='day']) #quick-settings {
		color-scheme: light;
	}
	/* Sideways moves a slider, up and down scrolls the menu */
	#quick-settings :global(input[type='range']) {
		touch-action: pan-y;
	}
	/* Large enough for a finger. The same is in admin.html. */
	@media (pointer: coarse) {
		#quick-settings :global(input[type='range']) {
			appearance: none;
			height: 2.75rem;
			background: linear-gradient(
					color-mix(in srgb, currentColor 35%, transparent),
					color-mix(in srgb, currentColor 35%, transparent)
				)
				center / 100% 0.35rem no-repeat;
		}
		#quick-settings :global(input[type='range']::-webkit-slider-thumb) {
			appearance: none;
			width: 1.75rem;
			height: 1.75rem;
			border-radius: 50%;
			background: var(--panel-accent-color);
		}
		#quick-settings :global(input[type='range']::-moz-range-thumb) {
			width: 1.75rem;
			height: 1.75rem;
			border: 0;
			border-radius: 50%;
			background: var(--panel-accent-color);
		}
	}
</style>
