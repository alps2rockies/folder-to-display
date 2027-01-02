<script lang="ts">
	import { onMount, untrack } from 'svelte';
	import * as api from '$lib/index';
	import { favoriteType } from '$lib/constants/favorites';
	import { configStore } from '$lib/stores/config.store';
	import { folderLineShown, folderQuestionOpen, folderToMark, galleryOpen, markChanged, markChoice, stripLift, toSay, undoLineShown, viewedPhoto, viewedVideo } from '$lib/stores/viewer.store';
	import Question from '../gallery-page/question.svelte';
	import Icon from './icon.svelte';
	import MarkChoice from './mark-choice.svelte';

	// Holding a type in the list of a photo or a video asks whether to mark its folder

	const UNDO_MS = 10_000;
	const MESSAGE_MS = 6000;

	interface Folder {
		id: string;
		name: string;
		count: number;
		hidden: number; // by the filter
		nested: boolean;
		video: boolean;
		before: string; // the type that it is
		now: string; // what it would become, or empty for none
	}

	let asking: Folder | undefined = $state.raw();
	let changed: Folder | undefined = $state.raw(); // which Undo is for
	let text = $state('');
	let working = $state(false);
	let timer: number | undefined;

	const nameOf = (type: string) => favoriteType(type, $configStore)?.name ?? '';
	const title = $derived.by(() => {
		if (!asking) return '';
		const { name, before, now } = asking;
		if (!now) return `Remove the mark ${nameOf(before)} from the folder “${name}”?`;
		if (before) return `Change the mark of the folder “${name}” from ${nameOf(before)} to ${nameOf(now)}?`;
		return `Mark the folder “${name}” as ${nameOf(now)}?`;
	});

	$effect(() => {
		const held = $folderToMark;
		if (held) untrack(() => ask(held));
	});
	$effect(() => folderLineShown.set(!!text));
	$effect(() => {
		const message = $toSay;
		if (message) untrack(() => (say(message), ($toSay = '')));
	});

	async function ask({ photo, type, video }: NonNullable<typeof $folderToMark>) {
		$folderToMark = undefined;
		if ($folderQuestionOpen) return;
		$folderQuestionOpen = true;
		const behind = (shownBehind = nowBehind);
		try {
			const around = await api.getPhotoAround(photo, 'folder', video);
			if (nowBehind !== behind) return;
			if (!around.folderId) return say("A whole source can't be marked");
			const before = around.folderMark;
			if (!type && !before) return say(`“${around.folder}” isn't marked`);
			asking = {
				id: around.folderId,
				name: around.folder,
				count: around.folderCount,
				hidden: around.folderHidden,
				nested: around.folderNested,
				video,
				before,
				now: before === type ? '' : type
			};
		} catch (err) {
			say((err as Error).message);
		} finally {
			if (!asking) $folderQuestionOpen = false;
		}
	}

	function cancel() {
		asking = undefined;
		$folderQuestionOpen = false;
	}

	// The button for back can close what is behind the question
	const nowBehind = $derived(`${$viewedPhoto?.id} ${$viewedVideo?.id} ${$galleryOpen}`);
	let shownBehind = '';
	let choiceBehind = '';
	$effect(() => {
		if (!$markChoice) choiceBehind = '';
		else if (!choiceBehind) choiceBehind = nowBehind;
		else if (nowBehind !== choiceBehind) $markChoice = undefined;
	});
	$effect(() => {
		if (nowBehind !== shownBehind && asking) untrack(cancel);
	});

	function say(message: string, ms = MESSAGE_MS) {
		changed = undefined;
		text = message;
		window.clearTimeout(timer);
		timer = window.setTimeout(() => (text = ''), ms);
	}

	async function mark(folder: Folder, type: string) {
		if (working) return false;
		working = true;
		try {
			await api.markFavorites([folder.id], [], type, folder.video);
			$markChanged = { photo: folder.id, mark: type };
			return true;
		} catch (err) {
			say((err as Error).message);
			return false;
		} finally {
			working = false;
		}
	}

	async function confirm() {
		const folder = asking;
		if (!folder || working) return;
		const done = await mark(folder, folder.now);
		cancel();
		if (!done) return;
		say(folder.now ? `“${folder.name}” marked as ${nameOf(folder.now)}` : `“${folder.name}” no longer marked`, UNDO_MS);
		changed = folder;
	}

	async function undo() {
		const folder = changed;
		if (folder && (await mark(folder, folder.before))) text = '';
	}

	const keepFocus = (event: MouseEvent) => event.preventDefault();
	onMount(() => () => window.clearTimeout(timer));
</script>

{#if $markChoice}
	{#key $markChoice}<MarkChoice {...$markChoice} />{/key}
{/if}

{#if asking}
	<Question id="folder-mark-question" {title} oncancel={cancel}>
		<p>
			It has {asking.count.toLocaleString()}
			{asking.video ? 'video' : 'photo'}{asking.count === 1 ? '' : 's'}{asking.nested ? ', counting the folders inside it' : ''}.
			{#if asking.hidden}“Show only” hides {asking.hidden.toLocaleString()} of them now, which count too.{/if}
			{#if asking.now}
				Those that you add later count too.
			{:else}
				Marks of their own stay.
			{/if}
		</p>
		<div class="buttons">
			<!-- svelte-ignore a11y_autofocus -->
			<button type="button" id="cancel-folder-mark" autofocus onclick={cancel}>Cancel</button>
			<button type="button" id="confirm-folder-mark" disabled={working} onclick={confirm}>
				<span class="flex items-center gap-2">
					{#if asking.now}<Icon path={favoriteType(asking.now, $configStore)?.icon ?? ''} size="1.2rem" ariaHidden />{/if}
					{asking.now ? (asking.before ? 'Change' : 'Mark') : 'Remove'}
				</span>
			</button>
		</div>
	</Question>
{/if}

<!-- Clicks and swipes in here are not for the slideshow or the photo -->
<div data-quick-settings data-deleted-photos>
	{#if text}
		<div
			id="folder-mark-line"
			role="status"
			class:in-gallery={$galleryOpen && !$viewedPhoto && !$viewedVideo}
			style:--lift="{($viewedVideo ? 4.5 : $stripLift) + ($undoLineShown ? 3.6 : 0)}rem"
			class="fixed left-1/2 z-1150 flex w-max max-w-[calc(100vw-2rem)] -translate-x-1/2 items-center gap-4 rounded-lg px-4 py-1"
		>
			<span class="min-w-0 py-2 wrap-anywhere">{text}</span>
			{#if changed}
				<button type="button" id="undo-folder-mark" disabled={working} onmousedown={keepFocus} onclick={undo}>Undo</button>
			{/if}
		</div>
	{/if}
</div>

<style>
	/* Where the line for deleted photos is, or above it */
	#folder-mark-line {
		bottom: calc(6.5rem + var(--lift));
		background: rgb(0 0 0 / 80%);
		color: #fff;
		text-shadow: 0 0 3px rgb(0 0 0 / 80%);
	}
	#folder-mark-line.in-gallery {
		bottom: calc(1.5rem + var(--lift));
	}
	#undo-folder-mark {
		flex: none;
		padding: 0.5rem;
		font-weight: 600;
		cursor: pointer;
		text-decoration: underline;
		text-underline-offset: 0.2em;
	}
</style>
