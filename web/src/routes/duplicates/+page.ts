import * as api from '$lib/index';
import { configStore } from '$lib/stores/config.store';
import { clientIdentifierStore } from '$lib/stores/persist.store';
import { get } from 'svelte/store';
import type { PageLoad } from './$types';

/** Only the settings, for the colors. The slideshow doesn't start here. */
export const load: PageLoad = async () => {
	api.setBearer();
	configStore.ps((await api.getConfig({ clientIdentifier: get(clientIdentifierStore) })).data);
};
