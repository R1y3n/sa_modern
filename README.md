# sa_modern

*Grand Theft Auto: San Andreas* 1.0 for PC, from its decompiled source, as a modern game: Windows (32-bit and 64-bit),
Linux (i386, x86-64, aarch64) and macOS (Apple Silicon and Intel), with PC's own code and visuals, the fixes of PC's
own bugs, and OpenGL and Vulkan renderers beside PC's Direct3D 9 (Metal on macOS).

This repository doesn't contain the game: you need your own copy (1.0 for PC) to play what it builds.

The source comes from [gtasa-windows-matching](https://github.com/Almamu/gtasa-windows-matching), the byte-matching
decompilation of the 1.0 compact executable, which is this repository's upstream. Here the code is no longer held to
the original's bytes: every build has the fixes and the ports' changes (there's no `GTA_FIXES` or `GTA_PORT` switch any
more), and nothing of the matching build (`asm/`, `link/`, the 2002 toolchain's build, the matching gates) is kept.
**Matching work goes to gtasa-windows-matching**, not here ([Contributing](#contributing)).

## This fork: Opus audio asset-size reduction

This fork adds an optional **smaller on-disk audio format** (Opus) for GTA SA PC assets, with minimal runtime risk (decoded to the original PCM format on load / during stream decode; original formats still load as fallback).

**What changed**
- **SFX** (`audio/SFX/*.pak` + `audio/CONFIG/BankLkup.dat`): banks stored as Opus-compressed SFX (`SFXO` v1). On load, each sound is decoded back to 16-bit mono PCM into the normal bank slot, so the rest of the audio path is unchanged. (`src/Game/Audio/AEPCBankLoader.cpp`)
- **Streams** (`audio/streams/*` + `audio/CONFIG/TrakLkup.dat`): tracks re-encoded as Ogg Opus (kept in the encrypted GTA stream container). The stream decoder falls back to Ogg Opus when Vorbis open fails, while still supporting original Vorbis streams. (`src/Game/Audio/AEVorbisDecoder.h/.cpp`)
- **Build**: Linux CMake links `libopus` when available (`GTASA_HAVE_OPUS`).
- **Conversion scripts**: `othertools/sfx_to_opus.py` and `othertools/streams_to_opus.py` (convert original assets; make backups first).

**Results (original SA PC audio assets)**
- SFX: **2.2G -> 291M** (~87% smaller)
- Streams: **1.2G -> 561M** (~53% smaller, 64 kbps Opus)
- Total audio (SFX+streams): **~3.4G -> ~0.85G**

Streams shrink less than SFX because they were already compressed (Vorbis) and are many hours of stereo radio/ambience/cutscene audio (size is mostly bitrate × duration; going much below ~48–64 kbps Opus noticeably hurts quality).

## Getting started

```sh
git clone https://github.com/Almamu/sa_modern
cd sa_modern
```

On Windows, clone with `git clone -c core.longpaths=true ...`: some of `docs/journal`'s file names are long.

Nothing needs an SDK of the original's time: RenderWare 3.6's public headers are sa_modern's own
(`src/RenderWare/include`, [docs/renderware-headers.md](docs/renderware-headers.md)), and zlib, libpng, libjpeg,
libogg, libvorbis and the Khronos and Vulkan headers are their releases' files, committed in `thirdparty/`
([docs/third-party.md](docs/third-party.md)). The Windows exes take D3DX9, OpenAL Soft, FFmpeg and SDL2 as prebuilt
libraries from their publishers (`tools/windows_libs.py` downloads them into `build/windows-libs/` and checks each
against its sha256); the Linux and macOS ports, the system's or Homebrew's packages. No game files.

## Building

| Platform | Build | Output |
|---|---|---|
| Windows x86 | `python tools/windows.py --arch x86` (Visual Studio 2019 or later, its C++ workload and a Windows 10/11 SDK), or `ide/vs2025/gtasa.sln`'s Normal Win32 in Visual Studio | `build/windows-x86/gta_sa.exe` |
| Windows x64 | `python tools/windows.py --arch x64`, or `ide/vs2025/gtasa.sln`'s Normal x64 | `build/windows-x64/gta_sa.exe` |
| Linux i386, x86-64 | CMake: [Linux port](#linux-port) | `build/linux/gta_sa` |
| macOS | CMake with Homebrew's libraries: [docs/macos-port.md](docs/macos-port.md#building) | `build/macos/gtasa-pc.app` |

**Windows, from the command line.** `tools/windows.py` builds what the releases ship: ide/vs2025's units compiled by
Visual Studio's MSVC with the Windows SDK and linked into an exe with three renderers chosen at every start (Direct3D
9, OpenGL and Vulkan), its PDB and symbols file, and the DLLs it loads next to it (D3DX9_43, OpenAL Soft's OpenAL32,
FFmpeg's and SDL2). It finds Visual Studio by itself (or run it from a Developer Command Prompt), and fetches
`build/windows-libs/` first. Vulkan's shaders want the Vulkan SDK's glslc, or a SPIR-V table made on another host
(`tools/vkspirv.py --out FILE`, then `GTASA_VULKAN_SPIRV_TABLE=FILE`); without either the exe has D3D9 and OpenGL.
[ide/README.md](ide/README.md) has the details. Both ways embed `src/Game/win/gta_sa.manifest`: the game's ANSI code
page is UTF-8 (Windows 10 1903 and later), so a user name, documents, install or user track folder named in any
script works, where PC's system code page turned letters outside it into '?'.

**Windows, in Visual Studio.** Run `python tools/windows_libs.py` once, then open `ide/vs2025/gtasa.sln` (Visual
Studio 2019 to 2026), configuration Normal, Win32 or x64: the game built by Visual Studio's own compiler with the same
libraries, D3D9 only ([ide/README.md](ide/README.md)).

**Windows: pads.** The Windows exes read pads through SDL2's game controllers, as the Linux and macOS ports do
(#5638): any pad SDL knows (Xbox through XInput, DualShock 4, DualSense, Switch Pro and the thousands in SDL's
database, or a `gamecontrollerdb.txt` in the user folder) in the PlayStation 2 layout PC's controls are written for,
each trigger a button of its own, the right stick, Start opening the pause menu, plugged in or out while the game runs,
up to two, and the shake on the pad's motors (Controller Setup's Vibration row, on by default). The window, keyboard
and mouse are PC's. Without `SDL2.dll` next to the
exe the game reads PC's DirectInput pads as before.

**Windows: the user files.** Saves, `sa.ini` (the settings, below), `stats.html`, the gallery and `User Tracks/` go in
"Documents\GTA San Andreas User Files", as PC's. When that can't be made or written (no documents folder, a stale or too long one,
Controlled folder access), they go in `%LOCALAPPDATA%\GTA San Andreas User Files`, then in the game's `data` folder if
it can be written; PC used `data` at once, which a game in Program Files can't write without administrator rights. If
none can be written, the game says so in a message box at start.

**The settings: `sa.ini`.** Every setting is kept in one text file, `sa.ini`, in the user folder on every platform
(Windows: "Documents\GTA San Andreas User Files"; Linux: `~/.local/share/gtasa-pc`; macOS: `~/Library/Application
Support/gtasa-pc`): the menu's settings (brightness, volumes, radio, resolution...), the controls, one line an action
(`PED_FIREWEAPON=Key:LCtrl, Mouse:Left, Pad:RB`), and the builds' own (the renderer, the frame limit, Vertical Sync,
FXAA, Skip Intro (on by default), Discord Presence...). It can be edited with any text editor while the game isn't running; a value the
game can't read is replaced by its default (the game says so on its output), and comments and keys it doesn't know are
kept. [docs/settings.md](docs/settings.md) lists every key. The first start without a `sa.ini` makes it from PC's
`gta_sa.set` and the settings the earlier builds kept in the registry (Windows) or `settings.ini` (Linux, macOS); those
are left where they are and no longer read, so deleting `sa.ini` brings the old settings back at the next start, and
deleting all three starts from the defaults.

**Windows: troubleshooting.** A renderer that stops the game while it starts (a crash in its driver) is noticed at
the next start: a message says so, and that start opens with Direct3D 9, so the device selection appears with Direct3D
9 chosen and the crash noted under the lists; OK starts the game, and another renderer can still be chosen there.
`set GTASA_RENDERER=d3d9` (or `opengl`, `vulkan`) before starting picks the renderer for that start in the place of
the saved one. If Direct3D 9 is what stops, or the dialog still never appears, forget the saved renderer: open
`sa.ini` in the user folder with Notepad, while the game isn't running, and empty the `Renderer=` and
`RendererStarting=` lines (the game then starts with Direct3D 9).

**The device selection's "Don't ask again"** (Windows and Linux) starts the game with the saved display, resolution
and renderer, without the window. Hold Shift (or a pad's Back/Select) while the game starts to see the window again
(on Linux, Shift works on X11 and XWayland; on SDL's Wayland driver, the pad's Back), or set Options > Display Setup
> Screen > Start-up Window back to Show. The window comes back by itself after a crash, or when the saved display,
resolution or renderer can't be used.

**Windows: if the game crashes**, it writes `crash-<date>-<time>.txt` and a small minidump, `crash-<date>-<time>.dmp`,
in the user folder (`Documents\GTA San Andreas User Files`, or where the paragraph above says). Open a [Crash
report](https://github.com/Almamu/sa_modern/issues/new?template=crash_report.md) issue and attach both, with what you
were doing. The `.txt` has the exe, the exception and where it happened, each thread's backtrace (named from
`gta_sa.pdb` when it's next to the exe, else from `gta_sa.symbols.txt`) and the game's state; nothing personal (your
profile folder is written `%USERPROFILE%`, and no save is read). The `.dmp` holds the threads' stacks and the list of
loaded modules, for a debugger. The next start says where the report is, once, with a button that opens the folder.
`set GTASA_PORT_CRASH_TEST=main` (or `worker`) before starting crashes the game on purpose once it plays, to check
that a report is written.

`tools/playtest.py` plays a Windows build under wine with scripted keys, and
`port/linux/tools/side-by-side.py` plays scenes and saves through the scene hook (`port/linux/tools/scene-hook.patch`)
on the Windows exes and the Linux port.

## Linux port

`port/linux/` builds the PC game as a native Linux program, `gta_sa`, with CMake: the same `src/`, PC's code and PC's
visuals, with Android's GL ES 2 renderer (RWMBR) and an OpenAL sound device in place of Direct3D 9 and DirectSound,
and SDL2 for the window, keys, mouse and pads. i386 is the main target; x86-64 and aarch64 build too. CI builds them on every pull request
(`.github/workflows/linux-port.yml`, through `verify.yml`).

**What you need:** your own copy of the game (1.0, the Windows install's folder: `models/gta3.img`, `data/gta.dat`,
`audio/`, `movies/` ...). Nothing of the game is downloaded or committed. To build: clang with multilib, CMake,
pkg-config, and SDL2, GL ES 2 through EGL (Mesa, or your GPU's 32-bit driver), OpenAL Soft, libvorbis and FFmpeg,
all 32-bit for i386.

**Build**, in the nix shell (it fetches the 32-bit toolchain and libraries; `--arg x64 true` and
`-DGTASA_PORT_ARCH=x86_64` for x86-64):

```sh
nix-shell nix/linux-port-shell.nix --run 'cmake -S port/linux -B build/linux && cmake --build build/linux'
```

or with your distribution's packages, for example on Debian or Ubuntu (Fedora's and Arch's are in
[docs/linux-port.md#dependencies](docs/linux-port.md#dependencies)):

```sh
sudo dpkg --add-architecture i386 && sudo apt update
sudo apt install gcc-multilib g++-multilib clang cmake pkg-config libsdl2-dev:i386 libgles-dev:i386 libegl-dev:i386 \
  libgl1-mesa-dri:i386 libopenal-dev:i386 libvorbis-dev:i386 libogg-dev:i386 libavcodec-dev:i386 libavformat-dev:i386 \
  libswscale-dev:i386
sudo apt install libvulkan-dev:i386 mesa-vulkan-drivers:i386   # the Vulkan renderer (optional)
export CC=clang CXX=clang++ PKG_CONFIG_LIBDIR=/usr/lib/i386-linux-gnu/pkgconfig:/usr/share/pkgconfig
cmake -S port/linux -B build/linux && cmake --build build/linux
```

For x86-64, the same packages without `:i386` (and `g++` for the multilib compilers), no `PKG_CONFIG_LIBDIR`, and
`-DGTASA_PORT_ARCH=x86_64`; CI builds both ways from a clean Ubuntu 24.04.

clang is the port's compiler (gcc refuses some of the game's templates). The configure step says which window layer,
renderer, audio, user tracks and movies it found; without one it falls back to a null one (`-DGTASA_PORT_WINDOW=headless`
builds with no window at all, for tests).

**Run:** `build/linux/gta_sa --data <the game's folder>` (or `GTASA_DATA=<folder>`, or start it in that folder; the
folder is remembered). Saves, `sa.ini` (the settings, below), `User Tracks/` and the gallery go
in `$XDG_DATA_HOME/gtasa-pc`, by default `~/.local/share/gtasa-pc` (`GTASA_USER_DIR` to choose another), the Linux
counterpart of "GTA San Andreas User Files"; PC's saves load as they are. File names are found without case, as on
Windows.

- The video modes are PC's list, each a full-screen window at the desktop's resolution with the game scaled to it;
  `GTASA_PORT_WINDOWED=1` gives a window of the mode's size instead (PC has no windowed mode).
- The menu's frame limiter (Display Setup, Advanced) picks a limit: 25, 30, 60, 90, 120, 140 or 300 fps, or off
  (uncapped), with every frame evenly spaced. PC's own limiter alternated short and long frames, which made the camera
  and positional sound jitter (#4933, #4939; see the wiki's
  [Fixes](https://github.com/Almamu/sa_modern/wiki/Fixes) page).
- The menu's Vertical Sync (Display Setup, Advanced; on by default) waits for the display's refresh, so the picture
  never tears; off, frames are shown as soon as they're drawn, for the least input latency, and may tear. It applies
  at once, and is kept in `sa.ini` as `VerticalSync`.
- The menu's **Smooth Gradients** (Display Setup, Advanced; on by default; off is PC's own picture): on, the frame is
  kept at 16 bits a colour until it's shown (the back buffer and the post effects' copies of it) and dithered by up to
  one level on its way to the screen, which smooths the bands PC's colour filter leaves in the sky, fog, dark scenes
  and skin, on every renderer (Direct3D 9, OpenGL, Vulkan, Metal). It applies at once, and is kept in `sa.ini` as
  `SmoothGradients` ([docs/linux-port.md#smooth-gradients](docs/linux-port.md#smooth-gradients)).
- **Discord Rich Presence** (on by default; Linux, macOS and Windows): with the Discord app running, your Discord
  profile shows the mission you're on (or free roam, the main menu or paused), where you are ("Ganton, Los Santos",
  in the game's language) and the time played. Display Setup, Advanced, Discord Presence turns it off, kept in
  `sa.ini` as `DiscordPresence` (`0` off). Without Discord it does nothing
  ([docs/linux-port.md#discord-rich-presence](docs/linux-port.md#discord-rich-presence)).
- Keyboard and mouse are PC's controls. Pads go through PC's DirectInput code: up to two, any SDL game controller laid
  out as the PlayStation 2 pad PC's defaults are written for, plugged in or out while the game runs, shaking where the
  game shakes them (the Windows exes read pads the same way, #5638).
- With a pad, the prompts show its own buttons as glyphs (Xbox, PlayStation, Switch or a generic pad's), and the
  keyboard's names again once a key is pressed (#5634). The glyphs are `models/padbtns.txd`, in every release archive:
  a build from source needs `assets/models/padbtns.txd` copied into the game's `models/`, or the pads' buttons keep
  PC's names.

**Troubleshooting.** A black window, a "renderer could not start" message or a start that ends at once is almost
always a missing **32-bit graphics driver**: the i386 build loads only 32-bit libraries. Every start prints a
`diagnostics:` line (the build, SDL's video driver, the renderer and its GPU or why it failed), and
`build/linux/gta_sa --diagnose` prints a full report of the system's OpenGL, EGL and Vulkan (paste it into an issue).
A renderer that can't start (Vulkan or OpenGL) says exactly why, in a message box too, and the game ends; the next
start's selection window shows the reason, so you can pick the other renderer there. The 32-bit
drivers: Debian/Ubuntu `libgl1-mesa-dri:i386 libegl-mesa0:i386 mesa-vulkan-drivers:i386`; Fedora
`mesa-dri-drivers.i686 mesa-vulkan-drivers.i686`; Arch `lib32-mesa` and `lib32-vulkan-radeon`, `lib32-vulkan-intel` or
`lib32-nvidia-utils`; NixOS `hardware.graphics.enable32Bit = true;`. NVIDIA's proprietary driver has its own 32-bit
package of the same version. The x86-64 build (`-DGTASA_PORT_ARCH=x86_64`) needs none of them.
[docs/linux-port.md#troubleshooting](docs/linux-port.md#troubleshooting) has the details.

**If the game crashes** (Linux and macOS), it writes `crash-<date>-<time>.txt` in the user folder
(`~/.local/share/gtasa-pc`, or `~/Library/Application Support/gtasa-pc` on macOS), and the last lines it prints say
where; the next start says so too, once, with a button that opens the folder. Open a [Crash
report](https://github.com/Almamu/sa_modern/issues/new?template=crash_report.md) issue, attach the file and say what you
were doing. The report has the build, the renderer, where the game crashed (each thread's backtrace) and the game's
state; nothing personal (your home folder is written `~`, and no save is read). If it hangs instead, the [hang
report](docs/linux-port.md#if-the-game-hangs) is the same kind of file, `hang-*.txt`.

**Known gaps** ([#4427](https://github.com/Almamu/sa_modern/issues/4427) tracks them): matfx's combined
bump-and-environment pass needs a third texture stage the renderer doesn't have yet (no PC surface uses it), the 3D
sound levels haven't been compared with Windows', the game has been played through its intro and free roam but not
through the missions, and the visuals haven't yet been compared frame by frame with the Windows game. gcc isn't
supported. 32-bit libraries are shrinking in every distribution, which is why x86-64 builds too.

[docs/linux-port.md](docs/linux-port.md) has the details: the platform layer, the renderer, audio, input, folders, the
x86-64 and arm64 builds, and the CI.

## The scripts: main.scm and script.img

The game's own scripts are compiled back from source too, so that their bugs can be fixed there rather than in the
game's code (#5055). Two submodules hold what it takes, both pinned:

- `scm/sources`: [sa_scm_sources](https://github.com/Almamu/sa_scm_sources), the PC 1.0 scripts as `.sc` source (from
  Sergeanur's UndefinifiedGrove), with the data folder the compiler reads, so no game install is needed. Its base is
  the 1.0 source; **each fix is one commit on top of it**, and its readme lists them. `scm/base-commit` names the base.
- `scm/compiler`: [sa_script_compiler](https://github.com/Almamu/sa_script_compiler), the decompiled `sc.exe`, built
  from source with its Linux command line.

```sh
git submodule update --init scm/compiler scm/sources
python3 tools/build-scm.py            # the fixed scripts: build/scm/main.scm and build/scm/script.img
python3 tools/build-scm.py --check    # the base against the 1.0 files' sha256 (scm/originals.sha256)
python3 tools/build-scm.py --originals <game>/data/script   # the base against your own 1.0 files
```

It needs a C++17 compiler, bash, git and Python 3, on Linux or macOS. **The base compiles to the 1.0 files** except
for the bytes after the end of fixed-size string arguments (6,539 of `main.scm`'s 3,079,599 bytes, 6,278 of
`script.img`'s, in its 8-byte text labels and debug strings): Rockstar's 2004 compiler left its stack's contents
there, and this one writes zeros; the game never reads them. `scm/originals.sha256` has the 1.0 files' sha256 and their
sha256 with those bytes zeroed, which the base has to give: `verify.yml` checks it on each pull request. To add a fix:
a commit on sa_scm_sources' `master` (with its readme's list), then move `scm/sources` to it here.

The releases ship the fixed scripts in each archive's `data/script/` (below): copy them into your game's
`data/script/`, keeping your own first. The SA save format stores the running scripts' places in `main.scm`, so a
fix that moves code in its main part can make older saves misbehave.

## The data files

The game's text data files are kept as files too, so that their bugs (an object's flags in an `.ide`, a placement in an
`.ipl`, a car's colours or handling) are fixed in the data rather than in the game's code. `datafiles/sources` is
[sa_data_files](https://github.com/Almamu/sa_data_files), pinned: every text file of PC 1.0's install (`data/`'s
`.dat`, `.ide` and `.ipl` files, `handling.cfg`, the zones, the decision makers, `models/effects.fxp`, `stream.ini`,
`audio/CONFIG`'s text files...), byte for byte as the base (its tag `pc-1.0`, named by `datafiles/base-commit`), and
**each fix one commit on top of it** (one pull request each, there).

```sh
git submodule update --init datafiles/sources
python3 tools/data-files.py --check        # the base against PC 1.0's sha256s (its originals.sha256)
python3 tools/data-files.py --stage <dir>  # the fixed files, at their paths in the game's folder
python3 tools/data-files.py --fixes        # the fixes: the commits after the base
```

`verify.yml` checks the base on each pull request. To add a fix: a pull request on sa_data_files (keep the files' CRLF
line ends and their formatting), then move `datafiles/sources` to it here. The releases ship the fixed files in each
archive at their paths (below): copy them over your game's, keeping your own first.

**The texts** (`text/american.gxt`, `french.gxt`, `german.gxt`, `italian.gxt`, `spanish.gxt`) are there as sources too, so that texts can be fixed and new
ones added (the Good Citizen Bonus's `GOODBOY`, which the game asks for and 1.0 hasn't): `text/<language>/<TABLE>.txt`,
one file per GXT table, one text a line (`0x<key hash> <key name> = <text>`, UTF-8; accented letters map through the
GXT font's table). Their bases are sa_data_files' tags `pc-1.0-text` (american, spanish) and `pc-1.0-text-eu` (french, german,
italian, from the European 1.0 release), named by `datafiles/text-base-commit`, and
`tools/gxt.py` (ours, written from `src/Game/Text`) decompiles and compiles them:

```sh
python3 tools/gxt.py decompile <game>/text/american.gxt <dir>/american --names src --names scm/sources
python3 tools/gxt.py build datafiles/sources/text <dir>  # each language with base sources -> <dir>/<language>.gxt
python3 tools/gxt.py hash GOODBOY                        # a key's hash (CKeyGen::GetUppercaseKey)
python3 -m unittest discover -s tools -p 'test_gxt.py'  # the tool's tests
```

Each base compiles to PC 1.0's files byte for byte (`data-files.py --check` holds each to sa_data_files'
`text/originals.sha256`), and `--stage` puts the five compiled `.gxt` files in each release under `text/`. A language
without base sources would keep its new texts in `text/<language>/additions.txt` and not be built.

## Releases

Ready-built games are published on [GitHub's Releases](https://github.com/Almamu/sa_modern/releases), one per
tag `vX.Y.Z`, by `.github/workflows/release.yml`. None has any game file in it but the scripts compiled from source
and the text data files (below): each needs your own copy of the game (1.0 for PC). Every build has the fixes of PC's own bugs and ships its debug
information.

| Asset | What it is | Debug information |
|---|---|---|
| `gtasa-pc-<version>-windows-x86.zip` | the 32-bit exe (`tools/windows.py --arch x86`, on a Windows runner with its Visual Studio's MSVC and Windows SDK): Direct3D 9, OpenGL and Vulkan, with the DLLs it loads: `D3DX9_43.dll`, OpenAL Soft, FFmpeg and SDL2 (their licences in `licences/`) | `gta_sa.pdb` in the zip |
| `gtasa-pc-<version>-windows-x64.zip` | the 64-bit exe (`tools/windows.py --arch x64`), the same way | `gta_sa.pdb` in the zip |
| `gtasa-pc-<version>-linux-{x86-64,i386,aarch64}.tar.xz` | the Linux port (SDL2, GL ES 2 and Vulkan, OpenAL, FFmpeg), built from Ubuntu 24.04's packages and loading them from the system (its `README.txt` lists them); aarch64 is built and started on GitHub's arm64 runner only, untested on real hardware | `gtasa-pc-<version>-linux-<arch>-debug.tar.xz`: `gta_sa.debug` |
| `gtasa-pc-<version>-macos-universal.zip` | the universal (arm64 and x86_64) Metal `gtasa-pc.app` from `macos-port.yml`, signed ad hoc and not notarised (#4665) | `gtasa-pc-<version>-macos-universal-debug.zip`: `gtasa-pc.app.dSYM` |
| `SHA256SUMS` | every asset's SHA-256 | |

Every archive also has `data/script/main.scm` and `script.img`, the game's scripts with their fixes ([The
scripts](#the-scripts-mainscm-and-scriptimg)), and the game's text data files with their fixes ([The data
files](#the-data-files)) at their paths (`data/`, `models/effects.fxp`, `stream.ini`, `audio/CONFIG`), the only game
files in them: copy them into your game's folder, keeping your own first.

The notes list what changed since the previous tag, by `tools/release-notes.py`: the fixes (those from SilentPatch say
so), the script fixes and data fixes the archives' files have, the ports' changes, the build's and tools', each with its pull request, and the decompilation's pull requests and
upstream merges as a count. Run it locally the same way: `python3 tools/release-notes.py v1.2.3 --to HEAD` (`--from` or
`--since` for another start; it reads git's history and `gh`).

**Cutting one.** Tag main's commit and push the tag; the workflow builds everything from that commit (about two hours,
the Windows and macOS runners included) and publishes the release with its notes and assets:

```sh
git tag -a v1.2.3 -m "gtasa-pc v1.2.3" origin/main && git push origin v1.2.3
```

A dry run builds the same from any branch without a tag: Actions, release, "Run workflow" with a version (or `gh
workflow run release.yml --ref <branch> -f version=v0.0.0-dryrun`). It makes a **draft** release (no tag is created
until a draft is published) with the run's artifacts: check it, then delete it (`gh release delete v0.0.0-dryrun --yes`).

**The debug files.**

- **Windows, the PDB:** keep `gta_sa.pdb` next to `gta_sa.exe`. Visual Studio (File, Open, Project/Solution, the exe;
  set its working directory to the game's folder), x64dbg (x32dbg for the 32-bit exe) and WinDbg load it by
  themselves; IDA asks for it when the exe is opened (or File, Load file, PDB file). It has types, statics and line
  numbers; the sources are this repository at the tag.
- **Linux, gdb:** unpack the `-debug` tarball over the main one, so `gta_sa.debug` is beside `gta_sa`; gdb follows the
  binary's `.gnu_debuglink` to it (`gdb --args ./gta_sa --data <the game's folder>`; for the sources, `set
  substitute-path /__w/sa_modern/sa_modern <a checkout at the tag>`, the CI container's folder). The binary keeps its symbol table, so a backtrace has function names without it.
- **macOS, lldb:** unzip the dSYM next to the `.app` (Spotlight indexes it, and lldb finds it by UUID), or `lldb
  gtasa-pc.app/Contents/MacOS/gtasa-pc` then `add-dsym gtasa-pc.app.dSYM`. Crash reports symbolicate against it
  (`atos -o gtasa-pc.app.dSYM/Contents/Resources/DWARF/gtasa-pc -arch arm64 -l <load address> <address>`).

## Modding: the symbols file

Every build writes a symbols file next to its exe, from that link's own output, so each build (and each later
version of one) says where its own functions and data are: for a modding framework, a debugger or a disassembler
(#4750). `tools/linksymbols.py` writes it; nothing needs running by hand.

| Build | Exe | Symbols file | Read from |
|---|---|---|---|
| MSVC (`tools/windows.py`) | `build/windows-x86/gta_sa.exe`, `build/windows-x64/gta_sa.exe` | `gta_sa.symbols.txt` next to it | link's map |
| Linux port, i386 and x86-64 (CMake) | `build/linux/gta_sa`, `build/linux64/gta_sa` | `gta_sa.symbols.txt` next to it | the ELF's symbol table |

The format is one `address name` line a symbol, sorted by address, then, after a tab, the readable name where the
linker's is decorated (when llvm-undname and llvm-cxxfilt are on the PATH or in the devenv). The first line is a comment
naming the build:

```
# gta_sa.exe i386 PE, base 0x400000, relocatable, sha256 ...
0053bc80 ?Initialise@CGame@@SA_NPBD@Z	public: static bool __cdecl CGame::Initialise(char const *)
008cd800 ?ms_lodDistScale@CRenderer@@1MA	protected: static float CRenderer::ms_lodDistScale
```

Addresses are where the link put each symbol at the base on that line. A `relocatable` exe (the Windows ones,
/DYNAMICBASE) or a `PIE` one (the Linux port, base 0) can be loaded elsewhere: at run time a symbol is at
`the module's real base + (address - base)`. Names are the linker's, so they differ between compilers: MSVC's
decorated names on Windows (`?Initialise@CGame@@SA_NPBD@Z`, a C name without its underscore), Itanium ones in the
Linux port (`_ZN5CGame10InitialiseEPKc`). A symbol one build hasn't got just isn't in its file. Left out, as they
aren't names: IDA's placeholders (`sub_`, `unk_`...), names with a `$`, string and float constants, and the linker's
own (import tables, absolute symbols). Several names at one address
(a constructor's C1 and C2, a folded function) each get a line. If a build can't write its file, it says so and fails.

**Using it from a mod.** A mod reads the file of the build it's loaded into and adds the difference of bases. On
Windows (an ASI or a DLL injected into gta_sa.exe):

```c
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* resolves a name from the symbols file next to the exe: GetModuleHandle(NULL) is where the exe really is */
void *GameSymbol(const char *path, const char *want)
{
    char line[4096], name[2048];
    unsigned long address, base = 0x400000;
    void *found = NULL;
    FILE *f = fopen(path, "r");
    while (f && !found && fgets(line, sizeof line, f)) {
        char *at = strstr(line, ", base ");
        if (line[0] == '#') { if (at) base = strtoul(at + 7, NULL, 16); continue; }
        if (sscanf(line, "%lx %2047[^\t\n]", &address, name) == 2 && !strcmp(name, want))
            found = (char *)GetModuleHandleA(NULL) + (address - base);
    }
    if (f) fclose(f);
    return found;
}

void ModInit(void)   /* from DllMain's DLL_PROCESS_ATTACH, or an ASI loader's entry */
{
    float (*limitRadianAngle)(float) =
        (float (*)(float))GameSymbol("gta_sa.symbols.txt", "?LimitRadianAngle@CGeneral@@SAMM@Z");
    float *lodDistScale = GameSymbol("gta_sa.symbols.txt", "?ms_lodDistScale@CRenderer@@1MA");
    /* limitRadianAngle(7.0f) is 0.716815, *lodDistScale 1.2 */
}
```

On Linux, the same function with the main program's load bias from `dl_iterate_phdr` (its first entry) in place of
`GetModuleHandleA(NULL)`, and the Itanium name (`_ZN8CGeneral16LimitRadianAngleEf`), in a library given to the game
with `LD_PRELOAD`: [docs/linux-port.md](docs/linux-port.md#modding-the-symbols-file) has it whole.

**Other tools.** The same file loads into:

- **IDA**: in the Python bar (`File > Script command`),
  `import ida_name; [ida_name.set_name(int(a, 16), n, ida_name.SN_NOCHECK | ida_name.SN_NOWARN | ida_name.SN_FORCE) for a, n in (l.split()[:2] for l in open(r"build/windows-x86/gta_sa.symbols.txt") if not l.startswith("#"))]`
  (give the file's full path; SN_FORCE adds a suffix to the few statics that share a name).
- **Ghidra**: its `ImportSymbolsScript.py` (Script Manager) reads `name address [f|l]`, the other column order: swap
  the two columns first (`awk '!/^#/ {print $2, $1}' gta_sa.symbols.txt`).

The Windows exes have a PDB too (`gta_sa.pdb`), with types, statics and line numbers.

## Contributing

Pull requests go to `main`, from a branch (or a fork), with a docs/journal entry. The `gates` check (`verify.yml`)
builds every platform: the Windows x86 and x64 exes, the Linux port (i386, x86-64, aarch64 and Ubuntu's packages) and
macOS. [CONTRIBUTING.md](CONTRIBUTING.md) has the rules.

**Matching work** (making a function byte-match, FAKEMATCH cleanup, the matching build and its tools) goes to
[gtasa-windows-matching](https://github.com/Almamu/gtasa-windows-matching). Its changes come here as merges of its
`main` (`git fetch upstream && git merge upstream/main`, pushed over SSH, as the merge needs a merge commit).

Code and data may only be copied from the Android decompilation (`../gtasa-android`) and its migrated IDA database,
and fixes may be taken from SilentPatch (MIT, credited at the code). Don't look at other GTA decompilations or
reimplementations.

## AI-assisted work

A large part of this project's work (the tools, the decompilation, the ports) has been done with AI coding agents
(Claude Code), under human supervision and review, and it's expected to stay that way. Nothing is trusted on the
AI's say-so: a change has to build on every platform and play as PC does. Contributions from AI-assisted work are
welcome on the same terms; people make the calls that matter (what gets merged, how the project is organised).

## Licence

This project's own work (the decompiled source in `src/`, the tools, the build files and the documentation) is free
software under the [GNU General Public License, version 3](LICENSE) or (at your option) any later version.

It doesn't cover, and nothing here grants any right to:

- **The game.** *Grand Theft Auto: San Andreas* and its executables, data and assets belong to Rockstar Games and
  Take-Two Interactive. None of the game's files are in this repository; you need your own copy to play what you build.
- **Third-party libraries in `thirdparty/`.** zlib, libpng and libjpeg are their original releases under their own
  licences, kept with them.
- **The Windows exes' prebuilt libraries.** D3DX9 (Microsoft's), OpenAL Soft (LGPL) and FFmpeg (LGPL), downloaded from
  their publishers by `tools/windows_libs.py` and shipped beside the releases' exes with their licences.

This is an unofficial fan project, not affiliated with or endorsed by Rockstar Games, Take-Two Interactive or any of
those publishers.

