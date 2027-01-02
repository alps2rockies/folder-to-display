<script lang="ts">
	import type { DeletePlan } from '$lib/index';
	import Question from './question.svelte';

	interface Props {
		title: string;
		word: string; // photo or video
		/** What would be deleted, once the server has looked */
		plan?: DeletePlan;
		/** Why it can't be deleted */
		problem?: string;
		oncancel: () => void;
		ondelete: (plan: string) => void;
	}
	let { title, word, plan, problem, oncancel, ondelete }: Props = $props();

	let started = $state(false);
	$effect(() => {
		if (problem) started = false;
	});

	const some = (number: number, name: string) => `${number.toLocaleString()} ${name}${number === 1 ? '' : 's'}`;
</script>

<Question id="delete-question" {title} {oncancel}>
	{#if problem}
		<p role="alert">{problem}</p>
	{:else if !plan}
		<p role="status">Looking what is in there</p>
	{:else}
		<p>
			{some(plan.photos, word)}{plan.folders ? `, also from ${some(plan.folders, 'folder')} inside,` : ''}
			{plan.photos === 1 ? 'moves' : 'move'} to the hidden trash folder of {plan.photos === 1 ? 'its' : 'their'} source.
		</p>
		{#if plan.hidden}
			<p class="font-semibold">
				“Show only” hides {plan.hidden.toLocaleString()} of them now. {plan.hidden === 1 ? 'It is' : 'They are'} deleted too.
			</p>
		{/if}
		{#if plan.others}
			<p class="font-semibold">
				There {plan.others === 1 ? 'is' : 'are'} also {some(plan.others, 'other file')} in there, which the app doesn't show:
			</p>
			<!-- svelte-ignore a11y_no_noninteractive_tabindex -->
			<ul id="other-files" tabindex="0">
				{#each plan.names as name (name)}<li>{name}</li>{/each}
				{#if plan.others > plan.names.length}<li>and {(plan.others - plan.names.length).toLocaleString()} more</li>{/if}
			</ul>
			<p>Do you want to delete everything anyway?</p>
		{/if}
	{/if}
	<div class="buttons">
		<!-- svelte-ignore a11y_autofocus -->
		<button type="button" id="cancel-delete" autofocus onclick={oncancel}>{problem ? 'Close' : 'Cancel'}</button>
		{#if !problem}
			<button
				type="button"
				id="confirm-delete"
				class="delete"
				disabled={!plan || started}
				onclick={() => {
					started = true;
					ondelete(plan!.id);
				}}
			>
				{plan?.others ? 'Delete anyway' : 'Delete'}
			</button>
		{/if}
	</div>
</Question>
