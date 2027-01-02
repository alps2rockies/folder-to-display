import type { ClientSettingsDto } from '$lib/immichFrameApi';
import { keepZoom, withZoom, type ZoomSettings } from '$lib/stores/zoomLevels';
import { writable } from 'svelte/store';

function createConfigStore(settings: ClientSettingsDto) {
  const { subscribe, set } = writable(settings);
  let shared = settings; // as the server sent them

  /** Takes over the settings of the server. The layout and sizes may be others in this browser. */
  function ps(settings: ClientSettingsDto) {
    shared = settings;
    set(withZoom(settings));
  }

  /** Remembers another layout or size in this browser */
  function zoom(changes: ZoomSettings) {
    keepZoom(changes, shared);
    set(withZoom(shared));
  }

  return { subscribe, ps, zoom }
}

export const configStore = createConfigStore({});
