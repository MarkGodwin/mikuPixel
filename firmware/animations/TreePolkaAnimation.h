#pragma once

#include "IAnimation.h"

#include "NeoPixelBuffer.h"
#include "TreePixels.h"
#include <deque>
#include <random>
#include "TreePixels.h"

class TreePolkaAnimation : public IAnimation
{
public:
    TreePolkaAnimation(std::shared_ptr<std::vector<PixelPosition>> pixelPositions);

    virtual uint32_t DrawFrame(NeoPixelFrame frame, uint32_t frameCounter) override;

private:
    std::shared_ptr<std::vector<PixelPosition>> _pixelPositions;
    PixelPosition _dotPositions[16];
    uint32_t _nextDot = 0;

    std::mt19937 _randomGen;
};
