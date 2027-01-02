<script lang="ts">
	import { untrack } from 'svelte';
	import * as api from '$lib/index';
	import { favoriteType } from '$lib/constants/favorites';
	import { configStore } from '$lib/stores/config.store';
	import { deleteVideo } from '$lib/hooks/deleteVideos';
	import { deleteProblem, markChanged, markChoice, photoDeleted, pictureHeld, removedPhotos, rightHeldAt, rightPressedAt, toSay, type ViewedPhoto } from '$lib/stores/viewer.store';
	import Question from '../gallery-page/question.svelte';

	// Holding the right button on a photo of the slideshow or the wall opens the list of types for it, and for deleting it

	interface Props {
		photoAt: (x: number, y: number) => ViewedPhoto | undefined;
	}
	let { photoAt }: Props = $props();

	interface Known {
		photo: ViewedPhoto;
		mark: string;
		name: string;
		version: string;
		canDelete: boolean;
	}
	let known: Known | undefined = $state.raw(); // of the photo that is held, as soon as the server has told
	let asking: Known | undefined = $state.raw(); // whether to delete it
	let deleting = $state(false);
	const word = $derived(asking?.photo.video ? 'video' : 'photo');

	$effect(() => {
		const at = $rightPressedAt;
		if (at) untrack(() => press(at.x, at.y));
	});

	async function press(x: number, y: number) {
		if (asking || $markChoice) return;
		known = undefined;
		const photo = document.getElementById('logo') ? undefined : photoAt(x, y);
		$pictureHeld = photo;
		if (!photo) return;
		try {
			const [{ mark, name, version }, canDelete] = await Promise.all([api.getPhotoAround(photo.id, 'folder', photo.video), api.canDeletePhotos()]);
			if ($pictureHeld === photo) known = { photo, mark, name, version, canDelete };
		} catch (err) {
			if ($pictureHeld === photo && $rightHeldAt) $toSay = (err as Error).message;
		}
	}

	$effect(() => {
		const at = $rightHeldAt;
		const held = known;
		if (!at || !held || held.photo !== $pictureHeld) return;
		untrack(() => {
			known = undefined; // once for each press
			if ($markChoice || asking) return;
			const { photo, mark, canDelete } = held;
			$markChoice = {
				at,
				heldOn: 'picture',
				mark,
				video: !!photo.video,
				onchoose: (type) => setMark(photo, type),
				deletes: canDelete ? [{ text: photo.video ? 'Delete video' : 'Delete photo', action: () => (asking = held) }] : []
			};
		});
	});

	// The slideshow and the wall go on
	$effect(() => {
		if (!$rightPressedAt && !$markChoice && !asking) $pictureHeld = undefined;
	});

	async function setMark({ id, video }: ViewedPhoto, type: string) {
		try {
			await api.markFavorites([], [id], type, video);
			$markChanged = { photo: id, mark: type };
			$toSay = type ? `Marked as ${favoriteType(type, $configStore)?.name}` : 'No longer marked';
		} catch (err) {
			$toSay = (err as Error).message;
		}
	}

	async function remove() {
		if (!asking || deleting) return;
		const { photo, version } = asking;
		deleting = true;
		try {
			if (photo.video) deleteVideo(photo.id);
			else {
				const { id, count } = await api.deletePhoto(photo.id, version);
				$removedPhotos = new Set([...$removedPhotos, photo.id]); // first, so that it isn't there when the slideshow goes on
				$photoDeleted = { item: id, photo: photo.id, count };
			}
		} catch (err) {
			$deleteProblem = (err as Error).message;
		} finally {
			deleting = false;
			asking = undefined;
		}
	}

	const outlined = $derived($markChoice || asking ? $pictureHeld?.from : undefined);
</script>

{#if outlined}
	<div
		id="held-picture"
		style="left: {outlined.left}px; top: {outlined.top}px; width: {outlined.width}px; height: {outlined.height}px"
	></div>
{/if}

{#if asking}
	<Question id="picture-delete-question" title="Delete this {word}?" oncancel={() => !deleting && (asking = undefined)}>
		<div class="mt-3 flex items-center gap-4">
			<img src={asking.photo.src} alt="" class="max-h-32 max-w-40 flex-none rounded-md object-contain" />
			<span class="min-w-0 wrap-anywhere">{asking.name}</span>
		</div>
		<div class="buttons">
			<!-- svelte-ignore a11y_autofocus -->
			<button type="button" id="cancel-picture-delete" autofocus disabled={deleting} onclick={() => (asking = undefined)}>Cancel</button>
			<button type="button" id="confirm-picture-delete" class="delete" disabled={deleting} onclick={remove}>Delete</button>
		</div>
	</Question>
{/if}

<style>
	#held-picture {
		position: fixed;
		z-index: 1090;
		pointer-events: none;
		outline: 2px solid #fff;
		outline-offset: -2px;
		box-shadow: inset 0 0 0 3px rgb(0 0 0 / 70%);
	}
</style>
