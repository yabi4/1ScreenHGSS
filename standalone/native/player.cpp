// Host adapter for FullDex's melonDS core and high-resolution scene compositor.
// The DS still draws both 256x192 screens. Only the host picture is replaced.
#include <algorithm>
#include <cstring>
#include <ctime>
#include <cstdlib>
#include <memory>
#include <vector>
#include <string>

#include "NDS.h"
#include "GPU2D_Soft.h"
#include "GPU3D_Soft.h"
#include "GPU3D_Wide.h"
#include "GPU3D_WideGpu.h"
#ifdef OGLRENDERER_ENABLED
extern std::string graphicsStatus;
void startGraphics();
void stopGraphics();
#endif
#include "host.h"
#include "merged.h"
#ifdef OGLRENDERER_ENABLED
#include "gpucompose.h"
#endif

#ifdef _WIN32
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C" __attribute__((visibility("default")))
#endif

using namespace melonDS;

// The fork also supports ahead-of-time recompilation. We always use melonDS.
namespace melonDS { bool RecompRun(ARMv5*) { return false; } }

namespace Host {
bool StopRequested = false;
int LogLevel = 3;
// Storage polls the cartridge directly and atomically replaces the selected save.
void SaveDirty(const uint8_t*, uint32_t) {}
}

namespace {
constexpr unsigned SaveSize = 512 * 1024;
std::unique_ptr<NDS> console;
std::vector<u32> output;
unsigned warmup;
#ifdef OGLRENDERER_ENABLED
SDL_Renderer* display;
SDL_Texture* lcd;
SDL_Texture* panel;
std::unique_ptr<GpuCompositor> compositor;
SDL_AudioDeviceID audio;
SDL_Rect dsRect, worldRect;
#endif
u32 callbackAddress, fieldCallback;

bool inField() {
    if (!callbackAddress) return true; // optional --no-hook build
    u32 current;
    std::memcpy(&current, console->MainRAM + (callbackAddress - 0x02000000), sizeof(current));
    return current == fieldCallback;
}

bool topShows3D() {
    const auto display = console->GPU.GPU2D_A.DispCnt;
    return (console->PowerControl9 & (1 << 15)) && ((display >> 16) & 3) == 1
        && (display & (1 << 8)) && (display & (1 << 3));
}

void prepare(int width, int height) {
    // Widen only the field. The title and other authored 4:3 scenes still
    // get the higher internal resolution, with the original projection.
    if (!inField()) width = std::min(width, height * 4 / 3);
    if (Wide.Width == width && Wide.Height == height) return;
    WideWait();
    Wide.Width = width;
    Wide.Height = height;
    Wide.ViewWidth = MergedMakeView(width, height).width;
    Wide.ExtendEdges = false;
    Wide.Owner = (width > 256 || height > 192) ? &console->GPU.GPU3D : nullptr;
    // Geometry and DS layer masks pass through different frame buffers.
    warmup = 3;
}

const u32* picture(int& width, int& height) {
    auto& gpu = console->GPU;
    const auto* top = gpu.Framebuffer[gpu.FrontBuffer][0].get();
    width = 256;
    height = 192;
    if (!Wide.Owner || warmup || !topShows3D() || !Wide.Front ||
        Wide.FrontW != Wide.Width || Wide.FrontH != Wide.Height) return top;

    auto& renderer = static_cast<GPU2D::SoftRenderer&>(gpu.GetRenderer2D());
    ScreenImage screens[2] = {
        {top, renderer.LayerFlags[0], renderer.EdgeColour[0],
         renderer.EdgeBlend[0], renderer.EdgeFlat[0]}, {}
    };
    const auto* flags = screens[0].flags;
    if (std::none_of(flags, flags + 256*192,
                     [](u8 f) { return LayerClass(f) == LAYER_3D; })) return top;

    Scene scene;
    scene.items.push_back(FullScreen(0));
    scene.wide = true;
    if (Wide.ViewWidth > 256) {
        if (!inField() || MergedEdgesArePicture(scene, screens)) return top;
        scene.smartEdges = true;
        scene.weatherObj = MergedParticleWeather(screens[0]);
        MergedPrepareEdgeWindows(scene, screens);
    }

    // Fade the new pixels along with the DS image, including door transitions.
    const auto& a = gpu.GPU2D_A;
    WideImage world{Wide.Front, Wide.FrontW, Wide.FrontH};
    const int mode = (a.MasterBrightness >> 14) & 3;
    if ((mode == 1 || mode == 2) && (a.MasterBrightness & 31)) {
        world.fadeMode = mode;
        world.fade = std::min(16, a.MasterBrightness & 31);
    } else if ((a.BlendCnt & 1) && (a.BlendCnt & 0x80)) {
        world.fadeMode = (a.BlendCnt & 0x40) ? 2 : 1;
        world.fade = std::min<int>(16, a.EVY);
    }
    width = world.w;
    height = world.h;
#ifdef OGLRENDERER_ENABLED
    if (display) {
        const auto& rect = Wide.ViewWidth > 256 ? worldRect : dsRect;
        SDL_RenderSetViewport(display, &rect);
        world.serial = Wide.FrontSerial;
        compositor->Draw(scene, screens, rect.w, rect.h, false, &world);
        SDL_RenderSetViewport(display, nullptr);
        return top;
    }
#endif
    MergedCompose(scene, screens, width, height, output, false, &world);
    return output.data();
}
} // namespace

API void player_close() {
    // The DS worker reads polygons owned by this console. Join it before
    // tearing down either the wide renderer or the cartridge.
    if (console)
        if (auto* soft = dynamic_cast<SoftRenderer*>(&console->GPU.GetRenderer3D()))
            soft->SetThreaded(false, console->GPU);
    WideWait();
    WideShutdown();
#ifdef OGLRENDERER_ENABLED
    compositor.reset();
    if (display) SDL_DestroyRenderer(display); // also frees the compositor textures
    display = nullptr;
    lcd = panel = nullptr;
    stopGraphics();
#endif
    Wide = {};
    console.reset();
    output.clear();
}

API bool player_start(const u8* rom, u32 length, const u8* save, u32 callback, u32 field) {
    if (console || !rom || !save || length < 512) return false;
    if (callback && (callback < 0x02000000 || callback > 0x023ffffc)) return false;
    try {
        NDSCart::NDSCartArgs cartArgs;
        cartArgs.SRAMLength = SaveSize;
        cartArgs.SRAM = std::make_unique<u8[]>(SaveSize);
        std::memcpy(cartArgs.SRAM.get(), save, SaveSize);
        auto cart = NDSCart::ParseROM(rom, length, nullptr, std::move(cartArgs));
        if (!cart || cart->GetSaveMemoryLength() != SaveSize) return false;
        Host::StopRequested = false;
        callbackAddress = callback;
        fieldCallback = field;
        NDSArgs args;
#if defined(__linux__) && defined(__x86_64__)
        args.JIT->FastMemory = !std::getenv("SSR_JIT_NOFASTMEM");
#else
        args.JIT->FastMemory = false;
#endif
        console = std::make_unique<NDS>(std::move(args));
        console->SetNDSCart(std::move(cart));
        console->Reset();
        console->SetupDirectBoot("game.nds");
        const auto now = std::time(nullptr);
        const auto t = *std::localtime(&now);
        console->RTC.SetDateTime(t.tm_year + 1900, t.tm_mon + 1, t.tm_mday,
                                 t.tm_hour, t.tm_min, t.tm_sec);
        console->Start();
        if (!std::getenv("SSR_NO_RENDER_THREAD"))
            if (auto* soft = dynamic_cast<SoftRenderer*>(&console->GPU.GetRenderer3D()))
                soft->SetThreaded(true, console->GPU);
#ifdef OGLRENDERER_ENABLED
        startGraphics();
#endif
        return true;
    } catch (...) {
        player_close();
        return false;
    }
}

API bool player_gpu() {
    return WideGpuCurrent != nullptr;
}

API const u8* player_save() {
    return console->GetNDSSave();
}

// The returned pixels remain valid until the next frame or player_close.
API const u32* player_frame(u32 buttons, int x, int y, int* width, int* height) {
    try {
        prepare(*width, *height);
        console->SetKeyMask(~buttons & 0xfff);
        if (x >= 0) console->TouchScreen(x, y);
        else console->ReleaseScreen();
        console->RunFrame();
        if (warmup) --warmup;
        if (Host::StopRequested) return nullptr;
#ifdef OGLRENDERER_ENABLED
        // Composition happens at presentation time so late frames can skip it.
        if (display) {
            *width = 256;
            *height = 192;
            auto& gpu = console->GPU;
            return gpu.Framebuffer[gpu.FrontBuffer][0].get();
        }
#endif
        return picture(*width, *height);
    } catch (...) {
        return nullptr;
    }
}

API int player_audio(s16* dst, int capacity) {
    auto& spu = console->SPU;
    return spu.ReadOutput(dst, std::min(capacity, spu.GetOutputSize()));
}

#ifdef OGLRENDERER_ENABLED
API const char* player_graphics_status() {
    return graphicsStatus.c_str();
}

API bool player_display(unsigned id) {
    if (!WideGpuCurrent || display) return false;
    display = SDL_CreateRenderer(SDL_GetWindowFromID(id), -1, SDL_RENDERER_ACCELERATED);
    if (!display) {
        graphicsStatus += std::string(" / SDL_CreateRenderer: ") + SDL_GetError();
        return false;
    }
    lcd = SDL_CreateTexture(display, SDL_PIXELFORMAT_ARGB8888, SDL_TEXTUREACCESS_STREAMING, 256, 192);
    if (!lcd) {
        graphicsStatus += std::string(" / SDL_CreateTexture: ") + SDL_GetError();
        SDL_DestroyRenderer(display);
        display = nullptr;
        return false;
    }
    SDL_SetTextureScaleMode(lcd, SDL_ScaleModeNearest);
    compositor = std::make_unique<GpuCompositor>(display);
    return true;
}

// A pause captures the current back buffer once. During play no pixels are
// read back from the SDL renderer or copied through the Python window surface.
API bool player_draw(int x, int y, int w, int h, bool wide, void* capture, int pitch, int rows) {
    dsRect = {x, y, w, h};
    worldRect = dsRect;
    int rw, rh;
    if (SDL_GetRendererOutputSize(display, &rw, &rh) != 0 || rw <= 0 || rh <= 0) return false;
    if (wide) worldRect = {0, 0, rw, rh};
    int width, height;
    const auto* pixels = picture(width, height);
    if (width == 256 && height == 192) {
        SDL_SetRenderDrawColor(display, 0, 0, 0, 255);
        SDL_RenderClear(display);
        SDL_UpdateTexture(lcd, nullptr, pixels, 256 * 4);
        SDL_RenderCopy(display, lcd, nullptr, &dsRect);
    }
    if (capture) {
        if (pitch >= rw * 4 && rh <= rows)
            SDL_RenderReadPixels(display, nullptr, SDL_PIXELFORMAT_ARGB8888, capture, pitch);
    } else SDL_RenderPresent(display);
    return width != 256 || height != 192;
}

API void player_overlay(const void* pixels, int w, int h, int pitch) {
    if (pixels) {
        if (panel) SDL_DestroyTexture(panel);
        panel = SDL_CreateTexture(display, SDL_PIXELFORMAT_ARGB8888, SDL_TEXTUREACCESS_STATIC, w, h);
        if (panel) SDL_UpdateTexture(panel, nullptr, pixels, pitch);
    }
    if (!panel) return;
    SDL_RenderCopy(display, panel, nullptr, nullptr);
    SDL_RenderPresent(display);
}

API bool player_audio_open() {
    if (SDL_InitSubSystem(SDL_INIT_AUDIO) != 0) return false;
    SDL_AudioSpec spec{};
    spec.freq = 48000;
    spec.format = AUDIO_S16SYS;
    spec.channels = 2;
    spec.samples = 1024;
    audio = SDL_OpenAudioDevice(nullptr, 0, &spec, nullptr, 0);
    if (!audio) SDL_QuitSubSystem(SDL_INIT_AUDIO);
    return audio != 0;
}

API void player_audio_stop(bool close) {
    SDL_PauseAudioDevice(audio, 1);
    SDL_ClearQueuedAudio(audio);
    if (close) {
        SDL_CloseAudioDevice(audio);
        audio = 0;
        SDL_QuitSubSystem(SDL_INIT_AUDIO);
    }
}

API bool player_queue(s16* samples, int count, int volume) {
    // Stereo S16 frames. Prime ~85 ms once, then let SDL consume one
    // continuous stream even when the game stops drawing the 3D world.
    const auto queued = SDL_GetQueuedAudioSize(audio) / 4;
    if (volume != 100)
        for (int i = 0; i < count * 2; ++i) samples[i] = samples[i] * volume / 100;
    if (queued < 9600) SDL_QueueAudio(audio, samples, count * 4);
    if (SDL_GetAudioDeviceStatus(audio) == SDL_AUDIO_PAUSED) {
        if (queued + count >= 4096) SDL_PauseAudioDevice(audio, 0);
        return false;
    }
    return queued < 1536;
}
#endif
