import * as api from '$lib/index';
import { deleteProblem, deletingMany, fileJobRunning, videosLeaving } from '$lib/stores/viewer.store';
import { get } from 'svelte/store';

/*
 * A large video can take a while to delete, if it has to be copied to another disk. So those that are deleted
 * meanwhile wait here for their turn. They have left the screen already, and come back if it fails.
 */
let queue: string[] = [];
let working = false;

const leave = (ids: string[], gone: boolean) =>
	videosLeaving.update((before) => new Set(gone ? [...before, ...ids] : [...before].filter((x) => !ids.includes(x))));

export function deleteVideo(id: string) {
	if (get(videosLeaving).has(id)) return;
	leave([id], true);
	queue.push(id);
	if (!working) work();
}

async function work() {
	working = true;
	try {
		for (let id; (id = queue.shift()); ) {
			try {
				await whenFree();
				const plan = await api.planDelete([], [id], true);
				deletingMany.set(await api.deleteMany(plan.id, true));
				// The line at the bottom follows it until it ends
				await new Promise((resolve) => window.setTimeout(resolve));
				await whenFree();
			} catch (err) {
				leave([id, ...queue], false);
				queue = [];
				deleteProblem.set((err as Error).message);
			}
		}
	} finally {
		working = false;
	}
}

const whenFree = () =>
	new Promise<void>((resolve) => {
		let free = false;
		const stop = fileJobRunning.subscribe((running) => {
			if (running || free) return;
			free = true;
			resolve();
			queueMicrotask(() => stop()); // it isn't set yet if this is the first call
		});
	});

/** After it was stopped or has failed, the others that wait stay too */
export function forgetWaiting() {
	leave(queue, false);
	queue = [];
}
