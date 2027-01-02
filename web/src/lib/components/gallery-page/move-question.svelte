<script lang="ts">
	import { mdiArrowUp, mdiChevronRight, mdiFolderOutline, mdiFolderPlusOutline, mdiHistory } from '@mdi/js';
	import { onMount, tick } from 'svelte';
	import * as api from '$lib/index';
	import { recentPlaces, rememberPlace } from '$lib/hooks/recentPlaces';
	import Icon from '../elements/icon.svelte';
	import Question from './question.svelte';

	interface Props {
		/** What is moved, such as "3 photos" */
		what: string;
		folders: string[];
		photos: string[];
		videos: boolean;
		oncancel: () => void;
		/** It has begun in the server */
		onstart: (job: api.Job) => void;
	}
	let { what, folders, photos, videos, oncancel, onstart }: Props = $props();

	const SEARCH_MS = 250;

	let places: api.MovePlaces | undefined = $state.raw(); // the folders on screen
	let inside = $state(''); // the folder that is open in here
	let search = $state('');
	let naming = $state(false);
	let newName = $state('');
	let nameBox: HTMLInputElement | undefined = $state();
	let list: HTMLElement | undefined = $state();
	let problem = $state('');
	let working = $state(false);
	let plan: (api.MovePlan & { inside: string }) | undefined = $state.raw(); // once a folder is chosen, for the question
	let recent: string[] = $state.raw([]);
	let request = 0;
	let timer: number | undefined;

	const source = $derived(places?.source ?? '');
	const path = $derived(inside ? inside.split('/') : []);
	// They are all in the open folder already
	const isHere = $derived(places?.from.length === 1 && places.from[0] === inside);
	const canMove = $derived(!!places && !working && (naming ? !!newName.trim() : !isHere && !search.trim()));

	async function open(place: string, text = '') {
		window.clearTimeout(timer);
		const current = ++request;
		problem = '';
		try {
			const answer = await api.getMovePlaces(folders, photos, place, text, videos);
			if (current !== request) return;
			places = answer;
			inside = answer.inside;
			if (!text) search = '';
			recent = recentPlaces(videos, answer.source).filter((x) => !(answer.from.length === 1 && answer.from[0] === x));
			list?.scrollTo(0, 0);
			return answer;
		} catch (err) {
			if (current !== request) return;
			problem = (err as Error).message;
			recent = recent.filter((x) => x !== place); // it was renamed, moved or deleted
		}
	}

	onMount(() => {
		// It begins where they are now, if that is one folder
		open('').then((answer) => {
			if (answer?.from.length === 1 && answer.from[0]) open(answer.from[0]);
		});
		return () => {
			request++;
			window.clearTimeout(timer);
		};
	});

	function onSearch() {
		window.clearTimeout(timer);
		naming = false;
		timer = window.setTimeout(() => open(inside, search.trim()), SEARCH_MS);
	}

	async function startNaming() {
		naming = true;
		newName = problem = '';
		if (search.trim()) await open(inside);
		await tick();
		nameBox?.focus();
	}

	async function choose() {
		if (!canMove) return;
		working = true;
		problem = '';
		try {
			const name = naming ? newName.trim() : '';
			const answer = await api.planMove(folders, photos, inside, name, videos);
			plan = { ...answer, inside: [inside, name].filter(Boolean).join('/') };
		} catch (err) {
			problem = (err as Error).message;
		} finally {
			working = false;
		}
	}

	async function start() {
		if (!plan || working) return;
		working = true;
		try {
			const job = await api.startMove(plan.id, videos);
			rememberPlace(videos, source, plan.inside);
			onstart(job);
		} catch (err) {
			problem = (err as Error).message;
			plan = undefined;
		} finally {
			working = false;
		}
	}

	const shown = (place: string) => place.replaceAll('/', ' / ');
	const title = $derived(plan ? `Move ${what} to ${shown(plan.to)}?` : `Move ${what}`);
	const some = (number: number, name: string) => `${number.toLocaleString()} ${name}${number === 1 ? '' : 's'}`;
</script>

{#snippet row(place: string, name: string, icon: string)}
	<button type="button" class="row" data-place={place} onclick={() => open(place)}>
		<Icon path={icon} size="1.2rem" class="flex-none" ariaHidden />
		<span>{name}</span>
		<Icon path={mdiChevronRight} size="1.2rem" class="flex-none opacity-60" ariaHidden />
	</button>
{/snippet}

<Question id="move-question" {title} {oncancel}>
	{#if plan}
		{#if folders.length}<p>{some(plan.photos, videos ? 'video' : 'photo')} in total.</p>{/if}
		{#if plan.hidden}
			<p class="font-semibold">
				“Show only” hides {plan.hidden.toLocaleString()} of them now. {plan.hidden === 1 ? 'It moves' : 'They move'} too.
			</p>
		{/if}
		{#if plan.others}
			<p>{some(plan.others, 'file')} with the same name, such as edits, {plan.others === 1 ? 'goes' : 'go'} along.</p>
		{/if}
		{#if plan.merged.length}
			<p id="merged" class="font-semibold wrap-anywhere">
				There is already a folder named {plan.merged.map((x) => `“${x}”`).join(', ')}. Both are put together. If two files have the
				same name, the moved one gets a number.
			</p>
		{/if}
		<div class="buttons">
			<button type="button" id="back-to-folders" disabled={working} onclick={() => (plan = undefined)}>Back</button>
			<button type="button" id="confirm-move" class="go" disabled={working} onclick={start}>{plan.merged.length ? 'Merge' : 'Move'}</button>
		</div>
	{:else}
		<input
			type="search"
			id="move-search"
			class="field"
			placeholder="Search folders{source ? ` in ${source}` : ''}"
			aria-label="Search folders"
			autocomplete="off"
			bind:value={search}
			oninput={onSearch}
		/>
		{#if !search.trim()}
			<nav aria-label="Folder to move to">
				{#if inside}
					<button type="button" id="move-up" class="crumb" aria-label="One folder up" title="One folder up" onclick={() => open(path.slice(0, -1).join('/'))}>
						<Icon path={mdiArrowUp} size="1.2rem" ariaHidden />
					</button>
				{/if}
				{#each [source, ...path] as name, i (i)}
					{#if i}<span class="opacity-60" aria-hidden="true">/</span>{/if}
					{#if i < path.length}
						<button type="button" class="crumb" onclick={() => open(path.slice(0, i).join('/'))}>{name}</button>
					{:else}
						<strong>{name}</strong>
					{/if}
				{/each}
			</nav>
		{/if}
		<!-- Always as high, so that the buttons stay in their place -->
		<div bind:this={list} id="move-places">
			{#if places}
				{#if !search.trim() && recent.length}
					<h3>Recent</h3>
					{#each recent as place (place)}{@render row(place, place ? shown(place) : source, mdiHistory)}{/each}
					<h3>Folders</h3>
				{/if}
				{#each places.folders as { path: place, name } (place)}{@render row(place, search.trim() ? shown(name) : name, mdiFolderOutline)}{/each}
				{#if !places.folders.length}
					<p class="none">{search.trim() ? 'No folder was found.' : 'There are no folders in here.'}</p>
				{:else if places.total > places.folders.length}
					<p class="none">Only the first {places.folders.length} of {places.total.toLocaleString()} are listed. Search for the others.</p>
				{/if}
			{/if}
		</div>
		{#if naming}
			<input
				bind:this={nameBox}
				id="new-folder-name"
				class="field"
				placeholder="Name of the new folder"
				aria-label="Name of the new folder"
				autocomplete="off"
				bind:value={newName}
				onkeydown={(event) => event.key === 'Enter' && choose()}
			/>
		{/if}
		{#if problem}<p role="alert" class="font-semibold">{problem}</p>{/if}
		<div class="buttons">
			{#if !naming}
				<button type="button" id="new-folder" class="new" disabled={!places} onclick={startNaming}>
					<Icon path={mdiFolderPlusOutline} size="1.2rem" ariaHidden /> New folder
				</button>
			{/if}
			<!-- svelte-ignore a11y_autofocus -->
			<button type="button" id="cancel-move" autofocus onclick={oncancel}>Cancel</button>
			<button type="button" id="move-here" class="go" disabled={!canMove} title={isHere && !naming ? 'They are already in this folder' : undefined} onclick={choose}>
				Move here
			</button>
		</div>
	{/if}
</Question>

<style>
	.field {
		width: 100%;
		margin-top: 0.9rem;
		padding: 0.55rem 0.75rem;
		border-radius: 0.5rem;
		background: var(--panel-field-color);
		color: inherit;
		font-size: 1rem; /* or an iPhone zooms in */
	}
	nav {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 0.3rem;
		margin-top: 0.75rem;
		overflow-wrap: anywhere;
	}
	nav .crumb {
		padding: 0.3rem 0.5rem;
	}
	nav strong {
		padding: 0.3rem 0.2rem;
	}
	#move-places {
		height: min(17rem, 40dvh);
		margin-top: 0.6rem;
		overflow-y: auto;
		overscroll-behavior: contain;
		border-radius: 0.5rem;
		background: var(--panel-field-color);
	}
	h3 {
		padding: 0.6rem 0.75rem 0.2rem;
		font-size: 0.8rem;
		opacity: 0.75;
	}
	.row {
		display: flex;
		width: 100%;
		align-items: center;
		gap: 0.6rem;
		min-height: 2.6rem;
		padding: 0.3rem 0.75rem;
		border-radius: 0;
		background: none;
		text-align: left;
	}
	.row span {
		flex: auto;
		min-width: 0;
		overflow-wrap: anywhere;
	}
	@media (hover: hover) {
		.row:hover {
			background: color-mix(in srgb, currentColor 14%, transparent);
		}
	}
	.none {
		margin: 0;
		padding: 0.75rem;
		opacity: 0.75;
	}
	.new {
		display: flex;
		align-items: center;
		gap: 0.4rem;
		margin-right: auto;
	}
	.buttons button {
		white-space: nowrap;
	}
	.buttons .go {
		background: var(--panel-text-color);
		color: var(--panel-color);
	}
	@media (max-width: 420px) {
		.buttons {
			flex-wrap: wrap;
		}
		.new {
			flex: 1 0 100%;
			justify-content: center;
		}
	}
</style>
