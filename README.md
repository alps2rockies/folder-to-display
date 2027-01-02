# Alpvio

<img src="web/static/icon-192.png" alt="" width="96" align="right">

Turn any screen with a web browser into a photo frame. Alpvio reads a folder of photos,
including its subfolders, and shows them as a slideshow on TVs, computers, tablets and phones. It
runs on your own server with Docker, needs no account or database, and never changes your photos unless you
[allow deleting](#delete-photos-and-videos).

It is originally based on the [ImmichFrame](https://github.com/immichFrame/ImmichFrame) slideshow, but doesn't require Immich and has been heavily modified with new features.

![A grid of photos of different animals](docs/grid.jpg)

**Contents:** [Features](#features) · [Install with Docker](#install-with-docker) ·
[First setup](#first-setup) · [Everyday use](#everyday-use) · [Admin page](#admin-page) · [Updating](#updating) ·
[Settings reference](#settings-reference) · [License and credits](#license-and-credits)

## Features

- **Five layouts:** one photo, two, three or four side by side, or a grid of up to about 288 frames with its own size, shape and speed.
- **Gallery:** browse, select, index, move and delete photos and folders, and rename folders.
- **Duplicates:** find photos that are exactly the same file, and delete the extra copies, many at once.
- **Picture Wall:** one endless wall of all photos, from 10 to 1500 pixels each, to drag in every direction.
- **Videos:** a page like the gallery, which plays them with sound and full screen.
- **Favorites:** mark photos, videos and folders with 10 categories that you can rename and give icons and colors of your own, and filter the slideshow by them.
- **Shield:** show only one photo source on a screen, at once.
- **Large view:** zoom, swipe, or play the photos of a folder.
- **Looks:** six transitions, Day, Night and Automatic mode, seven backgrounds and eleven accent colors.
- **The same settings on all screens,** in a menu on the slideshow or on the admin page. Each browser remembers how far you zoomed.
- **Phones and tablets:** touch gestures, full screen, and the screen can be kept on.
- **Image cache:** photos are resized once and then load quickly. You can limit its size.
- **Access control:** a token for the screens and a separate password for the admin page.
- **New photos appear by themselves,** and every photo is shown once before any repeats.

It shows JPEG, PNG, WebP and GIF files, and lists MP4, M4V, MOV and WebM [videos](#videos). HEIC and RAW are not supported.

## Install with Docker

The image is `ghcr.io/alps2rockies/alpvio:latest`, for 64-bit Intel and AMD computers. On others, such as a
Raspberry Pi, build it from this repository with `docker build -t alpvio .`

| Setting | What it is |
| --- | --- |
| Port `8080` | The web page inside the container. The examples make it available on port `8090` |
| `/sources/<name>` | A photo folder, mounted read-only (`:ro`). Add as many as you like |
| `/videos/<name>` | Optional. A folder of videos, mounted read-only (`:ro`). Add as many as you like |
| `/deleted` | Only if you deleted photos with an earlier version: [where those are](#deleted-with-an-earlier-version). New containers don't need it |
| `/config` | Settings and the image cache. Use a folder that stays when the container is replaced |
| `AUTH_TOKEN` | The [access token](#access-token) for the screens, letters and numbers only. `openssl rand -hex 16` makes a good one. Without it, anyone who can reach the server can see the photos |
| `ADMIN_PASSWORD` | The password for the [admin page](#admin-page). Without it, that page is off |
| `PUID`, `PGID` | The user and group the app runs as, `99` and `100` by default, which suits Unraid. They must be able to read your photos. On most other Linux computers, use the numbers that `id -u` and `id -g` show |

### docker run

Change the two paths, the token and the password:

```sh
docker run -d \
  --name alpvio \
  --restart unless-stopped \
  -p 8090:8080 \
  -v /path/to/photos:/sources/Photos:ro \
  -v /path/to/config:/config \
  -e AUTH_TOKEN=YOUR_TOKEN \
  -e ADMIN_PASSWORD=YOUR_PASSWORD \
  -e PUID=1000 \
  -e PGID=1000 \
  ghcr.io/alps2rockies/alpvio:latest
```

### Docker Compose

Save this as `compose.yaml` in a new folder, and change the photo path, the token and the password:

```yaml
services:
  alpvio:
    image: ghcr.io/alps2rockies/alpvio:latest
    container_name: alpvio
    restart: unless-stopped
    ports:
      - "8090:8080"
    volumes:
      - /path/to/photos:/sources/Photos:ro
      - ./config:/config
    environment:
      AUTH_TOKEN: "YOUR_TOKEN"
      ADMIN_PASSWORD: "YOUR_PASSWORD"
      PUID: "1000"
      PGID: "1000"
```

Then start it from that folder:

```sh
docker compose up -d
```

If your password contains a `$`, write it as `$$` in this file.

### Unraid

1. In the Unraid terminal, download the template:

   ```sh
   curl -fL -o /boot/config/plugins/dockerMan/templates-user/my-alpvio.xml https://raw.githubusercontent.com/alps2rockies/alpvio/main/my-alpvio.xml
   ```

2. Go to Docker tab > Add Container > Template: alpvio.
3. Set your Photos path, "Auth token" and "Admin password", then Apply.
4. For more folders, see [Photo and video folders](#photo-and-video-folders).

Settings and the image cache are kept in `/mnt/user/appdata/alpvio`.

### Photo and video folders

Every folder under `/sources` is a photo source, and every folder under `/videos` is a video source. The end of
the container path is its name on the admin page, such as Family for `/sources/Family`. Files directly in `/sources` or `/videos` are not shown.

- **Docker:** add a `-v` option or a line under `volumes` for each folder, such as
  `/mnt/user/family:/sources/Family:ro`. Put it in quotes if the name has spaces.
- **Unraid:** Docker tab > alpvio > Edit > "Add another Path, Port, Variable, Label or Device". Choose Path,
  enter the container path and the host path, set Access Mode to Read Only, then Apply.

Folders whose names start with a dot, such as `.Private`, are shown like any other. These always stay hidden:

- the app's own trash, `.alpvio-trash`
- folders that systems and other apps make for themselves, such as `.Trash-1000`, `.Recycle.Bin`, `.recycle`, `.thumbnails`, `.stfolder`, `.cache` and `.git`. The full list is `SYSTEM_FOLDERS` in `server.py`.
- folders that start with `@`, such as `@eaDir`
- files that start with a dot, such as the `._` files from Macs

**From an older version:** `/photos` is no longer read. Change that container path to `/sources/Photos`. Resized
copies are then made again once.

After a start, the pages open at once and the files are counted in the background. The container log (in Unraid, click the
alpvio icon > Logs) shows how far that is every 10 seconds, and ends with a line that starts with `READY`. The port in it is the one
inside the container. Later checks for new photos are not logged.

## First setup

### Access token

Open this address once on each screen, with your server's IP address and your token:

    http://<server-ip>:8090/?authsecret=YOUR_TOKEN

The browser remembers the token, so `http://<server-ip>:8090` is enough after that. While no token is set, each
screen shows a warning for 2 seconds when it opens. To revoke access, change the token and recreate the container.

This is plain HTTP. For access from outside your network, use a VPN or an HTTPS reverse proxy.

### Admin password

Open `http://<server-ip>:8090/admin` and sign in with your `ADMIN_PASSWORD`. Use a different one from the access token.

A browser stays signed in for a year unless you untick "Stay signed in on this browser". Anyone using it can open the
admin page, so sign out on shared screens. "Sign out all", or a new `ADMIN_PASSWORD`, ends every sign-in.

### Addresses

| Address | What it opens |
| --- | --- |
| `/` | What "Open the app in" on the admin page says: the slideshow, Photo Folders, Video Folders or the Picture Wall |
| `/slideshow`, `/gallery`, `/wall`, `/videos` | Always that page |
| `/shield` | The app with [the shield](#the-shield) on. It stays on for that screen until you turn it off |
| `/admin` | The [admin page](#admin-page) |
| `/duplicates` | The [duplicates](#find-duplicates) that were found. Only for browsers that are signed in at the admin page |
| `/?authsecret=YOUR_TOKEN&client=kitchen` | A screen with a fixed name. Use it for kiosks that clear their storage, so that they keep their shield. How far they were zoomed is lost then |

Each other browser counts as a screen of its own.

### Phones and tablets

- **Full screen** opens and closes with its button in the menu, and videos have their own. After you switch apps, you may have to
  press it again. iPhones don't offer it to web pages. Android shows its own bar for a moment when you swipe from the edge.
- **Keeping the screen on** works over HTTPS only, which needs a reverse proxy with a certificate that the device trusts.
  Otherwise, set the device itself to stay on. You can turn this off on the admin page. Computers and TVs ignore it.

Phones show the round buttons over photos and videos smaller, as large as the search button and the "i". The area to touch is as large as on a tablet.

**Install it on Android** to open it in full screen without the address bar and without pressing a button:

1. Open the slideshow over HTTPS in a normal Chrome tab, not an Incognito one. The icon left of the address has to say that the connection is
   secure, or Chrome only makes a shortcut.
2. Remove any older icon. In Chrome's menu, choose **Add to Home screen**, then **Install**. The admin page can't be installed.
3. If a strip stays at the top, open `chrome://flags/#web-app-short-edges-cutout-mode`, choose
   **Enabled** and **Relaunch**, then close and open the slideshow twice. This is an experimental setting of Chrome. On Android, the admin page has a button
   that copies the address.

The installed app always opens the normal address, and a shield that was on stays on.

### Delete photos and videos

The app can't change your files unless you set this up. It then moves what you delete to a hidden folder named
`.alpvio-trash` in the same source, and never empties that folder.

1. Give Read/Write access only to the sources you want to clean up. With Docker, leave out `:ro`. `PUID` needs
   permission to change the source and the folders in it.
2. On the admin page, turn on **Destructive mode**. Deleting works only in browsers that are signed in there.

**To delete:**

- **An open photo or video:** press Delete or the trash can at the top right. There is no question, and the next one of the folder follows.
  The picture crumples into a paper ball and flies into the trash can. Devices that can't draw that, or are too slow, show it shrink into the trash can.
- **With a right click or a finger,** on an open photo or video: right click anywhere on the picture, or hold a finger still on it for a moment. Choose **Delete photo** or **Delete video** in the list. See [the right-click menu](#the-right-click-menu).
  For the folder of a photo, there is **Delete folder** with a mouse. With a finger, hold **Delete photo** for 2 seconds: it fills with red, and letting go while it fills deletes nothing.
  Only the folder asks first. The entries are below the categories of [favorites](#favorites), or above them when the list opens above the mouse or your finger. You can also lift your finger first and then tap an entry.
- **In the slideshow and on the Picture Wall:** right click a photo or a video and choose **Delete photo** or **Delete video**. It always asks first, and there is nothing for
  whole folders there. Undo shows for 3 seconds after a photo.
- **In the gallery:** press the trash can at the top right of a photo, video or folder. With a mouse, it shows when you point at the
  tile, and on a touch screen while the "i" is on.
- **The folder of a photo:** hold the trash can for 2 seconds, on an open photo or in the gallery. It fills with red, and on touch
  screens a ring fills around your finger. Letting go between half a second and 2 seconds deletes nothing, and neither does moving your finger or adding a second one.
- **Several:** [select them](#select-several), then press Delete at the top right. At the top of the gallery, folders from different
  sources have to be deleted separately.

A question comes first for folders and selections. If a folder has files that the app doesn't show, it lists them, and
"Delete anyway" moves them too. Whole sources and folders of videos can't be deleted, and neither can photos that are links or behind a link.

**To put something back:**

- **Undo** shows at the bottom for 2 seconds on a large photo and 3 in the gallery, and stays while the mouse is on it.
- **Deleted media,** in the [filter menu](#filter-menu) and on the admin page, lists the last 50 with an Undelete button. Those that were deleted
  together are one entry. **Clear list** on the admin page empties only the list. The files stay in the trash folder, but you
  can then only move them back by hand.
- A file goes back to its old folder, which is made again if needed. It never replaces another file.

**How it works:**

- Files keep their folders, such as `/sources/Family/.alpvio-trash/2019/photo.jpg`. If a name is taken, it gets a number.
- The app never shows what is in there, but it still uses space on your disk. To free it, delete the files in `.alpvio-trash` yourself.
  Other programs that use the same folders, such as Immich or Plex, may find them, so exclude that folder there.
- A file is only renamed, so its size makes no difference. If a folder in the source is on a disk or mount of its own, its
  files are copied and compared before the originals are removed. If anything fails, the original stays. For many files, a line at the bottom
  shows how far it is, with a button to stop. It goes on if you close the page.
- A folder that is empty about 10 seconds after a delete is removed, and so are empty ones above it, but never the
  source. `Thumbs.db`, `desktop.ini`, `.DS_Store`, files starting with `._` and `@eaDir` folders are deleted with it. Anything else keeps the folder.

#### Deleted with an earlier version

Earlier versions copied deleted files to a folder of your choice, mounted as `/deleted`. They stay there. Keep that path in
the container for as long as you want to put them back with Undelete. After that, you can remove it. Nothing new goes there.

### Move and rename

In the gallery, photos, videos and folders can go to another folder, also of another source, and folders can get another name. It needs the
same setup as [deleting](#delete-photos-and-videos): Read/Write access, **Destructive mode** and a browser that is signed in at the admin page.

- **Move:** [select](#select-several) photos or folders, and press **Move** at the top right. Open the folder they should go to, or search for it, and press **Move here**.
  One level above a source, **All sources** lists those with Read/Write access. The last 4 destinations are at the top of the list. **New folder** makes one in the folder that is open. A question with the destination comes before anything moves.
- **Rename:** select one folder and press **Rename**. Names can't start with @, be one of the [system folders](#photo-and-video-folders) that stay hidden, or have characters that Windows can't show on a share.
- **Undo** shows at the bottom for 15 seconds, and stays while the mouse is on it.
- **Nothing is replaced.** If the name of a photo is taken, the moved one gets a number, such as `photo (2).jpg`. If a folder with the same name is there, the question
  offers to merge them. The merged folder keeps the category that it had there.
- **What goes along:** [favorites](#favorites), dates and resized copies. A folder moves with everything in it. With single photos go files of the same name, such as `photo.xmp`
  or `photo.jpg.json`. If several photos have that name, they only go when all of these do.
- **What can't move:** whole sources, and links. Photos and videos have to be moved separately, and only go to sources of their kind.
- **To another source,** files usually have to be copied, because Docker mounts each source separately. Each copy is compared with the original, and only then the original is
  removed for good, without going to `.alpvio-trash`. If anything fails, the original stays. A line at the bottom shows how far it is, with a button to stop. What has moved by then
  stays there, and Undo brings it back. If the container stops meanwhile, a folder can be split between both sources, and can't be undone anymore.
- **Quicker:** if your sources are in one folder, such as `/mnt/user/photos`, you can mount that to `/sources` instead of each one. Every folder in it is then a source, and files only have to be renamed.
- A folder that is empty about 20 seconds after moving is removed, in the same way as after deleting. Deleted media goes back to the folder it was in, under its old name.
- Other programs that use the same folders, such as Immich or Plex, may see a moved photo as a deleted and a new one, and lose its albums or edits.

### Find duplicates

Finds photos that are exactly the same file, whatever their names are, in all photo sources that are on. Resized or edited copies don't count, and neither do videos.

1. On the admin page, press **Find duplicates**. It goes on in the server if you close the page. The first search can take a while, because photos of the same size have to be read. Later ones only read what is new or has changed.
2. Press **Review duplicates**, which opens `/duplicates`. Deleting there needs the same setup as [deleting photos](#delete-photos-and-videos).
3. Tick groups: one by one, a range with Shift or by holding the last box, **Select this page** or **Select all**. Tap a photo to switch between Keep and Delete.
4. Press **Delete** and confirm. **Undo** puts everything back, and so does **Deleted media** later. There, the photos of each source are one entry, which can only be put back as a whole.

- It suggests keeping a [favorite](#favorites) first, then a copy in a read-only source, then the oldest file. Copies in read-only sources always stay.
- **Keep the copies in…** keeps those in the folder you choose, in all ticked groups, and deletes the others. Ticked groups without a copy there, or only with copies there, don't change.
- **At least one copy always stays.** Just before a copy is deleted, the server compares every byte with the one that stays. If that one has changed or is gone, the copy isn't deleted, and the page says so. After 10 such files in a row, it stops with that source.
- A favorite mark doesn't move to another copy. The question before deleting says how many favorites are among the photos.
- **Not duplicates** hides a group until there is another copy of that photo. This is saved in `not-duplicates.json` in the config folder.
- Hard links, and a folder that is in two sources, don't count as duplicates.

## Everyday use

With a mouse, buttons show when you come close to them. On a touch screen, tap to show them. In the grid and on the Picture Wall, tap the top edge, because a tap on a photo opens it.

### Modes

The buttons at the top right go to the [Picture Wall](#picture-wall), the slideshow, [Photo Folders](#gallery) and [Video Folders](#videos), always in
this order. The one of the current mode is filled. The videos only have one if there are [video folders](#photo-and-video-folders).

- **Phones and small windows** have a single button, which shows the current mode. Tap it for the next one, and quickly several times to skip some. Hold it for a list of all modes.
- **While the opening picture shows,** the same buttons are at the top, on every screen. The filled one opens by itself, which **Open the app in** on the admin page sets. Press another one to go there directly.
- **The shield below them** turns [the shield](#the-shield) on or off with one click, for that screen. It is red while it is off. The opening picture stays until you have left the buttons, or for 3 seconds after a tap. Without a Default photo source, it isn't there.
  Nothing opens while the mouse is on these buttons. It goes on 1 second after the mouse has left them, or after 10 seconds without movement.

### Slideshow

| To do this | Mouse or keyboard | Touch |
| --- | --- | --- |
| Next or previous photos | Arrow keys. Outside the grid, also click at the right or left edge, or two fingers on a touchpad | Swipe left or right (not in the grid) |
| Pause and go on | Space, Up or Down. Outside the grid, also click in the middle | Swipe up or down. In the grid, hold one finger still for half a second |
| Fewer or more photos | Scroll wheel, up for fewer, also with Ctrl. Pinch on a touchpad | Pinch, apart for fewer |
| Open a photo | Click it (not in single view) | Tap it in the grid. In the split views, press and hold it |
| Mark a photo as a [favorite](#favorites) or [delete it](#delete-photos-and-videos) | [Right click](#the-right-click-menu) it. The slideshow waits meanwhile, and the photo has an outline | Open it first |
| Open the [filter menu](#filter-menu) | Magnifying glass at the top left, or Alt | Magnifying glass |
| Open another [mode](#modes) or the quick settings | Buttons at the top right | The same |

- In the grid, a tap opens the photo. The buttons at the top show for 2 seconds after a tap along the top edge, a pinch, a hold, or closing a photo. While they show, a tap beside them opens the photo there.
- In the other layouts, tap once to show the symbols for back, pause and forward.
- A small pause symbol stays while the slideshow is paused. In the grid, click or tap it to go on, or hold a finger on the screen again.
- A long touch doesn't open the browser's own menu or select text, except in fields for text and on the admin page.
- Begin swipes away from the edge of the screen, where the swipes of the system begin.
- In the grid, forward changes all photos at once, and back returns up to 10 pages. A large grid with an empty cache can take a while to load.
- The scroll wheel and pinching go through single, split, triple and quad view, then the grid from large to small frames. A label shows what you get.
- The grid follows at once: photos glide and stay beside each other, around the mouse or your fingers. It always ends with whole frames, and the size is saved when you stop.
  A device that is too slow for this jumps to the new size. The other layouts fade into each other, because they start with other photos.

### Quick settings

The menu at the top right changes the layout, timing or grid, transition, background, accent color, border size, fill, Keep top (Fill cuts less off the top of photos), Ken Burns,
2-Up (photos in the grid can take two frames) and Day / Night mode. This is for all screens: at once on this one, and within about a minute on others. Only the layout, the grid size and the picture size of the Picture Wall are for this browser, see [Zoom](#zoom). The buttons at the top are Full screen (in browsers that allow it), Day / Night mode, and
Settings, which opens the admin page. In the gallery and on the Picture Wall, it only has what applies there. In the gallery, that includes [Order by date](#order-by-date) and [Group by source](#group-by-source).

![The quick settings menu over a grid of photos](docs/quick-settings.jpg)

It fades out after 3 seconds without activity, but stays while the mouse is on it, a list is open or an error shows. Going back onto it, or a tap, brings it back.
It needs the access token but not the admin password, so anyone with the token can change these settings for all screens.

### Zoom

Each browser remembers how far you zoomed, whether you pinch, scroll or use a slider:

| What | Starts with |
| --- | --- |
| Slideshow: the layout and the grid size | The ones for all screens |
| Picture Wall: the picture size | The one for all screens |
| Each folder in Photo Folders and Video Folders | The size of the folder above it, or `gallerySize` |
| Search results, one size for all searches | Tiles of up to 165 pixels |
| All photos of a folder, opened from a large photo, one size for all folders | Pictures of 60 pixels, or larger if they all fit |

- **Use on all screens** in the [quick settings](#quick-settings) gives all screens the layout and grid size, or the picture size of the Picture Wall, that you see now. Other open screens follow within about a minute, until someone zooms there. It needs no admin password.
- Clearing the data of the browser goes back to the start. Zooming into a single photo isn't remembered.

### Filter menu

The magnifying glass at the top left sets what shows. Only the shield is for this screen, and the rest is for all screens. A dot on it means that a filter is on where you are.

- **Search:** the box is ready to type in as soon as the menu opens. From the third character on, a list shows up to 7 names for each of Photo Folders, Video Folders, Photos and Videos, while what is on screen goes on. Without typing, the menu closes after 30 seconds.
  - **A photo or video** opens over what is on screen. Closing it goes back there, however far you went with the arrows or how often you searched again: the slideshow goes on, a photo comes back, and a video goes on at the same second.
  - **A folder** opens in the gallery at its real place, and Back goes up from there.
  - **Enter or "Show all results"** opens all of them in the gallery, and also finds names shorter than 3 characters. Its tiles begin at up to 165 pixels wide, and then keep the size that you choose there.
  - It looks through all photo and video sources that are on, wherever you start it. While "Show only" is on, it only finds what that shows.
  - Capitals and accents make no difference. With several words, all of them have to be in the name.
  - The name of a [favorite](#favorites) category in use, such as Travel, also finds everything marked with it.
  - With the shield on, it only looks in the default photo source and the default video source. Each heading shows up to 5,000, and a message says how many there are.
  - The arrows of an open photo go through the photos that were found, and those of a video through the videos. You can mark both together, but not delete them together.
- **The button left of the search box** is [the shield](#the-shield), which only shows the default source. It is red while it is off.
- **Show only** has a switch for each category of [favorites](#favorites) that something in the sources of this screen has. It is one choice for all screens, so what you turn on at a phone also shows on a TV within about a minute. It counts in the slideshow, on the Picture Wall and in the photo and video folders. **Everything Marked** (**Everything Marked in Folder** in the photo and video folders) turns on all categories at once. See [Filter by category](#filter-by-category).
- **Include videos** mixes the videos into the [Picture Wall](#picture-wall). It is for all screens. The switch is there on the wall, if there are [video folders](#photo-and-video-folders) to show.
- **Sources** opens a list with a switch for each photo and video source that is on at the [admin page](#admin-page). Like "Include videos" and "Show only", these are for all screens, without the admin password.
  - A source that is off leaves the slideshow, the Picture Wall, the folders, the search and "Show only": at once on this screen, and within about a minute on others. An open photo or video of it closes.
  - At least one photo source stays on. If the only one left on here is turned off at the admin page or removed from the container, the other photo sources show again.
  - With the shield on, or with nothing to choose from, the section isn't there. The shield shows the default source even if it is off here.
- **Deleted media** is there if there is something to [put back](#delete-photos-and-videos).

### The shield

It shows only the source marked as Default on the [admin page](#admin-page), on that screen, until you turn it off. All other photos leave the
screen at once, and back can't return to them. It works even if that source is turned off for the slideshow. If it has no photos, the
screen says so. Of the videos, only the Default video source shows. Without one, videos and their button are hidden.

| | Mouse or keyboard | Touch |
| --- | --- | --- |
| **Turn it on** | Double right click, the mouse's back button (not in the gallery), or Escape three times. In the gallery, Escape twice at the top of "Photo Folders" or "Video Folders" | Three quick taps with two fingers, anywhere. Or three with one finger in one place |
| **Turn it off** | Hold the button of the mouse wheel for 3 seconds, or Ctrl, Shift and the left button | Hold two fingers still for 3 seconds |

- The first two taps with two fingers also do what they always do, such as closing a large photo or going up a folder. Turning on the shield goes back to the top folder anyway. In the grid and on the wall, they open nothing. With one finger, the first tap opens a photo there, and the third one closes it.
- The button in the filter menu does both, and so does the one on the opening picture. A double click on the opening picture turns it on, and so does the address `/shield`.
- The first of two right clicks opens [the right-click menu](#the-right-click-menu) for a moment, and the second one closes it, and also an open photo or video.
- The presses must come within half a second of each other. A shield flashes when it turns on, and a ring fills while you turn it off.
- With only one photo source, counting those that are turned off, there is no shield. While none is marked as Default, the back button works as usual in the browser, and so does a right click where there is no photo, video or folder in the gallery.

### The right-click menu

With a mouse, a right click on a photo or video opens a list at the mouse: in the slideshow, on the Picture Wall, in the gallery, and anywhere on an open photo or video. In the gallery, folders have it too.
It has the categories of [favorites](#favorites), None, and what you may [delete](#delete-photos-and-videos).

- **Choose at once:** keep the right button down, move to an entry and let go. Letting go beside the list closes it.
- **Or click:** after a right click, the list stays open. Click an entry, or click beside it or press Escape to close it. After 30 seconds without input, it closes by itself. A right click on something else opens the list there.
- In the gallery, it is only for the tile that you clicked, also if others are selected.
- On a Mac, Control and a click does the same.

### Large view

| To do this | Mouse or keyboard | Touch |
| --- | --- | --- |
| Next or previous photo of the folder, or of the favorites | Arrows at the sides, arrow keys, scroll wheel, Space for next | Swipe. Drag and keep your finger down to pass several |
| Zoom, up to 8 times | Ctrl and scroll wheel, and without Ctrl once zoomed in, then drag | Pinch, or double tap a spot, then drag |
| See all photos of the folder | Symbol with the small squares at the top | The same |
| Back to all photos of the folder, for a photo that was chosen there | Click the photo | Tap the photo |
| Close | X, click, Escape, or four clicks of the wheel out with Ctrl | Tap beside the photo, or tap it for the buttons and press X. Tap with two fingers, or pinch together at normal size |
| Mark as a [favorite](#favorites) | Symbol at the top. Or [right click](#the-right-click-menu) anywhere | Symbol at the top. Or hold a finger still on the photo for half a second, then move to a category and let go, or lift it and tap one |
| Show the photo's folder and the one above it | "i" at the top, or I. They also show while you hold the right button | "i" at the bottom right |
| [Delete](#delete-photos-and-videos) | Trash can, or Delete. Or [right click](#the-right-click-menu) anywhere, and choose Delete photo or Delete folder | Trash can. Or hold a finger on the photo, and choose Delete photo. Hold that for 2 seconds for its folder |
| Film strip, once it is on | Move the mouse to the bottom, then scroll with the wheel and click a photo | Shows with the buttons. Swipe it and tap a photo |

- **Play,** in the middle, goes through the same photos and starts over at the end. Hold it for half a second to choose the transition (fade, slide,
  flip, scale or random) and the time (1, 2, 3 or 5 seconds). It starts with a fade and 2 seconds, and each browser remembers its choice. Zooming pauses it, and the button
  isn't there while zoomed in. A photo stays until the next one is ready.
- **Ken Burns,** the symbol beside the heart, slowly moves around each large photo and zooms a little, while playing and also while you look at it yourself. It is off at first, and each browser
  remembers it. It stops while you zoom, and doesn't show on a device that is set to reduce motion.
- **Film strip,** the symbol beside that of Ken Burns, shows small pictures of the photos that the arrows go through, along the bottom. The open photo has a frame. It is off at first, and each
  browser remembers it. The wheel over the strip only scrolls the strip. In a folder that isn't indexed yet, the pictures can take a moment the first time.
- **The whole folder:** the symbol with the small squares shrinks the photo into its place among all photos that the arrows go through, by file name. Click or tap one to open it. The scroll
  wheel zooms at the mouse, and on a touch screen you pinch. The slider at the bottom right does it too. Drag to move, or use the arrow keys or two fingers on a touchpad. The photo you came from has a frame,
  and the same symbol, X, Escape or Back returns to it. A right click closes both. Large folders open with pictures of 60 pixels at first, and can be zoomed out to 10. The next folder opens with the size that you chose. Like the photo, it closes after 30 seconds without input.
- **Back to the whole folder:** a click or tap on a photo that you chose there goes back to it, at the same size and place. That also works after you went on to other photos. X, Escape and Back close the photo instead,
  and so does a click or tap beside it.
- On a touch screen, a tap on any other photo shows or hides the buttons, and never closes it. While zoomed in, that goes for all photos.
- The names have no background. They are white over a dark spot of the picture and nearly black over a bright one, and follow a video or Ken Burns. The name of a video does the same.
- While zoomed in, the first two-finger tap goes back to normal size. Zooming loads your original file, so it can take a moment to get sharp.
- The slideshow waits meanwhile. Without input, the photo closes after 30 seconds, but not while it plays.

### Gallery

**Photo Folders** at the top right opens it, see [Modes](#modes). After 10 minutes without input, it goes back to the slideshow.

- **Order:** the top shows the first folders of all sources in one list. If two have the same name, each shows its source. Or [group them by source](#group-by-source). Folders come first, with the
  number of photos inside, then photos by file name or [by date](#order-by-date). Sources that are turned off, and files the app can't show, are left out.
- **Go up a folder:** the arrow or a name in the path at the top, Back, Backspace or Escape. On a touch screen, swipe left or right until the arrow is
  full, tap with two fingers, or pinch again at the smallest size. Escape and Back first close what is open.
- **Size:** pinch, Ctrl and scroll wheel, + and -, or the slider at the bottom right. Each browser remembers it for up to 1,000 folders, and one size for all search results. Other folders use the size of the one above.
  Favorites open at the size that was on screen before. Changing it there lasts until you leave them.
- **Names:** the "i" beside the slider, or I, for all screens. On touch screens, the symbols for favorites and the trash cans go with them.
- **Controls:** with a mouse, they hide 1.6 seconds after it stops, and the bar shows near the top. On a touch screen, the bar hides when you scroll down, and comes back when you scroll up or
  tap an empty spot. The slider and "i" show while you scroll. All of them stay while something is selected. The bar also stays while the
  tiles don't reach the bottom of the window.

#### Order by date

Tick **Order by date** in the quick settings of Photo Folders or Video Folders, and choose **Newest first** or **Oldest first**. It applies to all
screens, and anyone at a screen can change it. Other open screens follow within about a minute.

- Photos are sorted by the date they were taken. Those without one, and all videos, use the date of the file. Folders stay first, by name.
- It also goes for favorites, search results, the arrows and film strip of a large photo, and the view of its whole folder. If a list is too long to show completely, only what is listed is sorted.
- The first time, the server has to open each photo of the folder once. They stay sorted by name until "Reading dates…" ends. [Indexing](#index-folders) reads the dates before.
- The dates are kept in `dates.db` in the cache folder. Cleaning the cache leaves them there. A file that was changed is read again after an hour at most, when its folder is opened.

#### Group by source

Tick **Group by source** in the quick settings of Photo Folders or Video Folders, below Order by date. The top then has a heading for each source, with its folders
by name below it. Photos that are directly in a source come last, in one list. Like Order by date, it applies to all screens.
Nothing changes inside folders, in search results, in the list of everything marked in all folders, or if only one source is on.

#### Select several

Tick the box at the bottom right of a tile. On a touch screen, press and hold a tile first, then tap more. For many in a row,
tick the first, then hold Shift and click the last, or press and hold the last one. You can then delete, [move](#move-and-rename), mark or index them. Opening another folder clears the selection.

#### Index folders

The first visit to a folder is slower, because its small copies are made then. To make them before, in a browser that is signed in to the admin page,
select photos or folders, press **Index** at the top right, and choose:

- **Small copies** for the gallery, grids and Picture Wall, about 0.1 to 0.2 MB for each photo.
- **Small and large copies** also for the slideshow and large view, roughly 0.4 to 1 MB for each, depending on **Max image size**.

Folders include everything further inside. It goes on if you close the page, but not if the container restarts. Copies that are there are
skipped, so you can start again. It uses at most half of **Photos processed at once**, and stops when the cache is full.

### Picture Wall

The button with pictures of different shapes at the top right opens it, see [Modes](#modes). It shows every photo that the slideshow can play, in a mixed order that is new
each time, with the same sources, shield and filter. The wall has no end: after the last photo, it starts again on the other side. A few photos therefore repeat on the screen.

| To do this | Mouse or keyboard | Touch |
| --- | --- | --- |
| Move | Drag, arrow keys, or two fingers on a touchpad | Drag with one finger |
| Change the size, 10 to 1500 pixels | Scroll wheel, + and -, or the slider at the bottom right | Pinch, or the slider while the buttons show |
| Open a photo | Click it | Tap it, or press and hold it |
| Mark a photo or video as a [favorite](#favorites) or [delete it](#delete-photos-and-videos) | [Right click](#the-right-click-menu) it. The wall stands still meanwhile | Open it first |

- On a touch screen, the buttons show after a tap along the top edge, after moving the wall or changing its size, and after closing a photo.
- The size is that of the longer side of each frame. Each browser remembers it.
- The quick settings have the picture size, frame shape, border size, fill and Keep top. The last four are shared with the slideshow. Turn on Fill for a wall without empty space beside upright photos.
- Borders get thinner together with small pictures.
- The cursor hides after 2 seconds without movement, as in the slideshow, but not while a menu is open.
- The first time, the server makes a tiny copy of each photo, so places can stay empty for a while. [Indexing](#index-folders) makes them before. They take about 5 KB for each photo, in `wall.db` in the cache folder, and at most a tenth of **Max cache size**.
- **Videos** join in with **Include videos** in the [filter menu](#filter-menu), as still pictures with a play mark. Opening one plays it, and its arrows go through its folder. The shield and "Show only"
  apply to them too. The server makes their pictures after those of the photos, two at a time. They are at most 800 pixels large, so they look softer in the largest sizes.
- **Ken Burns** in the quick settings lets the wall drift slowly, with changing directions and a gentle zoom of up to 10%. It slows down to a crawl when you move the mouse, stops while you press, and gets faster again
  0.5 seconds after the last movement, for 4 seconds. An open menu keeps it slow. It waits while a photo or video is open. On a device that is too slow, it does without the zoom and then draws fewer frames. New pictures load all the time, so your disks may not go to sleep.
- New photos take empty or repeated places within a few minutes, without moving the others.

### Videos

If there are [video folders](#photo-and-video-folders), **Video Folders** at the top right, a clapperboard, opens them in a gallery of their own. It works like the one for photos, except that
folders can't be indexed or deleted as a whole. Each video shows its length. The slideshow never plays videos.

Play and pause is in the middle. At the bottom are the bar, the sound and full screen. At the top are the "i" for the file name, the symbol for favorites, the trash can and
close. The arrows at the sides go to the next or previous video of the folder. With a mouse, all of them show when you come close to any of them, and while the video is paused. On a
touch screen, a tap shows them.

**Volume:** with a mouse, the slider is beside the sound button. On a touch screen, tap the sound button to show the slider above it, and tap the button again to turn the sound off or on.
An iPhone doesn't let pages change the volume, so there the button only turns the sound off or on, and the buttons at its side set the volume. Some iPads may do the same.

With a mouse, **picture in picture** beside the "i" keeps the video in a small window above all others. That window ends when you
close the video. In a browser that doesn't offer this to pages, the button is hidden.

| Input | What it does |
| --- | --- |
| Scroll wheel, or two fingers on a touchpad | Down goes forward and up goes back, 2% of the video for each click, but at least 1 second and at most 30 |
| Click, Space | Pause and go on. A double click is full screen. On a touch screen, a tap shows the controls |
| Left, Right | 5 seconds back or forward |
| Up, Down | Volume |
| M | Sound off or on |
| I, or hold the right mouse button | Name of the file |
| [Right click](#the-right-click-menu), or hold a finger still on the video | Opens the list of [favorite](#favorites) categories, with Delete video. A finger can move to one and let go, or lift and then tap one |
| Page Up, Page Down | Previous or next video |
| Delete | [Delete the video](#delete-photos-and-videos) |
| Escape, Back | Close |

**Which files play** depends on what is inside, because they are sent as they are. H.264 plays nearly everywhere. HEVC (H.265), which iPhones often record, plays in Safari,
in Chrome on Mac and Android, and on Windows only with the right hardware. A video that this device can't play is grey with a crossed-out symbol. MKV and AVI files are not listed.

### Favorites

Each photo, video or folder can have one category. There are 10 of them, and all can be in use at once: **Favorite**, **Animals**, **Food & Drink**, **Jewelry**,
**Landscape**, **Party**, **Portraits**, **Travel**, **Transportation** and **Fashion**. Any screen with the access token can mark, and all screens share the marks.

**To make them your own,** press Edit beside one on the admin page. Choose a name, an icon and a color. The search finds 5,302 icons by English words, such as dog, snow or boat.
Marks stay with their category, so if Travel becomes Skiing, everything marked as Travel is marked as Skiing. The same window can clear its marks first, and has a button for the original look.
There you also choose which categories are in use, their order, and up to four **top categories** for clicking.

- **In the gallery,** press the symbol at the top left of a tile. Each press goes to the next top category, and after the last one to none.
  On something with another category, a press removes the mark.
- **On an open photo or video,** press the symbol at the top. It works in the same way.
- **All categories in a list:** hold the symbol for half a second, on an open photo or video. On a tile in the gallery, right click it, or hold the symbol with a finger. Choose a category, or None to
  remove the mark.
- **Without a second click:** hold the symbol, move to a category and let go. With a mouse, use [the right-click menu](#the-right-click-menu). On a touch screen, hold a finger still on an open photo or video. Letting go beside the list changes nothing.
- **The folder of a photo or video:** in the list of an open photo or video or of a tile, hold a category for 2 seconds, or rest on it while you still hold the button. It fills with its color, and then asks whether to mark the folder as
  that. Hold None, or the category that the folder already is, to remove its mark. Undo shows for 10 seconds. The folder gets one mark, which counts for everything in it,
  also in folders inside and for what you add later. The photos keep marks of their own, and their symbols don't change. Letting go early or moving your finger does nothing.
- **Several:** [select them](#select-several), then press the symbol at the top right and choose a category or None.
- **A whole source** can't be marked. Marks that an older version gave to one don't count anymore, but stay in `favorites.json`.
- **To see them,** turn on **Everything Marked in Folder** or single categories in the [filter menu](#filter-menu). In the photo and video folders, folders and photos then have sections of their own, and **... in All Folders** shows there too (**Marked in All Folders** with a single category in use):
  - Off: the folders and photos on the open page that are marked themselves, also inside of a marked folder. If nothing is, a button shows what is marked in all folders, or the whole folder until you leave it.
  - On: everything that is marked in all folders, in one list with up to 50,000 photos. What is inside of a marked folder isn't listed by itself, because that folder is. Each screen remembers this switch.

Files keep the categories that you turn off, but these don't show. A mark belongs to the name and folder of a file. Moving or renaming it outside of Alpvio
loses the mark, but deleting and putting it back keeps it.

Older versions had 13 categories. Architecture, Events and Macro are gone, unless one of them was in use or had marks. Then it stays, and one without marks is gone instead.
If more than 10 had marks, those with the fewest don't show anymore. Their marks stay in the files, and the admin page lists them.

Going back to an older version keeps the marks, but shows the original names and icons, and if more than 7 categories were in use, only the 4 from the start.

#### Filter by category

Turn on categories in the [filter menu](#filter-menu) for all screens. Others follow within about a minute. With all of them off, everything shows.

- **The menu** only lists categories that at least one photo has, or in the video folders, one video. On a Picture Wall with videos, both count. Photos inside of marked folders count, and with the shield on, only the default source does.
  One that is on without a match is hidden and filters nothing, until something gets that mark. The list is up to date each time you open the menu. The admin page always lists all categories in use.
- **The slideshow** plays the photos of these categories and those inside of folders marked with them, each once before any repeats, unless a grid has more frames. Changes show at once on that screen,
  and within a minute on others. If nothing matches, all photos play, or all of the default source with the shield on.
- **The photo and video folders** show only what is marked with these categories itself. The number on a folder counts everything in it. What loses its mark gets
  darker and stays until the folder is opened again. If nothing matches at all, everything shows. Deleting, marking or indexing a folder always means everything in it, and the first two questions say how much is hidden.
- The arrows in the large view go through what shows where the photo was opened. From the slideshow and the Picture Wall, that includes everything inside of marked folders.

## Admin page

![The admin page, with settings for photos, cache and favorites](docs/admin.png)

The settings are the same on all screens. Only [the shield](#the-shield) and [how far you zoomed](#zoom) are for each of them.
Layout, colors, transitions, timing and the order in folders are in the [quick settings](#quick-settings), which show what applies to the page you are on. The button at the top switches between Day, Night and Automatic mode.

**After an update from a version with settings for each screen,** all screens use the ones that were under "All screens". If a screen had its own, **Start from the settings of** offers
them once, and "Keep the current settings" closes that. The earlier settings stay in `devices.json`.

**To save,** press Save or Ctrl+S (Cmd+S on a Mac). On touch screens, Save is always at the bottom. Back to Media, Sign out and Sign out all save first too. If that fails,
the page stays open and says why. Do the same again to go on without saving.

**Back to Media** and the back button of the browser return to where you opened Settings: the same slideshow, or the same folder at the same place.
Full screen stays on, and the slideshow waits meanwhile. If you opened `/admin` directly or loaded it again, the app starts from its beginning.
Some changes start the slideshow over, such as another layout.

If you close or reload the page with unsaved changes, most browsers ask first. Open
screens pick up changes within a minute.

Also on this page:

- **Photo sources** and **Video sources:** which folders are shown. New ones start turned on, and at least one photo source has to stay on.
  Screens follow within about a minute. Those that are on can also be turned off in the [filter menu](#filter-menu), and then have "Off in the filter menu" beside them here.
- **Default:** the source that screens show while [the shield](#the-shield) is on.
- **Destructive mode:** allows [deleting](#delete-photos-and-videos), [moving and renaming](#move-and-rename).
- **Check for new photos:** videos too. "Rescan photos now" does it at once, and so does a start of the container.
  - **Every…:** 1 to 24 hours, or 2 to 7 days. The check waits until a screen is open, so your disks can sleep.
  - **Daily at…:** at this time each day, also if no screen is open. It is the time zone of the container. Unraid sets that by itself.
    With Docker Compose or `docker run`, set the variable `TZ`, for example to `Europe/Zurich`, or it is UTC. The admin page shows the server's clock.
  - A shorter time from an older version stays until you move the slider.
- **Find duplicates:** looks for [photos that are there more than once](#find-duplicates).
- **Max image size:** the longest edge of a resized copy. Larger is sharper but uses more space. Changing it clears the
  cache. Grids use copies of 400 or 800 pixels, and this size only for larger frames.
- **Photos processed at once:** more fills the cache faster, but uses more memory and processor.
- **Max cache size:** when the cache is full, the copies shown longest ago are deleted first.
- **Clean cache:** deletes all resized copies. They are made again when needed.
- **Pre-fill cache now:** makes the copies of all photos and the pictures of all videos before they are needed, so that nothing has to be made while you look.
  It looks for new photos first and skips copies that are there. It covers the sources that are on here, and the default ones.
  - It goes on if you close the page. If the container restarts, the next run continues where it ended.
  - It uses at most half of **Photos processed at once**, and stops when the cache is full, so it never pushes out other copies.
  - **Copies to make:** "Small and large" is also for the slideshow, roughly 0.4 to 1 MB for each photo. "Small only" is for folders and grids, 0.1 to 0.2 MB.
  - **Pre-fill schedule:** off, daily, or weekly on a day, at a time by the server's clock. If the server is off at that time, that run is skipped.
    While [folders are being indexed](#index-folders), it waits until that is done.
- **Categories in use:** which [favorites](#favorites) there are, their order, names, icons and colors, and up to four marked **Top**, which a click goes through.

While a screen waits for new copies, "Caching files" flashes there. This is
normal the first time photos are shown.

## Updating

Your settings, screens and cache are in `/config`, so they are kept.

**Unraid:** Docker tab > Check for Updates, then "apply update" beside alpvio. Do not
download the template again: Unraid keeps your photo path, token and password in its own copy.

**Docker Compose,** from the folder with `compose.yaml`:

```sh
docker compose pull
docker compose up -d
```

**docker run:** download the new image and remove the old container, then use your `docker run` command
again:

```sh
docker pull ghcr.io/alps2rockies/alpvio:latest
docker rm -f alpvio
```

**The beta** gets new features first. Change the image to `ghcr.io/alps2rockies/alpvio:beta`, on Unraid at Docker tab > alpvio >
Edit > Repository, then Apply. To go back, change the end to `:latest`. Both use the same settings.

**From Folder to Display or FolderFrame on Unraid,** `migrate-to-alpvio.sh` in this repository copies the settings and the template to the new name. It doesn't change the old files.

## Settings reference

The quick settings and the admin page are the easiest way to change settings. They are stored in `/config`:

| File | Contents |
| --- | --- |
| `config.json` | The shared settings, listed below. Restart the container after editing it by hand |
| `devices.json` | The screens, with their shield, and settings of their own from older versions |
| `sessions.json` | Admin sign-ins, stored as hashes and not as passwords |
| `deleted.json`, `deleted-together/` | The list of deleted media that can be put back |
| `favorites.json` | The marked photos and folders |
| `favorite-videos.json` | The marked videos and their folders |
| `cache/` | Resized copies of photos, and pictures of videos. It is safe to delete them |

### Layout and timing

| Setting | Default | Values |
| --- | --- | --- |
| `layout` | `splitview` | `single` shows one photo. `splitview` shows two side by side, whatever their shape. `tripleview` shows three portrait photos and `quadview` four, of which a landscape photo takes the place of two. `grid` shows many at once |
| `photoTime` | `20` | How long photos stay, 1 to 3600 seconds. Not used in the grid |
| `fadeTime` | `1` | Length of the transition, 0 to 5 seconds, but at most 70% of `photoTime`. Not used in the grid |
| `transition` | `fade` | `fade`, `crossfade`, `slide`, `flip`, `scale` or `random`. See [Transitions](#transitions) |
| `kenBurns` | `true` | Ken Burns: each photo moves slowly and zooms while it is shown. Zoom is 25% and pan 12.5%, and in grids with a `gridSize` from 11 to 16, 31% and 19% of the frame. In larger grids photos stay still, because moving more at once is too much for many devices. It replaces `imageZoom` and `imagePan`, and is on if either of them was |
| `imageFill` | `false` | Fill: `true` crops photos to fill their space |
| `keepTop` | `true` | Keep top: with Fill, a fifth of what is cut off a photo's height is at the top and the rest at the bottom, so that fewer heads are cut off. With `false` it is half and half. It is for the slideshow and the Picture Wall |

### Grid

| Setting | Default | Values |
| --- | --- | --- |
| `gridSize` | `5` | 1 to 22, the number of square frames along the longer side of the screen. A larger number gives more and smaller photos, up to about 288 frames |
| `gridSpeed` | `4` | How many photos change every 10 seconds, 1 to 500 |
| `gridShape` | `4:3` | The shape of the frames, from tall to wide: `9:16`, `2:3`, `3:4`, `4:5`, `1:1`, `5:4`, `4:3`, `3:2` or `16:9`. It doesn't affect which photos are shown |
| `gridWideCells` | `true` | 2-Up: lets a wide photo take two tall frames side by side, and a tall photo take two wide frames, one above the other. In square frames, or with `false`, every photo takes one |

- The numbers of frames across and down follow the window, also when a device is rotated.
- Photos repeat if there are too few to fill the grid. Captions are off in the grid.
- Photos change one at a time, evenly spaced. The transition takes 3 seconds at a speed of 1, and gets
  gradually shorter, to 0.5 seconds at 500.
- No frame changes more than 3 times a second, because flashing can be harmful. A grid of 16 photos or
  fewer therefore has a lower speed limit. A slow server, network or screen also shows fewer.

### Gallery settings

| Setting | Default | Values |
| --- | --- | --- |
| `openIn` | `slideshow` | `slideshow`, `gallery`, `videos` or `wall`: what the app opens in at its normal address. `gallery` is Photo Folders and `videos` is Video Folders, or the slideshow on a screen that has no videos to show |
| `gallerySize` | `8` | 2 to 24, the number of photos along the longer side of the screen, at "Photo Folders" and in folders without a size of their own. Small screens show fewer: phones at most 5 along their shorter side, others as many as are at least 98 pixels wide |
| `wallSize` | `160` | 10 to 1500, the longer side of a picture on the [Picture Wall](#picture-wall) in pixels |
| `galleryNames` | `true` | Shows the names of folders and photos in the gallery |
| `wallVideos` | `false` | Mixes the videos into the Picture Wall |
| `wallMotion` | `false` | Ken Burns: the Picture Wall moves slowly by itself |
| `favoritesFlat` | `false` | With a filter, the photo and video folders list [what is marked in all folders](#favorites) |
| `folderOrder` | `name` | `name`, `newest` or `oldest`: the [order of photos and videos](#order-by-date) in folders, for all screens |
| `groupBySource` | `false` | Shows a [heading for each source](#group-by-source) at the top of the photo and video folders, for all screens |
| `favoriteTypes` | `["favorite", "jewelry", "landscape", "transportation"]` | The one to ten [categories](#favorites) in use, by their original names, also `animals`, `food`, `party`, `portraits`, `travel` and `shoes` (Fashion) |
| `favoriteOrder` | `[]` | The order of the categories, or the one above if empty. Those that are missing come last |
| `favoriteTop` | `[]` | Up to four that a click on the symbol goes through, or the first four in use if empty |
| `favoriteLooks` | `{}` | The names, icons and colors that were changed |
| `favoriteKept` | | Which 10 categories there are. The app chooses them once |
| `favoriteFilter` | `[]` | The categories that all screens [show only](#filter-by-category), or everything if empty |

### Transitions

- `fade` fades the old photos out before the new ones fade in. In the grid, the new photo fades in over
  the old one.
- `crossfade` blends the old and new photos. In the grid it is the same as `fade`.
- `slide` comes from a random side each time, and `flip` turns in a random direction.
- `scale` grows a little while fading in.
- `random` picks one of the others for each change.

### Colors

| Setting | Default | Values |
| --- | --- | --- |
| `theme` | `night` | `night` (dark), `day` (light) or `auto`, which follows the light or dark setting of each device |
| `background` | `blur` | What shows around photos: `blur`, `black`, `offblack`, `darkgrey`, `grey`, `lightgrey` or `white`. `blur` is a blurred copy of the photo; in the grid it is plain black, or off-white in `day`, and in the gallery black |
| `borderSize` | `2` | Space between photos shown together, 0 to 40 pixels, in the color of the background. With `blur` it is black, or off-white in `day` |
| `accent` | `contrast` | The color of captions, the menu button and the controls: `blue`, `teal`, `green`, `yellow`, `orange`, `red`, `pink`, `purple`, `lightgrey`, `darkgrey` or `contrast`, which is black in `day` and white in `night`. Colors get lighter or darker as far as needed to stay readable |

### Phones and tablets settings

| Setting | Default | Values |
| --- | --- | --- |
| `keepAwake` | `true` | Keeps the screen on, over HTTPS only |

### Photos and cache settings

| Setting | Default | Values |
| --- | --- | --- |
| `rescanMode` | `every` | When new photos are looked for: `every` uses `rescanSeconds`, and `daily` uses `rescanAt` |
| `rescanSeconds` | `3600` | How often, 10 to 604800 seconds |
| `rescanAt` | `03:00` | The time of day, from `00:00` to `23:59`, in the time zone of the container |
| `prefillMode` | `off` | When the cache is filled by itself: `off`, `daily` or `weekly` |
| `prefillDay` | `sunday` | The day for `weekly`, `monday` to `sunday` |
| `prefillAt` | `04:00` | The time of day for both, in the time zone of the container |
| `prefillCopies` | `large` | `large` makes small and large copies, and `small` only those for folders and grids |
| `maxImageSize` | `2560` | Longest edge of a resized copy, 256 to 7680 pixels |
| `photosProcessed` | `4` | Photos processed at once, 4 to 10 |
| `sourcesOff` | `[]` | Names of the photo sources that are turned off, for example `["Travel Photos"]` |
| `defaultSource` | empty | Name of the source that screens show while their shield is on |
| `videoSourcesOff` | `[]` | Names of the video sources that are turned off |
| `defaultVideoSource` | empty | Name of the video source that screens show while their shield is on |
| `sourcesHidden`, `videoSourcesHidden` | `[]` | Names of the sources that are turned off in the [filter menu](#filter-menu) |
| `destructive` | `false` | Whether photos and videos can be [deleted](#delete-photos-and-videos) in the large view and the gallery |
| `cacheLimit` | `0` | Maximum cache size in GB, 0 to 1000. `0` means no limit |

If you change `maxImageSize` here instead of on the admin page, the copies in the old size stay in the
cache until you clean it.

### Captions

These are not on the admin page. Change them in `config.json`.

| Setting | Default | Values |
| --- | --- | --- |
| `showAlbumName` | `false` | The name of the folder the photo is in |
| `style` | `none` | What is behind the captions: `none`, `solid`, `transition` or `blur` |
| `baseFontSize` | `null` | For example `20px`. `null` uses the normal size |

### Settings from older versions

They are converted once to the closest match or ignored, and no longer used after that:

- `photosAtOnce`, `interval`, `transitionDuration`, `gridChangeCount` and `gridInterval` became
  `photoTime`, `fadeTime` and `gridSpeed`.
- `gridColumns` and `gridRows` became `gridSize` and `gridShape`.
- `accentColor` became `accent`, with the closest of its colors.
- `showProgressBar`, `showPhotoDate` and `photoDateFormat` are ignored, because the progress bar and the
  photo date were removed. `language` only set the language of that date.
- The `MAX_SIZE` and `RESCAN` container variables became `maxImageSize` and `rescanSeconds`. You can
  remove the variables from the container after its first start with this version.

## License and credits

Derived from [ImmichFrame](https://github.com/immichFrame/ImmichFrame) and modified since December 2026.
Developed with [Claude](https://claude.com/claude-code), Anthropic's AI model, as a contributor. Licensed
GPL-3.0, see [LICENSE.txt](LICENSE.txt).

The icons for favorites in `icons.json.gz` are from [Material Design Icons](https://pictogrammers.com/library/mdi/) by Pictogrammers, under the
[Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0), except for the two drawn for this app.

The animals in the screenshots were photographed at
[Smithsonian's National Zoo and Conservation Biology Institute](https://www.si.edu/openaccess) (CC0).
