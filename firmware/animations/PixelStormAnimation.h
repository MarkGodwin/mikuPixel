#pragma once

#include "IAnimation.h"
#include "NeoPixelBuffer.h"
#include "MikuSignatureSmall.h"
#include <array>
#include <memory>
#include <random>
#include <deque>

class PixelStormAnimation : public IAnimation
{
public:
    PixelStormAnimation(bool mikuMode = false);
    virtual uint32_t DrawFrame(NeoPixelFrame frame, uint32_t frameCounter) override;

private:
    static constexpr float DECAY_RATE = 0.95f;  // How quickly drops fade
    static constexpr float SPREAD_FACTOR = 0.25f; // How much color spreads to neighbors

    // Double-buffered grid for blurring
    using GridArray = std::array<std::array<neopixel, GRID_WIDTH>, GRID_HEIGHT>;
    std::unique_ptr<GridArray> _currentBuffer;
    std::unique_ptr<GridArray> _nextBuffer;

    struct Drop {
        int x;
        int y;
        neopixel color;
        int framesRemaining;
    };

    bool _mikuMode;
    std::deque<Drop> _drops;

    GridArray *ApplyBlurKernel();
    neopixel GenerateRandomColor();

    std::mt19937 _randomGen;
};
