import type { Duplicate, DuplicateGroup } from '$lib/index';

/** The copies that go in each group, by its id. Those of other groups are as the server suggests. */
export type Marks = Record<string, string[]>;

/** All but the first one, and never those in a source that is read-only */
export const suggested = (group: DuplicateGroup) => group.files.slice(1).filter((x) => !x.readOnly).map((x) => x.id);

export const marked = (group: DuplicateGroup, marks: Marks) => marks[group.id] ?? suggested(group);

const foldersOf = (path: string) => {
	const parts = path.split('/').slice(0, -1);
	return parts.map((_, i) => parts.slice(0, i + 1).join('/'));
};

const isIn = (path: string, folder: string) => path.startsWith(folder + '/');

/** Folders that have copies of photos which are somewhere else too, and in how many of these groups */
export function foldersToKeep(groups: DuplicateGroup[], most = 500): [string, number][] {
	const counts = new Map<string, number>();
	for (const { files } of groups) {
		const inside = new Map<string, number>();
		for (const { path } of files) for (const folder of foldersOf(path)) inside.set(folder, (inside.get(folder) ?? 0) + 1);
		for (const [folder, count] of inside) if (count < files.length) counts.set(folder, (counts.get(folder) ?? 0) + 1);
	}
	return [...counts]
		.sort((a, b) => b[1] - a[1])
		.slice(0, most)
		.sort((a, b) => a[0].localeCompare(b[0], undefined, { numeric: true }));
}

/** Keeps the copies in this folder and deletes the others. Groups without copies in it, or only there, don't change. */
export function keepIn(folder: string, groups: DuplicateGroup[], marks: Marks): Marks {
	const changed = { ...marks };
	for (const { id, files } of groups) {
		const outside = files.filter((x) => !isIn(x.path, folder));
		if (outside.length && outside.length < files.length) changed[id] = outside.filter((x) => !x.readOnly).map((x) => x.id);
	}
	return changed;
}

/** The folders that these are in, those with the most first */
export function countFolders(files: Duplicate[]): [string, number][] {
	const counts = new Map<string, number>();
	for (const { path } of files) {
		const folder = path.slice(0, path.lastIndexOf('/'));
		counts.set(folder, (counts.get(folder) ?? 0) + 1);
	}
	return [...counts].sort((a, b) => b[1] - a[1]);
}
