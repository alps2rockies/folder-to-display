<script lang="ts">
	import * as api from '$lib/index';
	import { onMount, tick } from 'svelte';
	import { MediaQuery, SvelteSet } from 'svelte/reactivity';
	import { mdiCheck } from '@mdi/js';
	import Icon from '$lib/components/elements/icon.svelte';
	import { configStore } from '$lib/stores/config.store';
	import { applyTheme } from '$lib/hooks/useTheme';
	import { countFolders, foldersToKeep, keepIn, marked, type Marks } from './selection';

	const ON_PAGE = 50;
	const PROGRESS_MS = 500;
	const HOLD_MS = 500; // on a box, to tick all up to it
	const FOLDERS_SHOWN = 8; // in the question

	let list: api.Duplicates | undefined = $state.raw();
	let marks: Marks = $state.raw({});
	const ticked = new SvelteSet<string>();
	let page = $state(0);
	let problem = $state('');
	let message = $state('');
	let job: api.Job | undefined = $state.raw(); // while it runs
	let stopping = $state(false);
	let undo: (() => Promise<void>) | undefined = $state.raw();
	let question: HTMLDialogElement;
	let top: HTMLElement;

	const deviceIsDark = new MediaQuery('(prefers-color-scheme: dark)');
	$effect(() => applyTheme($configStore, deviceIsDark.current));

	const groups = $derived(list?.groups ?? []);
	const pages = $derived(Math.max(1, Math.ceil(groups.length / ON_PAGE)));
	const shown = $derived(groups.slice(page * ON_PAGE, (page + 1) * ON_PAGE));
	const extra = $derived(groups.reduce((sum, x) => sum + x.files.length - 1, 0));
	const extraSize = $derived(groups.reduce((sum, x) => sum + (x.files.length - 1) * x.size, 0));
	const chosen = $derived(groups.filter((x) => ticked.has(x.id)));
	const going = $derived(chosen.flatMap((group) => {
		const ids = marked(group, marks);
		return group.files.filter((x) => ids.includes(x.id)).map((file) => ({ ...file, size: group.size }));
	}));
	const goingSize = $derived(going.reduce((sum, x) => sum + x.size, 0));
	const goingFavorites = $derived(going.filter((x) => x.marked).length);
	const goingFolders = $derived(countFolders(going));
	const folders = $derived(foldersToKeep(chosen));

	const count = (x: number, word: string) => `${x.toLocaleString()} ${word}${x === 1 ? '' : 's'}`;
	const space = (bytes: number) => {
		const [size, unit] = bytes >= 1e9 ? [1e9, 'GB'] : bytes >= 1e6 ? [1e6, 'MB'] : [1e3, 'KB'];
		return `${(bytes / size).toLocaleString(undefined, { maximumFractionDigits: 1 })} ${unit}`;
	};
	const date = (seconds: number) => new Date(seconds * 1000).toLocaleDateString();

	// The same as in admin.html
	function progress({ kind, phase, done, total, copied, size }: api.Job) {
		if (kind === 'delete') return `Deleting ${done.toLocaleString()} of ${count(total, 'photo')}`;
		if (kind === 'undelete') return `Putting back ${done.toLocaleString()} of ${count(total, 'photo')}`;
		if (phase === 'read') return `Comparing the photos, ${Math.min(99, Math.floor((100 * copied) / (size || 1)))}%`;
		return `${phase === 'compare' ? 'Comparing' : 'Looking at'} ${done.toLocaleString()} of ${count(total, 'photo')}`;
	}

	async function load() {
		const next = await api.getDuplicates();
		const there = new Set(next.groups.map((x) => x.id));
		for (const id of [...ticked]) if (!there.has(id)) ticked.delete(id);
		// A group with other copies than before is as suggested again
		const before = new Map(groups.map((x) => [x.id, x.files.length]));
		marks = Object.fromEntries(next.groups.filter((x) => marks[x.id] && before.get(x.id) === x.files.length).map((x) => [x.id, marks[x.id]]));
		list = next;
		page = Math.min(page, Math.max(0, Math.ceil(next.groups.length / ON_PAGE) - 1));
	}

	/** Shows what went wrong, if anything does */
	async function attempt(action: () => Promise<unknown>) {
		problem = '';
		try {
			await action();
		} catch (err) {
			problem = err instanceof Error ? err.message : String(err);
		}
	}

	/** Waits until the work in the server is done. Returns its end. */
	async function follow(now: api.Job) {
		const { id, kind } = now;
		stopping = false;
		try {
			while (now.running && now.id === id) {
				job = now;
				await new Promise((resolve) => window.setTimeout(resolve, PROGRESS_MS));
				now = await api.getJob(kind === 'duplicates' ? kind : 'files');
			}
		} finally {
			job = undefined;
		}
		return now;
	}

	const search = () =>
		attempt(async () => {
			message = '';
			undo = undefined;
			const { reason } = await follow(await api.searchDuplicates());
			await load();
			if (reason) problem = reason;
		});

	async function afterDelete(started: api.Job) {
		const { done, total, reason, items = [] } = await follow(started);
		message = `Deleted ${done.toLocaleString()}${done < total ? ` of ${total.toLocaleString()}` : ''} ${total === 1 ? 'photo' : 'photos'}.`;
		problem = done < total ? reason || 'It was stopped.' : '';
		undo = items.length ? () => putBack(items) : undefined;
		if (done) ticked.clear(); // what is left of them may look different now
		await load();
	}

	const remove = () =>
		attempt(async () => {
			question.close();
			message = '';
			undo = undefined;
			const wanted = chosen.map((x) => [x.id, marked(x, marks)] as const).filter(([, ids]) => ids.length);
			await afterDelete(await api.deleteDuplicates(Object.fromEntries(wanted)));
		});

	async function putBack(items: string[]) {
		await attempt(async () => {
			message = '';
			undo = undefined;
			let back = 0;
			let all = 0;
			let reason = '';
			const left: string[] = [];
			for (const item of items) {
				const started = await api.undeletePhoto(item);
				if (!('kind' in started)) continue;
				const end = await follow(started);
				back += end.done;
				all += end.total;
				if (end.done < end.total) left.push(item);
				reason ||= end.reason;
			}
			message = `${count(back, 'photo')} put back.`;
			if (back < all) {
				problem = `${count(all - back, 'photo')} could not be put back. ${reason}`;
				undo = () => putBack(left);
			}
			await load();
		});
	}

	const keep = (group: api.DuplicateGroup) =>
		attempt(async () => {
			await api.keepDuplicates([group.id]);
			message = 'That group doesn\'t show anymore, unless there is another copy.';
			undo = undefined;
			await load();
		});

	const showKept = () =>
		attempt(async () => {
			await api.keepDuplicates();
			message = '';
			await load();
		});

	// Ticking groups. With Shift or a long press, all from the last one to this one.
	let last: string | undefined;
	let held = false;
	let holdTimer: number | undefined;

	function toggle(id: string, range: boolean) {
		problem = '';
		const from = groups.findIndex((x) => x.id === last);
		const to = groups.findIndex((x) => x.id === id);
		if (range && from >= 0) for (const x of groups.slice(Math.min(from, to), Math.max(from, to) + 1)) ticked.add(x.id);
		else if (!ticked.delete(id)) ticked.add(id);
		last = id;
	}

	function startHold(id: string) {
		held = false;
		window.clearTimeout(holdTimer);
		holdTimer = window.setTimeout(() => {
			held = true;
			toggle(id, true);
		}, HOLD_MS);
	}
	const endHold = () => window.clearTimeout(holdTimer);

	function onTick(event: MouseEvent, id: string) {
		if (held) held = false;
		else toggle(id, event.shiftKey);
	}

	const tickAll = (some: api.DuplicateGroup[]) => some.forEach((x) => ticked.add(x.id));

	/** The first tap only ticks the group, so that it shows what is suggested */
	function onPhoto(group: api.DuplicateGroup, file: api.Duplicate) {
		problem = '';
		if (!ticked.has(group.id)) {
			ticked.add(group.id);
			last = group.id;
			return;
		}
		const ids = marked(group, marks);
		const next = ids.includes(file.id) ? ids.filter((x) => x !== file.id) : [...ids, file.id];
		if (file.readOnly) problem = 'This source is read-only, so its photos always stay.';
		else if (next.length === group.files.length) problem = 'At least one copy has to stay. Choose another one to keep first.';
		else marks = { ...marks, [group.id]: next };
	}

	function onFolder(event: Event & { currentTarget: HTMLSelectElement }) {
		const folder = event.currentTarget.value;
		event.currentTarget.value = '';
		if (!folder) return;
		marks = keepIn(folder, chosen, marks);
		message = `In the selected groups, the copies in ${folder} stay.`;
		problem = '';
		undo = undefined;
	}

	async function turn(to: number) {
		page = to;
		await tick();
		top.scrollIntoView();
	}

	/** One picture for all copies, loaded when it is about to be seen */
	function preview(node: HTMLElement, id: string) {
		let url = '';
		let ended = false;
		const watcher = new IntersectionObserver(
			([entry]) => {
				if (!entry.isIntersecting) return;
				watcher.disconnect();
				api.downloadPhoto(async () => {
					if (ended) return;
					url = URL.createObjectURL(await api.getDuplicatePreview(id));
					if (ended) URL.revokeObjectURL(url);
					else node.style.setProperty('--picture', `url("${url}")`);
				}).catch((err) => console.warn(err));
			},
			{ rootMargin: '300px' }
		);
		watcher.observe(node);
		return {
			destroy() {
				ended = true;
				watcher.disconnect();
				if (url) URL.revokeObjectURL(url);
			}
		};
	}

	onMount(() => {
		attempt(async () => {
			await load();
			// Something may still be running from before
			const [files, searching] = [await api.getJob(), await api.getJob('duplicates')];
			if (files.running && files.items) await afterDelete(files);
			else if (searching.running) {
				await follow(searching);
				await load();
			}
		});
		return endHold;
	});
</script>

<main bind:this={top}>
	<header>
		<h1>Duplicates</h1>
		<button type="button" onclick={search} disabled={!!job}>{list?.searched ? 'Search again' : 'Find duplicates'}</button>
		<button type="button" onclick={() => (location.href = '/admin')}>Admin page</button>
	</header>

	{#if list}
		{#if !list.searched}
			<p class="hint">Finds photos that are exactly the same file, in all photo sources that are on. The first search can take a while.</p>
		{:else if !groups.length}
			<p class="hint">No identical photos found. Last searched {new Date(list.searched * 1000).toLocaleString()}.</p>
		{:else}
			<p class="hint">
				{count(groups.length, 'group')} with {extra.toLocaleString()} extra {extra === 1 ? 'copy' : 'copies'}, {space(extraSize)}. Tick groups, then tap a
				photo to switch between Keep and Delete.
				{#if list.total > groups.length}These are the first of {list.total.toLocaleString()} groups.{/if}
			</p>
			<div class="bar">
				{#if pages > 1}<button type="button" onclick={() => tickAll(shown)}>Select this page ({shown.length})</button>{/if}
				<button type="button" onclick={() => tickAll(groups)}>Select all {groups.length.toLocaleString()}</button>
				<button type="button" onclick={() => ticked.clear()} disabled={!chosen.length}>Clear</button>
				<select aria-label="Keep the copies in a folder" disabled={!folders.length} onchange={onFolder}>
					<option value="">Keep the copies in…</option>
					{#each folders as [folder, number] (folder)}
						<option value={folder}>{folder} ({number.toLocaleString()})</option>
					{/each}
				</select>
			</div>
		{/if}
		{#if list.hidden}
			<p class="hint">{count(list.hidden, 'group')} marked as not duplicates. <button type="button" class="link" onclick={showKept}>Show again</button></p>
		{/if}
	{/if}

	{#each shown as group (group.id)}
		{@const ids = marked(group, marks)}
		{@const on = ticked.has(group.id)}
		<section class:on aria-label={group.files[0].path}>
			<div class="top">
				<button
					type="button"
					class="tick"
					role="checkbox"
					aria-checked={on}
					onpointerdown={() => startHold(group.id)}
					onpointerup={endHold}
					onpointerleave={endHold}
					onpointercancel={endHold}
					onclick={(event) => onTick(event, group.id)}
				>
					<span class="box">{#if on}<Icon path={mdiCheck} size="1.1rem" ariaHidden />{/if}</span>
					{count(group.files.length, 'identical file')}, {space(group.size)}
				</button>
				<button type="button" class="link" onclick={() => keep(group)} disabled={!!job}>Not duplicates</button>
			</div>
			<div class="files" use:preview={group.files[0].id}>
				{#each group.files as file, i (file.id)}
					{@const goes = ids.includes(file.id)}
					<button type="button" class="file" class:goes={on && goes} class:stays={on && !goes} onclick={() => onPhoto(group, file)}>
						<span class="picture">{#if on}<b>{goes ? 'Delete' : 'Keep'}</b>{/if}</span>
						<span class="path">{file.path}</span>
						<small>{date(file.time)}{file.readOnly ? ', read-only' : ''}</small>
						{#if file.marked}<small class="good">{file.mark ? `Marked as ${file.mark}` : 'Has a favorite mark'}</small>
						{:else if !i && !file.readOnly}<small class="good">Oldest file</small>{/if}
					</button>
				{/each}
			</div>
		</section>
	{/each}

	{#if pages > 1}
		<nav aria-label="Pages">
			<button type="button" onclick={() => turn(page - 1)} disabled={!page}>Previous</button>
			<span>Page {page + 1} of {pages}</span>
			<button type="button" onclick={() => turn(page + 1)} disabled={page >= pages - 1}>Next</button>
		</nav>
	{/if}
</main>

{#if job || message || problem || chosen.length}
	<footer>
		<div class="status" role="status">
			{#if job}{progress(job)}
			{:else}
				{#if message}<span>{message}</span>{/if}
				{#if problem}<span class="problem">{problem}</span>{/if}
				{#if chosen.length}
					<span>{count(chosen.length, 'group')} selected, {space(goingSize)}</span>
					{#if list?.destructive}<small class="good">At least one copy of each photo stays</small>
					{:else}<small>To delete, turn on Destructive mode on the admin page.</small>{/if}
				{/if}
			{/if}
		</div>
		{#if job}
			<button type="button" disabled={stopping} onclick={() => { stopping = true; attempt(() => api.stopJob(job!.id)); }}>{stopping ? 'Stopping…' : 'Stop'}</button>
		{:else}
			{#if undo}<button type="button" onclick={undo}>Undo</button>{/if}
			{#if chosen.length && list?.destructive}
				<button type="button" class="delete" disabled={!going.length} onclick={() => question.showModal()}>Delete {count(going.length, 'photo')}…</button>
			{/if}
		{/if}
	</footer>
{/if}

<dialog bind:this={question} aria-labelledby="question-title">
	<h2 id="question-title">Delete {count(going.length, 'photo')}?</h2>
	<p>{space(goingSize)} from {count(goingFolders.length, 'folder')}. At least one copy of each photo stays.</p>
	<ul>
		{#each goingFolders.slice(0, FOLDERS_SHOWN) as [folder, number] (folder)}<li>{folder} <small>({number.toLocaleString()})</small></li>{/each}
		{#if goingFolders.length > FOLDERS_SHOWN}<li>and {count(goingFolders.length - FOLDERS_SHOWN, 'more folder')}</li>{/if}
	</ul>
	{#if goingFavorites}<p class="problem">{count(goingFavorites, 'photo')} of these {goingFavorites === 1 ? 'is a favorite' : 'are favorites'}. The copies that stay don't get the mark.</p>{/if}
	<p class="hint">They move to the folder .alpvio-trash in their source. You can put them back with Undo or in Deleted media.</p>
	<div class="bar">
		<button type="button" class="delete" onclick={remove}>Delete</button>
		<!-- svelte-ignore a11y_autofocus -->
		<button type="button" autofocus onclick={() => question.close()}>Cancel</button>
	</div>
</dialog>

<style>
	:global(html:has(main)) {
		background: var(--panel-color);
	}
	main,
	footer,
	dialog {
		color: var(--panel-text-color);
		background: var(--panel-color);
		--good: light-dark(#1d6b38, #7fd197);
		--bad: light-dark(#b3261e, #ff9a92);
	}
	:global(:root[data-theme='night']) {
		color-scheme: dark;
	}
	:global(:root[data-theme='day']) {
		color-scheme: light;
	}
	main {
		max-width: 90rem;
		margin: 0 auto;
		padding: max(1rem, env(safe-area-inset-top)) max(1.2rem, env(safe-area-inset-right)) 9rem max(1.2rem, env(safe-area-inset-left));
	}
	header,
	.bar,
	nav {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 0.5rem;
	}
	h1 {
		margin-right: auto;
		font-size: 1.5rem;
		font-weight: 600;
	}
	.hint {
		margin: 0.7rem 0;
		opacity: 0.75;
	}
	button:not(.link, .tick, .file),
	select {
		min-height: 2.6rem;
		padding: 0.3rem 0.9rem;
		border-radius: 0.5rem;
		background: #8883;
	}
	select {
		max-width: 100%;
		min-width: 0;
		width: 15rem;
	}
	option {
		color: var(--panel-text-color);
		background: var(--panel-color);
	}
	button:disabled,
	select:disabled {
		opacity: 0.45;
	}
	button.delete:not(.link) {
		color: #fff;
		background: #b3261e;
	}
	button:focus-visible,
	select:focus-visible {
		outline: 3px solid var(--panel-accent-color);
		outline-offset: 2px;
	}
	.link {
		flex: none;
		min-height: 2.4rem;
		text-decoration: underline;
		opacity: 0.8;
	}
	section {
		margin-top: 1.4rem;
	}
	.top {
		display: flex;
		justify-content: space-between;
		gap: 1rem;
	}
	.tick {
		display: flex;
		align-items: center;
		gap: 0.7rem;
		min-height: 2.75rem;
		text-align: left;
		touch-action: manipulation;
		user-select: none;
		-webkit-touch-callout: none;
	}
	.box {
		display: grid;
		flex: none;
		place-items: center;
		width: 1.5rem;
		height: 1.5rem;
		border: 2px solid #888;
		border-radius: 0.3rem;
	}
	.on .box {
		color: var(--panel-color);
		border-color: var(--panel-accent-color);
		background: var(--panel-accent-color);
	}
	.files {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(min(15rem, 45%), 1fr));
		gap: 0.7rem;
	}
	.file {
		display: flex;
		flex-direction: column;
		max-width: 22rem;
		min-width: 0;
		text-align: left;
		touch-action: manipulation;
	}
	.picture {
		position: relative;
		width: 100%;
		aspect-ratio: 3 / 2;
		margin-bottom: 0.35rem;
		overflow: hidden;
		border: 3px solid #8886;
		border-radius: 0.4rem;
		background: #8882;
	}
	.picture::before {
		content: '';
		position: absolute;
		inset: 0;
		background: var(--picture, none) center / contain no-repeat;
	}
	.goes .picture {
		border-color: #b3261e;
	}
	.goes .picture::before {
		opacity: 0.4;
	}
	.stays .picture {
		border-color: #2e8049;
	}
	b {
		position: absolute;
		top: 0.4rem;
		left: 0.4rem;
		padding: 0.15rem 0.5rem;
		border-radius: 0.3rem;
		color: #fff;
		background: #2e8049;
		font-size: 0.85rem;
	}
	.goes b {
		background: #b3261e;
	}
	.path {
		overflow-wrap: anywhere;
		line-height: 1.3;
	}
	small {
		font-size: 0.82rem;
		opacity: 0.8;
	}
	.good {
		color: var(--good);
		opacity: 1;
	}
	.problem {
		color: var(--bad);
	}
	@media (max-width: 30rem) {
		h1 {
			width: 100%;
		}
	}
	nav {
		justify-content: center;
		gap: 1rem;
		margin-top: 2rem;
	}
	footer {
		position: fixed;
		inset: auto 0 0;
		display: flex;
		align-items: center;
		gap: 0.6rem;
		padding: 0.7rem max(1.2rem, env(safe-area-inset-right)) max(0.7rem, env(safe-area-inset-bottom)) max(1.2rem, env(safe-area-inset-left));
		border-top: 1px solid #8886;
	}
	footer button {
		flex: none;
	}
	.status {
		display: flex;
		flex: 1;
		flex-direction: column;
		min-width: 0;
	}
	dialog {
		width: 30rem;
		max-width: calc(100vw - 2rem);
		max-height: 85dvh;
		margin: auto;
		padding: 1.2rem;
		overflow-y: auto;
		border: 1px solid #8886;
		border-radius: 0.8rem;
	}
	dialog::backdrop {
		background: #000a;
	}
	h2 {
		margin-bottom: 0.5rem;
		font-size: 1.2rem;
		font-weight: 600;
	}
	ul {
		margin: 0.6rem 0;
		overflow-wrap: anywhere;
	}
</style>
