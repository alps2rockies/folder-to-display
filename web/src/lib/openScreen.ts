import * as api from '$lib/index';
import { configStore } from '$lib/stores/config.store';
import { authSecretStore, clientIdentifierStore } from '$lib/stores/persist.store';
import { openView } from '$lib/opening';
import { shieldPending } from '$lib/stores/shield.store';
import { get } from 'svelte/store';

/** Loads the settings of this screen before the slideshow starts, at each address that shows it. */
export const openScreen = async (url: URL) => {
	const clientParam = url.searchParams.get('client');
	if (clientParam) {
		clientIdentifierStore.set(clientParam);
	}

	const authSecret = url.searchParams.get('authsecret');
	if (authSecret) authSecretStore.set(authSecret);
	api.setBearer(); // the names of the categories need the token

	const configRequest = await api.getConfig({ clientIdentifier: get(clientIdentifierStore) });

	configStore.ps(configRequest.data);

	const [, address] = url.pathname.match(/^\/(gallery|videos|wall|slideshow|shield)\/?$/) ?? [];
	const isView = address === 'gallery' || address === 'videos' || address === 'wall';
	const { openIn, hasVideos } = configRequest.data;
	// The slideshow if this screen has no videos at the moment
	const chosen = openIn === 'videos' && !hasVideos ? 'slideshow' : openIn;
	openView(address ? (isView ? address : 'slideshow') : chosen);
	// No photos are loaded until the quick settings have saved it
	if (address === 'shield' && !configRequest.data.defaultOnly) shieldPending.set(true);
};
