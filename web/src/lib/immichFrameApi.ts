/**
 * ImmichFrame.WebApi
 * 1.0
 * DO NOT MODIFY - This file has been generated using oazapfts.
 * See https://www.npmjs.com/package/oazapfts
 */
import * as Oazapfts from "@oazapfts/runtime";
import * as QS from "@oazapfts/runtime/query";
export const defaults: Oazapfts.Defaults<Oazapfts.CustomHeaders> = {
    headers: {},
    baseUrl: "/"
};
const oazapfts = Oazapfts.runtime(defaults);
export const servers = {};
export type AdminStatusDto = {
    state?: AdminUiState;
};
export type AdminSetupDto = {
    adminPassword?: string | null;
};
export type SettingsUpdateResultDto = {
    warnings?: string[] | null;
};
export type ProblemDetails = {
    "type"?: string | null;
    title?: string | null;
    status?: number | null;
    detail?: string | null;
    instance?: string | null;
    [key: string]: any;
};
export type GeneralSettings = {
    downloadImages?: boolean;
    language?: string | null;
    imageLocationFormat?: string | null;
    interval?: number;
    transitionDuration?: number;
    showClock?: boolean;
    clockFormat?: string | null;
    clockDateFormat?: string | null;
    showImageDesc?: boolean;
    showPeopleDesc?: boolean;
    showTagsDesc?: boolean;
    showAlbumName?: boolean;
    showImageLocation?: boolean;
    primaryColor?: string | null;
    secondaryColor?: string | null;
    style?: string | null;
    baseFontSize?: string | null;
    showWeatherDescription?: boolean;
    weatherIconUrl?: string | null;
    kenBurns?: boolean;
    imageFill?: boolean;
    playAudio?: boolean;
    layout?: string | null;
    renewImagesDuration?: number;
    webcalendars?: string[] | null;
    refreshAlbumPeopleInterval?: number;
    weatherApiKey?: string | null;
    unitSystem?: string | null;
    weatherLatLong?: string | null;
    webhook?: string | null;
    authenticationSecret?: string | null;
    adminPassword?: string | null;
};
export type ServerAccountSettings = {
    immichServerUrl?: string | null;
    apiKey?: string | null;
    apiKeyFile?: string | null;
    showMemories?: boolean;
    showOnThisDayMemories?: boolean;
    showBirthdayMemories?: boolean;
    showFavorites?: boolean;
    showArchived?: boolean;
    showVideos?: boolean;
    imagesFromDays?: number | null;
    imagesFromDate?: string | null;
    imagesUntilDate?: string | null;
    albums?: string[] | null;
    excludedAlbums?: string[] | null;
    people?: string[] | null;
    tags?: string[] | null;
    rating?: number | null;
};
export type ServerSettings = {
    General?: GeneralSettings;
    Accounts?: ServerAccountSettings[] | null;
};
export type AccountTestResultDto = {
    success?: boolean;
    message?: string | null;
    version?: string | null;
};
export type ExifResponseDto = {
    city?: string | null;
    state?: string | null;
    country?: string | null;
    dateTimeOriginal?: string | null;
    description?: string | null;
    exifImageWidth?: number | null;
    exifImageHeight?: number | null;
    orientation?: string | null;
    fileSizeInByte?: number | null;
    make?: string | null;
    model?: string | null;
    fNumber?: number | null;
    exposureTime?: string | null;
    focalLength?: number | null;
    iso?: number | null;
    rating?: number | null;
};
export type PersonResponseDto = {
    id: string;
    name: string;
    birthDate?: string | null;
};
export type TagResponseDto = {
    id: string;
    name: string;
    value: string;
};
export type AssetResponseDto = {
    id: string;
    "type": AssetTypeEnum;
    originalFileName: string;
    localDateTime: string;
    duration?: number | null;
    thumbhash?: string | null;
    exifInfo?: ExifResponseDto;
    people?: PersonResponseDto[] | null;
    tags?: TagResponseDto[] | null;
    immichServerUrl?: string | null;
};
export type AssetFaceResponseDto = {
    id: string;
    boundingBoxX1: number;
    boundingBoxX2: number;
    boundingBoxY1: number;
    boundingBoxY2: number;
    imageWidth: number;
    imageHeight: number;
    person?: PersonResponseDto;
};
export type AlbumResponseDto = {
    id: string;
    albumName: string;
};
export type ImageResponse = {
    randomImageBase64: string | null;
    thumbHashImageBase64: string | null;
    photoDate: string | null;
    imageLocation: string | null;
};
export type IAppointment = {
    startTime?: string;
    duration?: string;
    endTime?: string;
    summary?: string | null;
    description?: string | null;
    location?: string | null;
};
export type ClientSettingsDto = {
    photoTime?: number;
    fadeTime?: number;
    gridSpeed?: number;
    transition?: string;
    downloadImages?: boolean;
    renewImagesDuration?: number;
    showClock?: boolean;
    clockFormat?: string | null;
    clockDateFormat?: string | null;
    showImageDesc?: boolean;
    showPeopleDesc?: boolean;
    showTagsDesc?: boolean;
    showAlbumName?: boolean;
    showImageLocation?: boolean;
    imageLocationFormat?: string | null;
    primaryColor?: string | null;
    secondaryColor?: string | null;
    style?: string | null;
    baseFontSize?: string | null;
    showWeatherDescription?: boolean;
    weatherIconUrl?: string | null;
    kenBurns?: boolean;
    imageFill?: boolean;
    keepTop?: boolean; // Fill crops less at the top than at the bottom
    playAudio?: boolean;
    gridSize?: number;
    gridShape?: string;
    theme?: string;
    background?: string;
    borderSize?: number;
    accent?: string;
    keepAwake?: boolean;
    openIn?: 'slideshow' | 'gallery' | 'videos' | 'wall';
    gallerySize?: number;
    galleryNames?: boolean;
    wallSize?: number;
    zoomSet?: { layout?: number; gridSize?: number; wallSize?: number }; // how often each was set for all screens
    wallVideos?: boolean;
    wallMotion?: boolean; // it moves slowly by itself
    favoritesFlat?: boolean;
    folderOrder?: 'name' | 'newest' | 'oldest'; // how photos are sorted in folders, the same on all screens
    groupBySource?: boolean; // the first folders have a heading for each source, the same on all screens
    favoriteTypes?: string[]; // those in use, in their order
    favoriteDetails?: import('$lib/constants/favorites').FavoriteType[]; // the same ones, and how they look. Empty without the access token.
    favoriteTop?: string[]; // those that a click on the symbol goes through
    favoriteFilter?: string[]; // all screens show only these types, or everything if empty
    favoritesVersion?: number; // changes with the favorites, if there is a filter
    noFavorites?: boolean; // there is a filter, but no photo for it
    gridWideCells?: boolean;
    defaultOnly?: boolean; // this screen shows only the default source
    tokenMissing?: boolean; // the server has no access token, so anyone can see the photos
    defaultSource?: string; // changes with the source, or empty if none is chosen
    defaultVideoSource?: string; // the same for videos
    photoSources?: string; // changes with the sources that are on. Empty with the shield.
    videoSources?: string; // the same for videos
    hasVideos?: boolean; // there are some for this screen
    layout?: string | null;
    language?: string | null;
};
export type IWeather = {
    location?: string | null;
    temperature?: number;
    unit?: string | null;
    temperatureUnit?: string | null;
    description?: string | null;
    iconId?: string | null;
};
export function getAdminStatus(opts?: Oazapfts.RequestOpts) {
    return oazapfts.fetchJson<{
        status: 200;
        data: AdminStatusDto;
    }>("/api/Admin/Status", {
        ...opts
    });
}
export function setupAdmin(adminSetupDto?: AdminSetupDto, opts?: Oazapfts.RequestOpts) {
    return oazapfts.fetchJson<{
        status: 200;
        data: SettingsUpdateResultDto;
    } | {
        status: 400;
        data: ProblemDetails;
    } | {
        status: 409;
        data: ProblemDetails;
    }>("/api/Admin/Setup", oazapfts.json({
        ...opts,
        method: "POST",
        body: adminSetupDto
    }));
}
export function getAdminSettings(opts?: Oazapfts.RequestOpts) {
    return oazapfts.fetchJson<{
        status: 200;
        data: ServerSettings;
    } | {
        status: 401;
        data: string;
    }>("/api/Admin/Settings", {
        ...opts
    });
}
export function updateAdminSettings(serverSettings?: ServerSettings, opts?: Oazapfts.RequestOpts) {
    return oazapfts.fetchJson<{
        status: 200;
        data: SettingsUpdateResultDto;
    } | {
        status: 400;
        data: ProblemDetails;
    } | {
        status: 401;
        data: string;
    }>("/api/Admin/Settings", oazapfts.json({
        ...opts,
        method: "PUT",
        body: serverSettings
    }));
}
export function testAccount(serverAccountSettings?: ServerAccountSettings, opts?: Oazapfts.RequestOpts) {
    return oazapfts.fetchJson<{
        status: 200;
        data: AccountTestResultDto;
    } | {
        status: 401;
        data: string;
    }>("/api/Admin/Settings/TestAccount", oazapfts.json({
        ...opts,
        method: "POST",
        body: serverAccountSettings
    }));
}
export function getAssets({ clientIdentifier }: {
    clientIdentifier?: string;
} = {}, opts?: Oazapfts.RequestOpts) {
    return oazapfts.fetchJson<{
        status: 200;
        data: AssetResponseDto[];
    }>(`/api/Asset${QS.query(QS.explode({
        clientIdentifier
    }))}`, {
        ...opts
    });
}
export function getAssetInfo(id: string, { clientIdentifier }: {
    clientIdentifier?: string;
} = {}, opts?: Oazapfts.RequestOpts) {
    return oazapfts.fetchJson<{
        status: 200;
        data: AssetResponseDto;
    }>(`/api/Asset/${encodeURIComponent(id)}/AssetInfo${QS.query(QS.explode({
        clientIdentifier
    }))}`, {
        ...opts
    });
}
export function getAssetFaces(id: string, { clientIdentifier }: {
    clientIdentifier?: string;
} = {}, opts?: Oazapfts.RequestOpts) {
    return oazapfts.fetchJson<{
        status: 200;
        data: AssetFaceResponseDto[];
    }>(`/api/Asset/${encodeURIComponent(id)}/AssetFaces${QS.query(QS.explode({
        clientIdentifier
    }))}`, {
        ...opts
    });
}
export function getAlbumInfo(id: string, { clientIdentifier }: {
    clientIdentifier?: string;
} = {}, opts?: Oazapfts.RequestOpts) {
    return oazapfts.fetchJson<{
        status: 200;
        data: AlbumResponseDto[];
    }>(`/api/Asset/${encodeURIComponent(id)}/AlbumInfo${QS.query(QS.explode({
        clientIdentifier
    }))}`, {
        ...opts
    });
}
export function getImage(id: string, { clientIdentifier }: {
    clientIdentifier?: string;
} = {}, opts?: Oazapfts.RequestOpts) {
    return oazapfts.fetchBlob<{
        status: 200;
        data: Blob;
    }>(`/api/Asset/${encodeURIComponent(id)}/Image${QS.query(QS.explode({
        clientIdentifier
    }))}`, {
        ...opts
    });
}
export function getAsset(id: string, { clientIdentifier, assetType }: {
    clientIdentifier?: string;
    assetType?: AssetTypeEnum;
} = {}, opts?: Oazapfts.RequestOpts) {
    return oazapfts.fetchBlob<{
        status: 200;
        data: Blob;
    } | {
        status: 206;
        data: Blob;
    } | {
        status: 416;
        data: ProblemDetails;
    }>(`/api/Asset/${encodeURIComponent(id)}/Asset${QS.query(QS.explode({
        clientIdentifier,
        assetType
    }))}`, {
        ...opts
    });
}
export function getRandomImageAndInfo({ clientIdentifier }: {
    clientIdentifier?: string;
} = {}, opts?: Oazapfts.RequestOpts) {
    return oazapfts.fetchJson<{
        status: 200;
        data: ImageResponse;
    }>(`/api/Asset/RandomImageAndInfo${QS.query(QS.explode({
        clientIdentifier
    }))}`, {
        ...opts
    });
}
export function getAppointments({ clientIdentifier }: {
    clientIdentifier?: string;
} = {}, opts?: Oazapfts.RequestOpts) {
    return oazapfts.fetchJson<{
        status: 200;
        data: IAppointment[];
    }>(`/api/Calendar${QS.query(QS.explode({
        clientIdentifier
    }))}`, {
        ...opts
    });
}
export function getConfig({ clientIdentifier }: {
    clientIdentifier?: string;
} = {}, opts?: Oazapfts.RequestOpts) {
    return oazapfts.fetchJson<{
        status: 200;
        data: ClientSettingsDto;
    }>(`/api/Config${QS.query(QS.explode({
        clientIdentifier
    }))}`, {
        ...opts
    });
}
export function getVersion(opts?: Oazapfts.RequestOpts) {
    return oazapfts.fetchJson<{
        status: 200;
        data: string;
    }>("/api/Config/Version", {
        ...opts
    });
}
export function getWeather({ clientIdentifier }: {
    clientIdentifier?: string;
} = {}, opts?: Oazapfts.RequestOpts) {
    return oazapfts.fetchJson<{
        status: 200;
        data: IWeather;
    }>(`/api/Weather${QS.query(QS.explode({
        clientIdentifier
    }))}`, {
        ...opts
    });
}
export const AdminUiState = {
    Setup: "setup",
    Login: "login",
    Disabled: "disabled",
    File: "file"
} as const;
export type AdminUiState = (typeof AdminUiState)[keyof typeof AdminUiState];
export const AssetTypeEnum = {
    Image: "image",
    Video: "video",
    Audio: "audio",
    Other: "other"
} as const;
export type AssetTypeEnum = (typeof AssetTypeEnum)[keyof typeof AssetTypeEnum];
