<script lang="ts">
	import { favoriteType } from '$lib/constants/favorites';
	import { configStore } from '$lib/stores/config.store';
	import Icon from './icon.svelte';

	interface Props {
		/** The type of favorite, or empty for none */
		mark: string | undefined;
		size: string;
		/** Just given: it fills with its color from its center, for as long as RED_MS */
		given?: boolean;
		splash?: boolean;
		/** In the middle of the screen. It keeps its color. */
		large?: boolean;
		/** The large one has just arrived, so it has its color at once */
		arrived?: boolean;
	}

	let { mark, size, given = false, splash = true, large = false, arrived = false }: Props = $props();

	const BITS = Array.from({ length: 12 }, (_, i) => ({
		angle: i * 30,
		symbol: i % 3 === 0,
		color: i % 2
	}));
	const type = $derived(favoriteType(mark, $configStore));
	const first = $derived(favoriteType($configStore.favoriteTop?.[0], $configStore)); // which a click makes of a photo without one
</script>

{#if type && given}
	{#key type.id}
	<span class="given" class:large class:arrived style="font-size: {size}; --color: {type.colors[0]}">
		<span class="swell" data-symbol>
			<Icon path={type.outline || type.icon} outlined={!type.outline} ariaHidden />
			<span class="fill"><Icon path={type.icon} ariaHidden /></span>
			<span class="fill colored"><Icon path={type.icon} ariaHidden /></span>
		</span>
		{#if splash && !arrived}
			{#each BITS as { angle, symbol, color } (angle)}
				<span class="bit" style="--angle: {angle}deg; color: {type.colors[color]}">
					{#if symbol}<Icon path={type.icon} size="0.34em" ariaHidden />{:else}<span class="dot"></span>{/if}
				</span>
			{/each}
		{/if}
	</span>
	{/key}
{:else if type}
	<Icon path={type.icon} {size} ariaHidden />
{:else if first}
	<Icon path={first.outline || first.icon} outlined={!first.outline} {size} ariaHidden />
{/if}

<style>
	.given,
	.swell {
		position: relative;
		display: block;
		width: 1em;
		height: 1em;
		line-height: 0;
	}
	.given {
		pointer-events: none;
	}
	.swell {
		animation: swell 0.5s ease-out;
	}
	.fill {
		position: absolute;
		inset: 0;
		animation: fill 0.3s linear both;
	}
	.colored {
		color: var(--color);
		animation:
			fill 0.3s linear both,
			usual 0.25s 0.75s forwards;
	}
	.large .swell {
		filter: drop-shadow(0 0 0.06em rgb(0 0 0 / 55%));
	}
	.large :is(.swell, .fill, .bit) {
		animation-delay: 0.12s;
	}
	.large .colored {
		animation: fill 0.3s 0.12s linear both;
	}
	.large .bit {
		animation-delay: 0.39s;
	}
	.arrived .swell {
		animation-duration: 0.35s;
	}
	.arrived .fill {
		animation: none;
	}
	.arrived .colored {
		animation: usual 0.25s 0.75s forwards;
	}
	.bit {
		position: absolute;
		inset: 0;
		display: grid;
		place-items: center;
		opacity: 0;
		animation: splash 0.55s 0.27s ease-out;
	}
	.dot {
		width: 0.14em;
		height: 0.14em;
		border-radius: 50%;
		background: currentColor;
	}
	@keyframes fill {
		from {
			clip-path: circle(0);
		}
		to {
			clip-path: circle(48%);
		}
	}
	@keyframes swell {
		50% {
			transform: scale(1.2);
		}
	}
	@keyframes usual {
		to {
			opacity: 0;
		}
	}
	@keyframes splash {
		from {
			opacity: 1;
			transform: rotate(var(--angle)) translateY(-0.45em) rotate(calc(-1 * var(--angle)));
		}
		40% {
			opacity: 1;
		}
		to {
			opacity: 0;
			transform: rotate(var(--angle)) translateY(-1.25em) rotate(calc(-1 * var(--angle))) scale(0.5);
		}
	}
	@media (prefers-reduced-motion: reduce) {
		.swell,
		.fill {
			animation: none;
		}
		.bit {
			display: none;
		}
	}
</style>
