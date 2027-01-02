<script lang="ts">
	import { untrack } from 'svelte';
	import * as api from '$lib/index';
	import { favoriteType } from '$lib/constants/favorites';
	import { configStore } from '$lib/stores/config.store';
	import { deleteVideo } from '$lib/hooks/deleteVideos';
	import { deleteProblem, galleryOpen, markChanged, markChoice, menuAt, photoDeleted, pictureHeld, removedPhotos, toSay, viewedPhoto, viewedVideo, type ViewedPhoto } from '$lib/stores/viewer.store';
	import Question from '../gallery-page/question.svelte';

	// A right click on a photo of the slideshow or the wall opens the list of types for it, and for deleting it

	interface Props {
		photoAt: (x: number, y: number) => ViewedPhoto | undefined;
	}
	let { photoAt }: Props = $props();

	interface Known {
		photo: ViewedPhoto;
		name: string;
		version: string;
	}
	let asking: Known | undefined = $state.raw(); // whether to delete it
	let deleting = $state(false);
	const word = $derived(asking?.photo.video ? 'video' : 'photo');

	$effect(() => {
		const at = $menuAt;
		if (at) untrack(() => press(at));
	});

	async function press(at: DOMRect) {
		if ($viewedPhoto || $viewedVideo || $galleryOpen) return; // those have their own
		const photo = asking || $markChoice || document.getElementById('logo') ? undefined : photoAt(at.x, at.y);
		if (!photo) return ($menuAt = undefined);
		$pictureHeld = photo;
		try {
			const [{ mark, name, version }, canDelete] = await Promise.all([api.getPhotoAround(photo.id, 'folder', photo.video), api.canDeletePhotos()]);
			if ($menuAt !== at) return; // something else was pressed meanwhile
			$markChoice = {
				at,
				heldOn: 'picture',
				mark,
				video: !!photo.video,
				onchoose: (type) => setMark(photo, type),
				deletes: canDelete ? [{ text: photo.video ? 'Delete video' : 'Delete photo', action: () => (asking = { photo, name, version }) }] : []
			};
		} catch (err) {
			if ($menuAt === at) $toSay = (err as Error).message;
		}
		if ($menuAt === at) $menuAt = undefined;
	}

	// The slideshow and the wall go on
	$effect(() => {
		if (!$menuAt && !$markChoice && !asking) $pictureHeld = undefined;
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
