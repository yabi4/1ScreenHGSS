// FullDex renders the world in its own GL context. Keep pygame's display
// surface independent so SDL can resize it without invalidating the shaders.
#include <SDL.h>
#include <cstdlib>
#include <string>

#include "frontend/glad/glad.h"
#include "GPU3D_GLThread.h"
#include "GPU3D_WideGpu.h"

using namespace melonDS;

namespace {
SDL_Window* window = nullptr;
SDL_GLContext context = nullptr;

bool bindWorldContext(std::string& info) {
    if (SDL_GL_MakeCurrent(window, context) != 0 ||
        !gladLoadGLLoader(SDL_GL_GetProcAddress) || !GLAD_GL_VERSION_4_3) return false;
    const auto* renderer = reinterpret_cast<const char*>(glGetString(GL_RENDERER));
    info = renderer ? renderer : "";
    // On machines without a GPU the native CPU rasterizer is considerably
    // faster than an OpenGL software implementation.
    return info.find("llvmpipe") == std::string::npos ||
           std::getenv("ONESCREEN_FORCE_GL");
}
}

void stopGraphics() {
    WideGpuStop();
    if (context) SDL_GL_DeleteContext(context);
    if (window) SDL_DestroyWindow(window);
    context = nullptr;
    window = nullptr;
}

void startGraphics() {
    if (std::getenv("ONESCREEN_SOFTWARE") || !SDL_WasInit(SDL_INIT_VIDEO)) return;
    SDL_Window* previous = SDL_GL_GetCurrentWindow();
    SDL_GLContext current = SDL_GL_GetCurrentContext();
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_MAJOR_VERSION, 4);
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION, 3);
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_PROFILE_MASK, SDL_GL_CONTEXT_PROFILE_CORE);
    window = SDL_CreateWindow("", 0, 0, 16, 16, SDL_WINDOW_OPENGL | SDL_WINDOW_HIDDEN);
    if (window) context = SDL_GL_CreateContext(window);
    SDL_GL_ResetAttributes();
    SDL_GL_MakeCurrent(previous, current);
    if (!context) {
        stopGraphics();
        return;
    }

    GLThreadRenderer::CreateContext = bindWorldContext;
    WideGpuGLGetProc = SDL_GL_GetProcAddress;
    WideGpuGLThreaded = true;
    WideGpuGLRelease = [] { SDL_GL_MakeCurrent(nullptr, nullptr); };
    std::string info;
    if (!WideGpuStart(info)) stopGraphics();
}
