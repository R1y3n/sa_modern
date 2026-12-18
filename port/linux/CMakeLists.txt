# The Linux port's build (i386, gcc or clang with -m32; or x86-64): a separate effort from the matching build and the IDE
# solutions (docs/linux-port.md). src/ is shared with the matching build, which compiles it with cl 13 and VC6 and
# holds both exes to their sha256, so nothing here changes what that build sees: the port's switch is PLATFORM_LINUX,
# given only here, and its Win32/DirectX stand-in headers (include/) are only in this build's search path.
#
# It compiles every unit of src/ that isn't a platform unit (platform-units.cmake), the game's third-party libraries,
# the port's platform layer (platform/: SDL2 or headless; stubs/: the D3D9 entry points), the audio
# device (audio/: DirectSound on OpenAL), the movies (movie/: DirectShow on FFmpeg) and
# the renderer (renderer/: Android's RWMBR GL ES 2 driver, with SDL2), and links them into gta_sa (docs/linux-port.md).
#   cmake -S port/linux -B build/linux -DCMAKE_BUILD_TYPE=RelWithDebInfo
#   cmake --build build/linux -- -k                  (gta_sa)
#   python3 port/linux/tools/compile-report.py build/linux   (every unit, platform units included)
#
# The same file builds the macOS port (docs/macos-port.md) with Apple clang, as a .app: this folder's POSIX layer is
# shared, its Apple-only parts under __APPLE__ (PLATFORM_MACOS), and port/macos/ has the bundle's own files.
#   cmake -S port/linux -B build/macos && cmake --build build/macos     (build/macos/gtasa-pc.app)
cmake_minimum_required(VERSION 3.16)
project(gtasa-linux C CXX)

get_filename_component(ROOT ${CMAKE_CURRENT_SOURCE_DIR}/../.. ABSOLUTE)

# The target: i386 (-m32, the default) or x86-64 (#4659, the macOS port's first step: docs/linux-port.md#x86-64), each
# in a build folder of its own and with the libraries of its own architecture (nix/linux-port-shell.nix's x64 argument);
# or aarch64 (#4660, Apple Silicon's: docs/linux-port.md#arm64), cross-compiled with cmake/aarch64-linux-gnu.cmake
if(APPLE)
  # macOS: 64-bit only, one architecture a build (Homebrew's libraries are the build machine's); the universal .app is
  # two builds put together (port/macos/tools/make-universal.py). arm64 is aarch64 here
  if(CMAKE_OSX_ARCHITECTURES MATCHES ";")
    message(FATAL_ERROR "One architecture a build (CMAKE_OSX_ARCHITECTURES ${CMAKE_OSX_ARCHITECTURES}): docs/macos-port.md#universal")
  endif()
  if(CMAKE_OSX_ARCHITECTURES)
    set(GTASA_APPLE_ARCH ${CMAKE_OSX_ARCHITECTURES})
  else()
    set(GTASA_APPLE_ARCH ${CMAKE_HOST_SYSTEM_PROCESSOR})
  endif()
  if(GTASA_APPLE_ARCH STREQUAL "arm64")
    set(GTASA_PORT_ARCH "aarch64" CACHE STRING "The target: x86_64 or aarch64 (arm64)")
  else()
    set(GTASA_PORT_ARCH "x86_64" CACHE STRING "The target: x86_64 or aarch64 (arm64)")
  endif()
endif()
set(GTASA_PORT_ARCH "i386" CACHE STRING "The target: i386, x86_64 or aarch64")
set_property(CACHE GTASA_PORT_ARCH PROPERTY STRINGS i386 x86_64 aarch64)
if(GTASA_PORT_ARCH STREQUAL "i386")
  # SSE2 for float maths: the same results as x86-64 and arm64 (no x87 extended precision)
  set(GTASA_ARCH_OPTIONS -m32)
  set(GTASA_ARCH_COMPILE_OPTIONS -msse2 -mfpmath=sse)
elseif(GTASA_PORT_ARCH STREQUAL "x86_64" AND APPLE)
  set(GTASA_ARCH_OPTIONS)
  set(GTASA_ARCH_COMPILE_OPTIONS)
elseif(GTASA_PORT_ARCH STREQUAL "x86_64")
  set(GTASA_ARCH_OPTIONS -m64)
  set(GTASA_ARCH_COMPILE_OPTIONS)
elseif(GTASA_PORT_ARCH STREQUAL "aarch64")
  # the target comes from the toolchain file
  set(GTASA_ARCH_OPTIONS)
  # no fused multiply-adds: clang contracts a*b+c into one fmadd on arm64 (one rounding where x86 has two), which
  # moves the physics' results off the x86 builds'
  set(GTASA_ARCH_COMPILE_OPTIONS -ffp-contract=off)
else()
  message(FATAL_ERROR "GTASA_PORT_ARCH is ${GTASA_PORT_ARCH}: i386, x86_64 or aarch64")
endif()
if(APPLE AND GTASA_PORT_ARCH STREQUAL "i386")
  message(FATAL_ERROR "macOS runs no 32-bit code: GTASA_PORT_ARCH is x86_64 or aarch64")
endif()
message(STATUS "Linux port: ${GTASA_PORT_ARCH}")
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

# RenderWare 3.6's public headers (rwcore.h, rpworld.h ...): sa_modern's own (src/RenderWare/include,
# docs/renderware-headers.md), the d3d9 platform's as the Windows builds read them; the port's renderer sits on them
# through renderer/rwmbr_pc.h
set(GTASA_RW_INCLUDE "${ROOT}/src/RenderWare/include" CACHE PATH "RenderWare 3.6's public headers")
if(NOT EXISTS "${GTASA_RW_INCLUDE}/rwcore.h")
  message(FATAL_ERROR "No rwcore.h in GTASA_RW_INCLUDE (${GTASA_RW_INCLUDE})")
endif()

# macOS: Homebrew's OpenAL Soft is keg-only (macOS has its own, older OpenAL framework), so its pkg-config folder is
# added; the others are in Homebrew's prefix, which its pkg-config reads (docs/macos-port.md#dependencies)
if(APPLE)
  foreach(prefix /opt/homebrew /usr/local)
    if(EXISTS ${prefix}/opt/openal-soft/lib/pkgconfig)
      set(ENV{PKG_CONFIG_PATH} "${prefix}/opt/openal-soft/lib/pkgconfig:$ENV{PKG_CONFIG_PATH}")
      break()
    endif()
  endforeach()
endif()

# Ogg Vorbis for AEVorbisDecoder and the stream thread: the system's (i386) libvorbisfile
find_package(PkgConfig)
if(PKG_CONFIG_FOUND)
  # and ogg's headers, which vorbis/codec.h includes (vorbis.pc has ogg as a private requirement only, so pkg-config's
  # --cflags leaves it out: the nix shells' compiler wrappers hid that, the arm64 one has none)
  pkg_check_modules(VORBISFILE IMPORTED_TARGET vorbisfile ogg)
endif()

include(${CMAKE_CURRENT_SOURCE_DIR}/platform-units.cmake)

# The audio device (phase 3, docs/linux-port.md#audio): PC's DirectSound units (AEAudioHardwarePC, AEAudioChannel,
# AEStaticChannel_PC, AEStreamingChannel, AESmoothFadeThread) compiled as they are, on audio/dsound_openal.cpp's
# DirectSound subset over OpenAL Soft (1.21 or later, for AL_SOFT_callback_buffer); or, without it, the null device
# (stubs/audio_null.cpp: nothing sounds)
set(GTASA_PORT_AUDIO "auto" CACHE STRING "The audio device: openal, null, or auto (openal if found)")
set_property(CACHE GTASA_PORT_AUDIO PROPERTY STRINGS auto openal null)
if(PKG_CONFIG_FOUND AND NOT GTASA_PORT_AUDIO STREQUAL "null")
  pkg_check_modules(OPENAL IMPORTED_TARGET openal>=1.21)
endif()
if(GTASA_PORT_AUDIO STREQUAL "openal" AND NOT OPENAL_FOUND)
  message(FATAL_ERROR "GTASA_PORT_AUDIO is openal, but pkg-config finds no (i386) openal 1.21 or later")
endif()
if(OPENAL_FOUND)
  list(REMOVE_ITEM GTASA_PLATFORM_UNITS ${GTASA_AUDIO_DEVICE_UNITS})
  set(AUDIO_SOURCES audio/dsound_openal.cpp)
  message(STATUS "Linux port: audio OpenAL")
else()
  set(AUDIO_SOURCES stubs/audio_null.cpp)
  message(STATUS "Linux port: audio null")
endif()

# Opus: SFX banks may be stored as Opus-compressed (decoded to PCM on load). The low-level libopus decoder is enough.
if(PKG_CONFIG_FOUND)
  pkg_check_modules(OPUS IMPORTED_TARGET opus)
endif()
if(OPUS_FOUND)
  message(STATUS "Linux port: opus ${OPUS_VERSION} (SFX decode)")
else()
  message(STATUS "Linux port: opus not found (opus-encoded SFX will not decode)")
endif()

# The user tracks (phase 3, docs/linux-port.md#user-tracks): PC's AEUserRadioTrackManager.cpp compiled as it is (its
# scan of "User Tracks", the tracks files, the play modes), with audio/usertracks_ffmpeg.cpp's QuickTime and Windows
# Media decoders on FFmpeg (libavformat, libavcodec, libswresample); without FFmpeg, stubs/usertracks_null.cpp offers
# no tracks
set(GTASA_PORT_USERTRACKS "auto" CACHE STRING "The user tracks: ffmpeg, null, or auto (ffmpeg if found)")
set_property(CACHE GTASA_PORT_USERTRACKS PROPERTY STRINGS auto ffmpeg null)
if(PKG_CONFIG_FOUND AND NOT GTASA_PORT_USERTRACKS STREQUAL "null")
  pkg_check_modules(FFMPEG_AUDIO IMPORTED_TARGET libavformat libavcodec libavutil libswresample)
endif()
if(GTASA_PORT_USERTRACKS STREQUAL "ffmpeg" AND NOT FFMPEG_AUDIO_FOUND)
  message(FATAL_ERROR "GTASA_PORT_USERTRACKS is ffmpeg, but pkg-config finds no (i386) FFmpeg")
endif()
# (pkg-config's result is cached: a switch to null after a configure that found it must still drop it)
set(USERTRACKS_FFMPEG OFF)
if(FFMPEG_AUDIO_FOUND AND NOT GTASA_PORT_USERTRACKS STREQUAL "null")
  set(USERTRACKS_FFMPEG ON)
endif()
if(USERTRACKS_FFMPEG)
  list(REMOVE_ITEM GTASA_PLATFORM_UNITS src/Game/Audio/AEUserRadioTrackManager.cpp)
  set(USERTRACKS_SOURCE audio/usertracks_ffmpeg.cpp)
  # FFmpeg's headers are C99 and newer C++'s
  set_property(SOURCE audio/usertracks_ffmpeg.cpp APPEND PROPERTY COMPILE_OPTIONS -std=gnu++11)
  message(STATUS "Linux port: user tracks FFmpeg")
else()
  set(USERTRACKS_SOURCE stubs/usertracks_null.cpp)
  message(STATUS "Linux port: user tracks null")
endif()

file(GLOB_RECURSE GAME_SOURCES RELATIVE ${ROOT} CONFIGURE_DEPENDS ${ROOT}/src/Game/*.cpp ${ROOT}/src/Game/*.c)
file(GLOB_RECURSE RW_SOURCES RELATIVE ${ROOT} CONFIGURE_DEPENDS ${ROOT}/src/RenderWare/*.c)
set(SURVEY_SOURCES)
foreach(list GAME_SOURCES RW_SOURCES)
  set(kept)
  foreach(source ${${list}})
    list(FIND GTASA_PLATFORM_UNITS ${source} index)
    if(index EQUAL -1)
      list(APPEND kept ${ROOT}/${source})
    else()
      list(APPEND SURVEY_SOURCES ${ROOT}/${source})
    endif()
  endforeach()
  set(${list} ${kept})
endforeach()

set(PORT_INCLUDE ${CMAKE_CURRENT_SOURCE_DIR}/include)
add_library(gtasa_port_flags INTERFACE)
# PLATFORM_LINUX: the OS-specific code. The fixes of PC's own bugs and the ports' changes are always built (sa_modern
# has no GTA_FIXES or GTA_PORT switch any more: src/ holds only those forms)
target_compile_definitions(gtasa_port_flags INTERFACE PLATFORM_LINUX NOASM)
# GTASA_PORT_SANITIZE: clang's or gcc's AddressSanitizer and UndefinedBehaviorSanitizer on everything the port compiles,
# for a test build in a folder of its own (docs/linux-port.md#sanitizers); off by default. Errors are reported and the
# run goes on (ASAN_OPTIONS=halt_on_error=0); -fno-sanitize=return, as PC's vorbisCloseCB ends without a return
# (-fno-strict-return above), which that check can't go on from
option(GTASA_PORT_SANITIZE "Build with AddressSanitizer and UndefinedBehaviorSanitizer (a test build)" OFF)
if(GTASA_PORT_SANITIZE)
  set(GTASA_SANITIZE_OPTIONS -fsanitize=address,undefined -fno-sanitize=return -fsanitize-recover=address)
  target_compile_options(gtasa_port_flags INTERFACE ${GTASA_SANITIZE_OPTIONS} -fno-omit-frame-pointer)
  target_link_options(gtasa_port_flags INTERFACE ${GTASA_SANITIZE_OPTIONS})
  message(STATUS "Linux port: AddressSanitizer and UndefinedBehaviorSanitizer")
endif()
# GTASA_PORT_TSAN: clang's ThreadSanitizer on everything the port compiles, for a test build in a folder of its own
# (docs/linux-port.md#sanitizers); off by default, 64-bit only (-DGTASA_PORT_ARCH=x86_64 or aarch64), and not with
# GTASA_PORT_SANITIZE. Run it with port/linux/tests/tsan.supp, the races looked at and found harmless
option(GTASA_PORT_TSAN "Build with ThreadSanitizer (a 64-bit test build)" OFF)
if(GTASA_PORT_TSAN)
  if(GTASA_PORT_SANITIZE)
    message(FATAL_ERROR "GTASA_PORT_TSAN and GTASA_PORT_SANITIZE can't be on together")
  endif()
  if(GTASA_PORT_ARCH STREQUAL "i386")
    message(FATAL_ERROR "GTASA_PORT_TSAN needs a 64-bit build (-DGTASA_PORT_ARCH=x86_64 or aarch64)")
  endif()
  target_compile_options(gtasa_port_flags INTERFACE -fsanitize=thread -fno-omit-frame-pointer)
  target_link_options(gtasa_port_flags INTERFACE -fsanitize=thread)
  message(STATUS "Linux port: ThreadSanitizer")
endif()
# macOS: PLATFORM_LINUX names the shared POSIX layer (src/'s few tests of it mean "a port, no DirectX SDK"), and
# PLATFORM_MACOS the Apple parts on top (docs/macos-port.md#platform-layer)
if(APPLE)
  target_compile_definitions(gtasa_port_flags INTERFACE PLATFORM_MACOS)
endif()
target_compile_options(gtasa_port_flags INTERFACE
  ${GTASA_ARCH_OPTIONS} ${GTASA_ARCH_COMPILE_OPTIONS} -fno-strict-aliasing
  # char is signed, as on x86 (cl's default; RenderWare, the libraries and the port's own code were written on it), where
  # arm64's is unsigned; the game's units add -funsigned-char after this (build.py's /J)
  -fsigned-char
  # the stand-ins go ahead of the system's, and the compat header ahead of everything
  "SHELL:-isystem ${PORT_INCLUDE}" "SHELL:-include ${PORT_INCLUDE}/gtasa_linux_compat.h"
  # cl 13's C++ is C++98's (a definition may leave out its declaration's throw(), as AnimBlendClumpData's does)
  $<$<COMPILE_LANGUAGE:CXX>:-std=gnu++98 -fno-exceptions -fno-rtti>
  $<$<COMPILE_LANGUAGE:C>:-std=gnu99>
  # MSVC takes narrowing in braces (skeleton.cpp's key tables, clouds.cpp's RwRGBA, garages.cpp's case -2)
  $<$<COMPILE_LANGUAGE:CXX>:-Wno-narrowing>)
if(CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  # cl 13 parses a template's body at its instantiation: TaskSeekEntity.h names CPedGroups and CTaskSimpleStandStill
  # before any header declares them (docs/linux-port.md#c-dialect)
  target_compile_options(gtasa_port_flags INTERFACE $<$<COMPILE_LANGUAGE:CXX>:-fdelayed-template-parsing>)
  # cl returns what's in eax from a non-void function that ends without a return (AEVorbisDecoder.cpp's vorbisCloseCB,
  # whose original returns what Close leaves there); clang's C++ takes the end as unreachable and runs on into the
  # next function (vorbisSeekCB, from libvorbisfile's ov_clear)
  target_compile_options(gtasa_port_flags INTERFACE $<$<COMPILE_LANGUAGE:CXX>:-fno-strict-return>)
elseif(CMAKE_CXX_COMPILER_ID STREQUAL "GNU")
  # gcc 14 and later can make that a warning, -Wtemplate-body (an earlier gcc refuses those units)
  if(CMAKE_CXX_COMPILER_VERSION VERSION_GREATER_EQUAL 14)
    target_compile_options(gtasa_port_flags INTERFACE $<$<COMPILE_LANGUAGE:CXX>:-Wno-template-body>)
  endif()
endif()
# a printf- or scanf-family call's arguments checked against its format (#4427, scanA: the game's calls have no size
# mismatch left), a warning only: clang checks them anyway, gcc only with -Wall. nixpkgs' clang wrapper hides the
# printf family's from it (_FORTIFY_SOURCE's inlines carry no format attribute under clang): a scan for them sets
# NIX_HARDENING_ENABLE without fortify and fortify3
target_compile_options(gtasa_port_flags INTERFACE -Wformat)
# printf of a string variable (PedIntelligence.cpp's decision maker names) is the game's text; distributions that
# harden with -Werror=format-security would refuse it
target_compile_options(gtasa_port_flags INTERFACE -Wno-format-security)
target_include_directories(gtasa_port_flags INTERFACE ${ROOT}/src)
target_include_directories(gtasa_port_flags SYSTEM INTERFACE ${GTASA_RW_INCLUDE})
target_link_options(gtasa_port_flags INTERFACE ${GTASA_ARCH_OPTIONS})
if(VORBISFILE_FOUND)
  target_link_libraries(gtasa_port_flags INTERFACE PkgConfig::VORBISFILE)
endif()

# cl looks for a quoted include in the folders of every file open, RenderWare's rpplugin.h among them: here it's the
# source's own folder
function(gtasa_quote_folders)
  foreach(source ${ARGN})
    get_filename_component(folder ${source} DIRECTORY)
    set_property(SOURCE ${source} APPEND PROPERTY COMPILE_OPTIONS "-iquote${folder}")
  endforeach()
endfunction()
gtasa_quote_folders(${GAME_SOURCES} ${RW_SOURCES} ${SURVEY_SOURCES})

# the game's C++ is char-unsigned (build.py's /J) and gets the precompiled header's text forced in, as cl's /FI
set(GAME_CXX_OPTIONS -funsigned-char -include ${ROOT}/src/Game/precompiled.h)
foreach(source ${GAME_SOURCES} ${SURVEY_SOURCES})
  if(source MATCHES "/src/Game/")
    if(source MATCHES "\\.cpp$")
      set_property(SOURCE ${source} APPEND PROPERTY COMPILE_OPTIONS ${GAME_CXX_OPTIONS})
    else()
      set_property(SOURCE ${source} APPEND PROPERTY COMPILE_OPTIONS -funsigned-char)
    endif()
  endif()
endforeach()

add_library(gtasa_game OBJECT ${GAME_SOURCES})
target_link_libraries(gtasa_game PRIVATE gtasa_port_flags)
if(OPUS_FOUND)
  target_link_libraries(gtasa_game PRIVATE PkgConfig::OPUS)
  target_compile_definitions(gtasa_game PRIVATE GTASA_HAVE_OPUS)
endif()
add_library(gtasa_renderware OBJECT ${RW_SOURCES})
target_link_libraries(gtasa_renderware PRIVATE gtasa_port_flags)

# The game's third-party libraries from thirdparty/, with the game's patches: the matching build's files
# (thirdparty/prepared/'s copies, which tools/thirdparty.py writes out): libjpeg as C++ (the game's /TP), zlib, and libpng with RenderWare's options
find_package(Python3 REQUIRED COMPONENTS Interpreter)
set(THIRDPARTY_OUT ${CMAKE_CURRENT_BINARY_DIR}/thirdparty)
execute_process(COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/tools/thirdparty.py ${THIRDPARTY_OUT}
                RESULT_VARIABLE thirdparty_result)
if(NOT thirdparty_result EQUAL 0)
  message(FATAL_ERROR "tools/thirdparty.py failed (${thirdparty_result})")
endif()
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/tools/thirdparty.py
             ${CMAKE_CURRENT_SOURCE_DIR}/thirdparty/pngrwreal.h)
file(GLOB JPEG_SOURCES ${THIRDPARTY_OUT}/jpeg-6b/j*.c)
list(FILTER JPEG_SOURCES EXCLUDE REGEX "/(jmemansi|jmemdos|jmemmac|jmemname)\\.c$")
file(GLOB ZLIB_SOURCES ${THIRDPARTY_OUT}/zlib-1.1.3/*.c)
file(GLOB PNG_SOURCES ${THIRDPARTY_OUT}/libpng-1.0.12/png*.c)
set_source_files_properties(${JPEG_SOURCES} PROPERTIES LANGUAGE CXX COMPILE_OPTIONS "-funsigned-char")
add_library(gtasa_thirdparty OBJECT ${JPEG_SOURCES} ${ZLIB_SOURCES} ${PNG_SOURCES})
target_link_libraries(gtasa_thirdparty PRIVATE gtasa_port_flags)
target_include_directories(gtasa_thirdparty PRIVATE ${THIRDPARTY_OUT}/zlib-1.1.3)
# the game's jpeg.cpp against libjpeg's own jpeglib.h: src/Game/jpeg/jpeglib.h is i386's layout, written from the exe
# (a 0x168-byte jpeg_compress_struct, a 0x84-byte jpeg_error_mgr), which libjpeg refuses on x86-64 and arm64
target_compile_definitions(gtasa_game PRIVATE GTASA_PORT_IJG_JPEGLIB)
# (ahead of every other folder: Intel Homebrew's /usr/local/include, which other packages' flags can name, has
# libjpeg-turbo's jpeglib.h, whose extern "C" names don't link with this C++ build of libjpeg)
target_include_directories(gtasa_game BEFORE PRIVATE ${THIRDPARTY_OUT}/jpeg-6b)
target_compile_definitions(gtasa_thirdparty PRIVATE PNG_USER_MEM_SUPPORTED PNG_NO_STDIO PNG_NO_PROGRESSIVE_READ
                           PNG_NO_WRITE_tIME)
target_compile_options(gtasa_thirdparty PRIVATE -w)
if(APPLE)
  # zconf.h's Byte, which it leaves to MacTypes.h on a Mac (port/macos/zlib-byte.h)
  set_property(SOURCE ${ZLIB_SOURCES} ${PNG_SOURCES} APPEND PROPERTY COMPILE_OPTIONS
               -include ${ROOT}/port/macos/zlib-byte.h)
endif()

# The platform layer (platform/, docs/linux-port.md phase 1) and what stands for phases 2-5 until they're in
# (stubs/: the renderer, the audio device, movies). The window is SDL2's, or headless (no window, no input) when
# GTASA_PORT_WINDOW is "headless" or SDL2 isn't found.
set(GTASA_PORT_WINDOW "auto" CACHE STRING "The window layer: sdl2, headless, or auto (sdl2 if found)")
set_property(CACHE GTASA_PORT_WINDOW PROPERTY STRINGS auto sdl2 headless)
if(NOT GTASA_PORT_WINDOW STREQUAL "headless" AND PKG_CONFIG_FOUND)
  pkg_check_modules(SDL2 IMPORTED_TARGET sdl2)
endif()
if(GTASA_PORT_WINDOW STREQUAL "sdl2" AND NOT SDL2_FOUND)
  message(FATAL_ERROR "GTASA_PORT_WINDOW is sdl2, but pkg-config finds no (i386) sdl2")
endif()
if(SDL2_FOUND)
  # and the start-up selection window (#4686); the pads on SDL's game controllers, shared with the Windows exes
  set(WINDOW_SOURCE platform/window_sdl2.cpp platform/select_dialog_sdl2.cpp platform/pads_sdl2.cpp)
else()
  set(WINDOW_SOURCE platform/window_null.cpp)
endif()
message(STATUS "Linux port: window layer ${WINDOW_SOURCE}")

# The renderer (phase 2, docs/linux-port.md#renderer): Android's RWMBR GL ES 2 driver (driver/mbr, rq, rq/es2,
# gl2toes2), its world, atomic and Im3D pipelines (world/pipe/p2/mbr, src/pipe/p2/mbr) and its skin2 and matfx
# pipelines (plugin/skin2/mbr, plugin/matfx/mbr), copied into renderer/ with
# their relative layout, on PC's RenderWare 3.6 core, through rwmbr_pc.h's shims,
# and its glue (renderer/glue/: the OS layer it calls, the GL context on the SDL2 window). Needs SDL2 and GLES 2.0;
# without them the null device (stubs/render_null.cpp) stays.
# The render queue's backends are chosen at start-up (#4685, rq/RQBackend.h): GL ES 2's (rq/es2), always, and Vulkan's
# (rq/vulkan, #4687, on SDL2's Vulkan surface and the Vulkan loader) when GTASA_PORT_VULKAN finds them; the GL ES headers
# and library are still needed by the driver's other units (docs/linux-port.md#vulkan). Vulkan's shaders are the
# precompiled SPIR-V table's (port/windows/renderer/vk_spirv_table.cpp, tools/vkspirv.py's), with shaderc loaded at run
# time for a source the table lacks (#5663): shaderc is neither needed to build nor linked
set(GTASA_PORT_RENDERER "auto" CACHE STRING "The renderer: gles2, null, or auto (gles2 if SDL2 and GLES2 are found)")
set_property(CACHE GTASA_PORT_RENDERER PROPERTY STRINGS auto gles2 null)
set(GTASA_PORT_VULKAN "auto" CACHE STRING "The Vulkan backend beside GL ES 2's: on, off, or auto (on if found)")
set_property(CACHE GTASA_PORT_VULKAN PROPERTY STRINGS auto on off)
# macOS has no GL ES: its renderer is RWMBR on the render queue's Metal backend alone (rq/metal, #4680), the driver's
# other units compiled against the Khronos headers (thirdparty/khronos) with no GL library, and the shaders made with
# shaderc and SPIRV-Cross (docs/macos-port.md#metal)
set(METAL_FOUND OFF)
if(APPLE)
  if(SDL2_FOUND AND NOT GTASA_PORT_RENDERER STREQUAL "null")
    pkg_check_modules(SHADERC IMPORTED_TARGET shaderc)
    pkg_check_modules(SPIRV_CROSS spirv-cross-c)
    if(SHADERC_FOUND AND SPIRV_CROSS_FOUND)
      # Homebrew's SPIRV-Cross is static libraries: the C API's, and every backend's it refers to (only MSL is used)
      set(GTASA_SPIRV_CROSS_LIBS)
      foreach(part c msl hlsl cpp reflect glsl core)
        find_library(SPIRV_CROSS_${part}_LIBRARY spirv-cross-${part} HINTS ${SPIRV_CROSS_LIBRARY_DIRS})
        list(APPEND GTASA_SPIRV_CROSS_LIBS ${SPIRV_CROSS_${part}_LIBRARY})
      endforeach()
      set(METAL_FOUND ON)
    endif()
  endif()
elseif(SDL2_FOUND AND NOT GTASA_PORT_RENDERER STREQUAL "null")
  pkg_check_modules(GLESV2 IMPORTED_TARGET glesv2)
endif()
if(GTASA_PORT_RENDERER STREQUAL "gles2" AND NOT GLESV2_FOUND AND NOT METAL_FOUND)
  message(FATAL_ERROR "GTASA_PORT_RENDERER is gles2, but SDL2 or an (i386) glesv2 isn't found")
endif()
set(VULKAN_FOUND OFF)
if(GLESV2_FOUND AND NOT GTASA_PORT_VULKAN STREQUAL "off")
  pkg_check_modules(VULKAN IMPORTED_TARGET vulkan)
endif()
if(GTASA_PORT_VULKAN STREQUAL "on" AND NOT VULKAN_FOUND)
  message(FATAL_ERROR "GTASA_PORT_VULKAN is on, but SDL2, glesv2 or vulkan isn't found")
endif()
if(GLESV2_FOUND OR METAL_FOUND)
  set(RENDERER_DIR ${CMAKE_CURRENT_SOURCE_DIR}/renderer)
  set(RQ_DIR ${RENDERER_DIR}/RWMBR/SDK/rq)
  # The render queue's backends (rq/RQBackend.h, #4685): each a set of units written as the only one, compiled with
  # the set's prefix (rq/RQBackendNames.h), so the player picks one at start-up. GL ES 2's is rq/es2
  # (but its shader builder, which every backend shares) and glue/rwmbr_gl.cpp; Vulkan's is rq/vulkan
  file(GLOB RQ_GLES2_SOURCES ${RQ_DIR}/es2/*.cpp)
  list(REMOVE_ITEM RQ_GLES2_SOURCES ${RQ_DIR}/es2/RQES2ShaderBuilder.cpp)
  list(APPEND RQ_GLES2_SOURCES ${RENDERER_DIR}/glue/rwmbr_gl.cpp)
  file(GLOB RQ_VULKAN_SOURCES ${RQ_DIR}/vulkan/*.cpp)
  list(APPEND RQ_VULKAN_SOURCES ${ROOT}/port/windows/renderer/vk_spirv_table.cpp)
  file(GLOB RENDERER_SOURCES ${RENDERER_DIR}/RWMBR/SDK/driver/mbr/*.cpp ${RQ_DIR}/*.cpp
       ${RQ_DIR}/es2/RQES2ShaderBuilder.cpp ${RENDERER_DIR}/RWMBR/SDK/gl2toes2/*.cpp
       ${RENDERER_DIR}/RWMBR/SDK/world/pipe/p2/mbr/*.cpp ${RENDERER_DIR}/RWMBR/SDK/src/pipe/p2/mbr/*.cpp
       ${RENDERER_DIR}/RWMBR/SDK/plugin/skin2/mbr/*.cpp ${RENDERER_DIR}/RWMBR/SDK/plugin/matfx/mbr/*.cpp
       ${RENDERER_DIR}/glue/*.cpp)
  list(REMOVE_ITEM RENDERER_SOURCES ${RQ_DIR}/RQBackendTable.cpp ${RQ_DIR}/RQBackend.cpp ${RQ_GLES2_SOURCES})
  if(METAL_FOUND)
    # macOS: Metal's set alone (rq/metal's Objective-C++, with rq/vulkan's GLSL translator), linked as it is: no
    # symbol is renamed (RQBackend.h's RQ_SINGLE_BACKEND), so no objcopy is needed for Mach-O
    file(GLOB RQ_METAL_SOURCES ${RQ_DIR}/metal/*.mm)
    list(APPEND RQ_METAL_SOURCES ${RQ_DIR}/vulkan/RQVKGLSL.cpp)
    set_source_files_properties(${RQ_METAL_SOURCES} PROPERTIES COMPILE_OPTIONS "-std=gnu++17;-w")
    set_property(SOURCE ${RQ_DIR}/metal/RQMTLDevice.mm ${RQ_DIR}/metal/RQMTLShader.mm ${RQ_DIR}/metal/RQMTLState.mm
                 ${RQ_DIR}/metal/RQMTLBuffer.mm ${RQ_DIR}/metal/RQMTLTexture.mm APPEND PROPERTY COMPILE_OPTIONS -fobjc-arc)
    add_library(gtasa_rq_dispatch OBJECT ${RQ_DIR}/RQBackend.cpp)
    target_link_libraries(gtasa_rq_dispatch PRIVATE gtasa_port_flags)
    target_include_directories(gtasa_rq_dispatch PRIVATE ${RENDERER_DIR} ${CMAKE_CURRENT_BINARY_DIR}/rq)
    target_compile_definitions(gtasa_rq_dispatch PRIVATE RQ_SINGLE_BACKEND)
    set_source_files_properties(${RQ_DIR}/RQBackend.cpp ${RQ_DIR}/RQBackendTable.cpp PROPERTIES COMPILE_OPTIONS
                                "-std=gnu++11;-w")
    add_library(gtasa_rq_metal OBJECT ${RQ_METAL_SOURCES} ${RQ_DIR}/RQBackendTable.cpp)
    target_link_libraries(gtasa_rq_metal PRIVATE gtasa_port_flags PkgConfig::SHADERC PkgConfig::SDL2)
    target_include_directories(gtasa_rq_metal PRIVATE ${RENDERER_DIR} ${ROOT}/src/Game ${ROOT}/src/RenderWare)
    target_include_directories(gtasa_rq_metal SYSTEM PRIVATE ${SPIRV_CROSS_INCLUDE_DIRS})
    target_compile_definitions(gtasa_rq_metal PRIVATE "RQ_BACKEND_DESCRIPTION=\"Metal (rq/metal)\""
                               RQ_BACKEND_METAL_WINDOW=1)
    set(RQ_BACKEND_LIST " RQ_BACKEND(\"metal\", )")
    set(RQ_BACKEND_OBJECTS $<TARGET_OBJECTS:gtasa_rq_metal>)
  else()
    # name, prefix, description, Vulkan window (0: GL), the sources' list
    set(RQ_BACKENDS "gles2|gles2_|GL ES 2 (rq/es2)|0|RQ_GLES2_SOURCES")
    if(VULKAN_FOUND)
      list(APPEND RQ_BACKENDS "vulkan|vk_|Vulkan (rq/vulkan)|1|RQ_VULKAN_SOURCES")
    endif()
    add_library(gtasa_rq_dispatch OBJECT ${RQ_DIR}/RQBackend.cpp)
    target_link_libraries(gtasa_rq_dispatch PRIVATE gtasa_port_flags)
    target_include_directories(gtasa_rq_dispatch PRIVATE ${RENDERER_DIR} ${CMAKE_CURRENT_BINARY_DIR}/rq)
    set_source_files_properties(${RQ_DIR}/RQBackend.cpp ${RQ_DIR}/RQBackendTable.cpp ${RQ_GLES2_SOURCES}
                                ${RQ_VULKAN_SOURCES} PROPERTIES COMPILE_OPTIONS "-std=gnu++11;-w")
    set(RQ_BACKEND_LIST "")
    set(RQ_BACKEND_OBJECTS)
    foreach(backend ${RQ_BACKENDS})
      string(REPLACE "|" ";" fields "${backend}")
      list(GET fields 0 name)
      list(GET fields 1 prefix)
      list(GET fields 2 description)
      list(GET fields 3 vulkan_window)
      list(GET fields 4 sources)
      string(APPEND RQ_BACKEND_LIST " RQ_BACKEND(\"${name}\", ${prefix})")
      add_library(gtasa_rq_${name} OBJECT ${${sources}} ${RQ_DIR}/RQBackendTable.cpp)
      target_link_libraries(gtasa_rq_${name} PRIVATE gtasa_port_flags PkgConfig::GLESV2 PkgConfig::SDL2)
      if(vulkan_window)
        target_link_libraries(gtasa_rq_${name} PRIVATE PkgConfig::VULKAN)
        target_compile_definitions(gtasa_rq_${name} PRIVATE GTASA_VULKAN_SHADERC_RUNTIME)
      endif()
      target_include_directories(gtasa_rq_${name} PRIVATE ${RENDERER_DIR} ${ROOT}/src/Game ${ROOT}/src/RenderWare)
      # the names every backend defines are the set's own in the source (rq/RQBackendNames.h, included first)
      target_compile_definitions(gtasa_rq_${name} PRIVATE "RQ_BACKEND_DESCRIPTION=\"${description}\""
                                 RQ_BACKEND_VULKAN_WINDOW=${vulkan_window} RQ_BACKEND_PREFIX=${prefix})
      target_compile_options(gtasa_rq_${name} PRIVATE -include ${RQ_DIR}/RQBackendNames.h)
      list(APPEND RQ_BACKEND_OBJECTS $<TARGET_OBJECTS:gtasa_rq_${name}>)
    endforeach()
  endif()
  file(MAKE_DIRECTORY ${CMAKE_CURRENT_BINARY_DIR}/rq)
  file(WRITE ${CMAKE_CURRENT_BINARY_DIR}/rq/rq_backends.h.new
       "// written by port/linux/CMakeLists.txt: the render queue backends linked in (rq/RQBackend.h)\n#define GTASA_RQ_BACKENDS${RQ_BACKEND_LIST}\n")
  configure_file(${CMAKE_CURRENT_BINARY_DIR}/rq/rq_backends.h.new ${CMAKE_CURRENT_BINARY_DIR}/rq/rq_backends.h COPYONLY)
  add_library(gtasa_renderer OBJECT ${RENDERER_SOURCES})
  if(METAL_FOUND)
    # the driver's units' GL ES types and constants; no GL is called outside rq/es2 (DXTTextureSwizzler.cpp's upload
    # is left out: GTASA_PORT_NO_GL)
    target_link_libraries(gtasa_renderer PRIVATE gtasa_port_flags PkgConfig::SDL2)
    target_include_directories(gtasa_renderer SYSTEM PRIVATE ${ROOT}/thirdparty/khronos)
    target_compile_definitions(gtasa_renderer PRIVATE GTASA_PORT_NO_GL)
  else()
    target_link_libraries(gtasa_renderer PRIVATE gtasa_port_flags PkgConfig::GLESV2 PkgConfig::SDL2)
  endif()
  target_include_directories(gtasa_renderer PRIVATE ${RENDERER_DIR} ${ROOT}/src/Game ${ROOT}/src/RenderWare)
  # RWMBR's C++ is newer than the game's (C++11: sizeof of a member) and warns a lot on PC's headers; as source
  # options they come after gtasa_port_flags' -std=gnu++98
  set_source_files_properties(${RENDERER_SOURCES} PROPERTIES COMPILE_OPTIONS "-std=gnu++11;-w")
  # the shader cache reads scache.txt through the game's CFileMgr
  set_property(SOURCE ${RENDERER_DIR}/RWMBR/SDK/gl2toes2/ImplShaderCache.cpp APPEND PROPERTY COMPILE_OPTIONS
               ${GAME_CXX_OPTIONS})
  # PC's custom pipelines (src/Game/Pipes/MBR's car, building and day/night building pipelines) on RWMBR's
  # (renderer/pipes/, through renderer/glue/custompipes.h): game code, with the game's flags
  set(RENDER_SOURCE stubs/render_null.cpp renderer/pipes/CustomBuildingDNPipeline.cpp
      renderer/pipes/CustomBuildingPipeline.cpp renderer/pipes/CustomCarEnvMapPipeline.cpp)
  set_property(SOURCE stubs/render_null.cpp APPEND PROPERTY COMPILE_DEFINITIONS GTASA_PORT_GLES2)
  set(RENDERER_OBJECTS $<TARGET_OBJECTS:gtasa_renderer> $<TARGET_OBJECTS:gtasa_rq_dispatch> ${RQ_BACKEND_OBJECTS})
  if(METAL_FOUND)
    message(STATUS "Linux port: renderer Metal (RWMBR), the macOS port's")
  elseif(VULKAN_FOUND)
    message(STATUS "Linux port: renderer GL ES 2 and Vulkan (RWMBR), chosen at start-up")
  else()
    message(STATUS "Linux port: renderer GL ES 2 (RWMBR)")
  endif()
else()
  set(RENDERER_OBJECTS)
  set(RENDER_SOURCE stubs/render_null.cpp)
  # an SDL2 window with no GL context (macOS has no GL ES: its null build's window, docs/macos-port.md)
  set_property(SOURCE platform/window_sdl2.cpp APPEND PROPERTY COMPILE_DEFINITIONS GTASA_PORT_RENDERER_NULL)
  message(STATUS "Linux port: renderer null")
endif()

# The movies (phase 5, docs/linux-port.md#movies): osw.cpp's player on movie/dshow_ffmpeg.cpp's DirectShow, which
# decodes with FFmpeg (libavformat, libavcodec, libswscale, libswresample) and draws with the renderer, so it needs the
# GL ES 2 one; without them stubs/movie_null.cpp's DirectShow makes no graph and the movies are skipped
set(GTASA_PORT_MOVIES "auto" CACHE STRING "The movies: ffmpeg, null, or auto (ffmpeg if found, with the GL ES 2 renderer)")
set_property(CACHE GTASA_PORT_MOVIES PROPERTY STRINGS auto ffmpeg null)
if((GLESV2_FOUND OR METAL_FOUND) AND NOT GTASA_PORT_MOVIES STREQUAL "null")
  pkg_check_modules(FFMPEG IMPORTED_TARGET libavformat libavcodec libavutil libswscale libswresample)
endif()
if(GTASA_PORT_MOVIES STREQUAL "ffmpeg" AND NOT FFMPEG_FOUND)
  message(FATAL_ERROR "GTASA_PORT_MOVIES is ffmpeg, but the GL ES 2 renderer or an (i386) FFmpeg isn't found")
endif()
if(FFMPEG_FOUND)
  set(MOVIE_SOURCE movie/dshow_ffmpeg.cpp)
  # FFmpeg's headers are C99 and newer C++'s
  set_property(SOURCE movie/dshow_ffmpeg.cpp APPEND PROPERTY COMPILE_OPTIONS -std=gnu++11)
  if(OPENAL_FOUND)
    # its sound on the port's DirectSound (audio/dsound_openal.cpp)
    set_property(SOURCE movie/dshow_ffmpeg.cpp APPEND PROPERTY COMPILE_DEFINITIONS GTASA_PORT_MOVIE_SOUND)
  endif()
  message(STATUS "Linux port: movies FFmpeg")
else()
  set(MOVIE_SOURCE stubs/movie_null.cpp)
  message(STATUS "Linux port: movies null")
endif()

# the ones that read the game's headers get its flags (the precompiled header's text, /J)
set(PLATFORM_GAME_SOURCES platform/osw_linux.cpp platform/cdstream_linux.cpp platform/aliases.cpp ${WINDOW_SOURCE}
    ${RENDER_SOURCE} platform/discord_presence.cpp)
set(PLATFORM_SOURCES platform/win32.cpp platform/crt.c platform/paths.cpp platform/settings.cpp platform/dinput_port.cpp
    platform/dinput_pads.cpp platform/diagnostics.cpp platform/hang_watchdog.cpp platform/crash_report.cpp
    platform/crash_notice.cpp ${MOVIE_SOURCE}
    ${PLATFORM_GAME_SOURCES})
if(USERTRACKS_FFMPEG)
  list(APPEND PLATFORM_SOURCES ${USERTRACKS_SOURCE})
else()
  list(APPEND PLATFORM_GAME_SOURCES ${USERTRACKS_SOURCE})
  list(APPEND PLATFORM_SOURCES ${USERTRACKS_SOURCE})
endif()
if(OPENAL_FOUND)
  list(APPEND PLATFORM_SOURCES ${AUDIO_SOURCES})
else()
  list(APPEND PLATFORM_GAME_SOURCES ${AUDIO_SOURCES})
  list(APPEND PLATFORM_SOURCES ${AUDIO_SOURCES})
endif()
if(NOT VORBISFILE_FOUND)
  # no (i386) libvorbisfile: PC's Vorbis streams open as failed until it's there (docs/linux-port.md#dependencies)
  list(APPEND PLATFORM_SOURCES stubs/vorbis_null.c)
endif()
add_library(gtasa_platform OBJECT ${PLATFORM_SOURCES})
# the build's git description for the crash and hang reports (#5619): the tag, the commits since and the commit, at the
# configure (a build folder that's built again without one keeps its first)
execute_process(COMMAND git describe --tags --always --dirty WORKING_DIRECTORY ${ROOT}
                OUTPUT_VARIABLE GTASA_PORT_BUILD_ID OUTPUT_STRIP_TRAILING_WHITESPACE ERROR_QUIET)
if(NOT GTASA_PORT_BUILD_ID)
  set(GTASA_PORT_BUILD_ID "unknown")
endif()
set_property(SOURCE platform/crash_report.cpp APPEND PROPERTY COMPILE_DEFINITIONS
             GTASA_PORT_BUILD_ID="${GTASA_PORT_BUILD_ID}")
target_link_libraries(gtasa_platform PRIVATE gtasa_port_flags)
target_include_directories(gtasa_platform PRIVATE ${ROOT}/src/Game ${ROOT}/src/RenderWare)
foreach(source ${PLATFORM_GAME_SOURCES})
  set_property(SOURCE ${source} APPEND PROPERTY COMPILE_OPTIONS ${GAME_CXX_OPTIONS})
endforeach()
if(SDL2_FOUND)
  target_link_libraries(gtasa_platform PRIVATE PkgConfig::SDL2)
  # the start-up diagnostics line and --diagnose (#4745): SDL's video drivers and GL paths
  set_property(SOURCE platform/diagnostics.cpp APPEND PROPERTY COMPILE_DEFINITIONS GTASA_PORT_SDL2)
endif()
if(METAL_FOUND)
  # the Metal renderer's render check (GTASA_PORT_RENDER_CHECK, render_check_metal.mm, #4664)
  target_sources(gtasa_platform PRIVATE platform/render_check_metal.mm)
  set_property(SOURCE platform/render_check_metal.mm APPEND PROPERTY COMPILE_OPTIONS -fobjc-arc)
  set_property(SOURCE platform/window_sdl2.cpp APPEND PROPERTY COMPILE_DEFINITIONS GTASA_PORT_METAL)
endif()
if(APPLE AND SDL2_FOUND)
  # macOS: the data folder chosen at first start, an AppKit folder chooser (#4673, docs/macos-port.md#folders)
  target_sources(gtasa_platform PRIVATE platform/data_folder_macos.mm)
  set_property(SOURCE platform/data_folder_macos.mm APPEND PROPERTY COMPILE_OPTIONS -fobjc-arc)
  set_property(SOURCE platform/paths.cpp APPEND PROPERTY COMPILE_DEFINITIONS GTASA_PORT_SDL2)
endif()
if(VULKAN_FOUND)
  # the window made for Vulkan, and its surface (platform/window_sdl2.cpp)
  set_property(SOURCE platform/window_sdl2.cpp APPEND PROPERTY COMPILE_DEFINITIONS GTASA_PORT_VULKAN)
  # and its render check (GTASA_PORT_RENDER_CHECK, #4718)
  target_sources(gtasa_platform PRIVATE platform/render_check_vulkan.cpp)
  target_link_libraries(gtasa_platform PRIVATE PkgConfig::VULKAN)
endif()
if(OPENAL_FOUND)
  target_link_libraries(gtasa_platform PRIVATE PkgConfig::OPENAL)
endif()
if(FFMPEG_FOUND)
  target_link_libraries(gtasa_platform PRIVATE PkgConfig::FFMPEG)
endif()
if(USERTRACKS_FFMPEG)
  target_link_libraries(gtasa_platform PRIVATE PkgConfig::FFMPEG_AUDIO)
endif()
# Linux: FFmpeg is loaded at run time (platform/ffmpeg_runtime.h, #5663), only its headers' major version, so a system
# without it or with another major starts the game with no movies and no MP3/AAC/WMA user tracks; its headers are
# needed to build, its libraries aren't linked. macOS links it. Every unit that includes the header gets the same
# definitions (its table of functions has swscale's with the movies)
set(FFMPEG_RUNTIME OFF)
if((FFMPEG_FOUND OR USERTRACKS_FFMPEG) AND NOT APPLE)
  set(FFMPEG_RUNTIME ON)
  set(FFMPEG_RUNTIME_SOURCES platform/ffmpeg_runtime.cpp)
  if(FFMPEG_FOUND)
    list(APPEND FFMPEG_RUNTIME_SOURCES ${MOVIE_SOURCE})
  endif()
  if(USERTRACKS_FFMPEG)
    list(APPEND FFMPEG_RUNTIME_SOURCES ${USERTRACKS_SOURCE})
  endif()
  target_sources(gtasa_platform PRIVATE platform/ffmpeg_runtime.cpp)
  set_property(SOURCE platform/ffmpeg_runtime.cpp APPEND PROPERTY COMPILE_OPTIONS -std=gnu++11)
  set_property(SOURCE ${FFMPEG_RUNTIME_SOURCES} APPEND PROPERTY COMPILE_DEFINITIONS GTASA_PORT_FFMPEG_RUNTIME)
  if(FFMPEG_FOUND)
    set_property(SOURCE ${FFMPEG_RUNTIME_SOURCES} APPEND PROPERTY COMPILE_DEFINITIONS GTASA_PORT_FFMPEG_SWSCALE)
  endif()
endif()

# The game: every port unit, RenderWare, the libraries and the platform layer
add_executable(gta_sa $<TARGET_OBJECTS:gtasa_game> $<TARGET_OBJECTS:gtasa_renderware>
               $<TARGET_OBJECTS:gtasa_thirdparty> $<TARGET_OBJECTS:gtasa_platform> ${RENDERER_OBJECTS})
set_target_properties(gta_sa PROPERTIES LINKER_LANGUAGE CXX)
# gtasamf, the modding framework, built into the game (thirdparty/gtasamf, a submodule at a recorded revision): main
# starts and stops it (platform/osw_linux.cpp). Its own target, with its own C++ standard, built for this port's arch
set(GTASAMF_EMBED_ONLY ON CACHE BOOL "" FORCE)
set(GTASAMF_EMBED_COMPILE_OPTIONS ${GTASA_ARCH_OPTIONS} ${GTASA_ARCH_COMPILE_OPTIONS})
add_subdirectory(${ROOT}/thirdparty/gtasamf ${CMAKE_CURRENT_BINARY_DIR}/gtasamf)
target_link_libraries(gta_sa PRIVATE gtasamf_embed)
execute_process(COMMAND git rev-parse --short=12 HEAD WORKING_DIRECTORY ${ROOT}
                OUTPUT_VARIABLE GTASA_REVISION OUTPUT_STRIP_TRAILING_WHITESPACE ERROR_QUIET)
if(NOT GTASA_REVISION)
  set(GTASA_REVISION "unknown")
endif()
execute_process(COMMAND git rev-parse --short=12 HEAD WORKING_DIRECTORY ${ROOT}/thirdparty/gtasamf
                OUTPUT_VARIABLE GTASAMF_REVISION OUTPUT_STRIP_TRAILING_WHITESPACE ERROR_QUIET)
message(STATUS "gtasamf: ${GTASAMF_REVISION} (thirdparty/gtasamf), embedded")
set_property(SOURCE platform/osw_linux.cpp APPEND PROPERTY COMPILE_DEFINITIONS
             GTASA_VERSION="${GTASA_PORT_BUILD_ID}" GTASA_REVISION="${GTASA_REVISION}")
set_property(SOURCE platform/osw_linux.cpp APPEND PROPERTY INCLUDE_DIRECTORIES ${ROOT}/thirdparty/gtasamf/include)
# dl: diagnostics.cpp opens the GL, EGL and Vulkan libraries it reports on (#4745); rq/vulkan opens shaderc and the
# movies and user tracks open FFmpeg (#5663)
target_link_libraries(gta_sa PRIVATE gtasa_port_flags pthread m ${CMAKE_DL_LIBS})
if(APPLE)
  include(${ROOT}/port/macos/bundle.cmake)
  if(SDL2_FOUND)
    target_link_libraries(gta_sa PRIVATE "-framework AppKit")
  endif()
endif()
# the exe's symbols file next to it, gta_sa.symbols.txt, from its own symbol table (#4750): `address name` lines at
# the link's base, for a modding framework or a debugger. A failure fails the build, saying why
if(NOT APPLE)
  add_custom_command(TARGET gta_sa POST_BUILD
    COMMAND ${Python3_EXECUTABLE} ${ROOT}/tools/linksymbols.py $<TARGET_FILE:gta_sa>
    VERBATIM)
endif()
if(SDL2_FOUND)
  target_link_libraries(gta_sa PRIVATE PkgConfig::SDL2)
endif()
if(GLESV2_FOUND)
  target_link_libraries(gta_sa PRIVATE PkgConfig::GLESV2)
endif()
if(VULKAN_FOUND)
  target_link_libraries(gta_sa PRIVATE PkgConfig::VULKAN)
endif()
if(METAL_FOUND)
  target_link_libraries(gta_sa PRIVATE PkgConfig::SHADERC ${GTASA_SPIRV_CROSS_LIBS} "-framework Metal"
                        "-framework QuartzCore" "-framework Foundation")
endif()
if(OPENAL_FOUND)
  target_link_libraries(gta_sa PRIVATE PkgConfig::OPENAL)
endif()
if(OPUS_FOUND)
  target_link_libraries(gta_sa PRIVATE PkgConfig::OPUS)
endif()
# the libraries loaded at run time (FFmpeg on Linux, shaderc for Vulkan) are looked for where the system keeps them,
# and in the build's own folders of them that aren't the system's (a nix shell's), through the binary's RUNPATH
set(RUNTIME_LIBRARY_DIRS)
if(FFMPEG_RUNTIME)
  list(APPEND RUNTIME_LIBRARY_DIRS ${FFMPEG_LIBRARY_DIRS} ${FFMPEG_AUDIO_LIBRARY_DIRS})
endif()
if(VULKAN_FOUND)
  pkg_check_modules(SHADERC_RUNTIME QUIET shaderc)
  list(APPEND RUNTIME_LIBRARY_DIRS ${SHADERC_RUNTIME_LIBRARY_DIRS})
endif()
if(RUNTIME_LIBRARY_DIRS)
  list(REMOVE_DUPLICATES RUNTIME_LIBRARY_DIRS)
  list(FILTER RUNTIME_LIBRARY_DIRS EXCLUDE REGEX "^/(usr/)?lib")
  foreach(dir ${RUNTIME_LIBRARY_DIRS})
    target_link_options(gta_sa PRIVATE "LINKER:-rpath,${dir}")
  endforeach()
endif()
if(FFMPEG_FOUND AND NOT FFMPEG_RUNTIME)
  target_link_libraries(gta_sa PRIVATE PkgConfig::FFMPEG)
endif()
if(USERTRACKS_FFMPEG AND NOT FFMPEG_RUNTIME)
  target_link_libraries(gta_sa PRIVATE PkgConfig::FFMPEG_AUDIO)
endif()

# the platform units, compiled as they are: not built by default, there for compile-report.py's count
add_library(gtasa_survey OBJECT EXCLUDE_FROM_ALL ${SURVEY_SOURCES})
target_link_libraries(gtasa_survey PRIVATE gtasa_port_flags)

# The Win32 shim's own test (ctest --test-dir build/linux): its file calls on a handle that isn't an open file fail
# as on Windows (#4758)
enable_testing()
add_executable(win32_handles_test tests/win32_handles.cpp platform/win32.cpp)
target_link_libraries(win32_handles_test PRIVATE gtasa_port_flags pthread)
add_test(NAME win32_handles COMMAND win32_handles_test)

# The crash report (#5619): a test program that installs it with the hang watchdog, crashes on its main thread, on a
# worker thread and by abort(), each in a child process, and checks the crash-*.txt each writes (the signal, the
# function that crashed, named from the test program's own symbols file, the other thread) and that a run that
# doesn't crash writes none. Linux's: macOS has no watchdog yet
if(NOT APPLE)
  add_executable(crash_report_test tests/crash_report.cpp platform/crash_report.cpp platform/hang_watchdog.cpp
                 platform/win32.cpp)
  target_link_libraries(crash_report_test PRIVATE gtasa_port_flags pthread ${CMAKE_DL_LIBS})
  # no inlining of the test's crashing functions, at any build type
  target_compile_options(crash_report_test PRIVATE -fno-inline)
  add_custom_command(TARGET crash_report_test POST_BUILD
    COMMAND ${Python3_EXECUTABLE} ${ROOT}/tools/linksymbols.py $<TARGET_FILE:crash_report_test>
    VERBATIM)
  add_test(NAME crash_report COMMAND crash_report_test)
endif()

# The next start's crash notice (#5619): a report said once (settings.ini's CrashReportShown), only crash_report.cpp's
# names counted, newer ones said again, "Open folder" running the opener, and no box nor record in a test run
add_executable(crash_notice_test tests/crash_notice.cpp platform/crash_notice.cpp)
target_link_libraries(crash_notice_test PRIVATE gtasa_port_flags pthread)
add_test(NAME crash_notice COMMAND crash_notice_test)

# sa.ini (#5664): src/Game/Core/UserSettings.cpp as it is, the game's parts stood in for: the text file keeps what it
# doesn't know, the controls' lines and the menu's settings read back, gta_sa.set is read with PC's checks, the import
# takes the old settings as they were, and sa.ini is written through a temporary file and read again
add_executable(user_settings_test tests/user_settings.cpp ${ROOT}/src/Game/Core/UserSettings.cpp)
target_link_libraries(user_settings_test PRIVATE gtasa_port_flags)
add_test(NAME user_settings COMMAND user_settings_test)

# CTimer's time helpers (#4427, docs/timers.md): each gives what the written-out comparison it replaced gave, across the
# game clock's 2^31 and 2^32 ms
add_executable(timer_helpers_test tests/timer_helpers.cpp)
target_link_libraries(timer_helpers_test PRIVATE gtasa_port_flags)
target_include_directories(timer_helpers_test PRIVATE ${ROOT}/src/Game)
add_test(NAME timer_helpers COMMAND timer_helpers_test)

# The skin pipeline's reinstance (#4848): skinmbr.cpp as it is, its calls stubbed in the test, which locks an instanced
# 4-weight skinned geometry and checks the array drawn after the reinstance holds the same vertex bytes
if(TARGET gtasa_renderer AND GLESV2_FOUND)
  add_executable(skin_reinstance_test tests/skin_reinstance.cpp
                 ${RENDERER_DIR}/RWMBR/SDK/plugin/skin2/mbr/skinmbr.cpp)
  set_property(SOURCE tests/skin_reinstance.cpp PROPERTY COMPILE_OPTIONS "-std=gnu++11;-w")
  target_link_libraries(skin_reinstance_test PRIVATE gtasa_port_flags PkgConfig::GLESV2)
  target_include_directories(skin_reinstance_test PRIVATE ${RENDERER_DIR} ${ROOT}/src/Game ${ROOT}/src/RenderWare)
  add_test(NAME skin_reinstance COMMAND skin_reinstance_test)
endif()
