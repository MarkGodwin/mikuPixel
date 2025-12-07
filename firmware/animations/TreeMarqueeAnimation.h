#pragma once

#include "IAnimation.h"

#include "NeoPixelBuffer.h"
#include "TreePixels.h"

class TreeMarqueeAnimation : public IAnimation
{
public:
    TreeMarqueeAnimation(std::shared_ptr<std::vector<PixelPosition>> pixelPositions)
    : _pixelPositions(std::move(pixelPositions))
    {
    }

    virtual uint32_t DrawFrame(NeoPixelFrame frame, uint32_t frameCounter) override;

private:
    std::shared_ptr<std::vector<PixelPosition>> _pixelPositions;
    int _directionIndex = 0;
};
