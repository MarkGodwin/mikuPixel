#pragma once

#include "IAnimation.h"

#include "NeoPixelBuffer.h"
#include "TreePixels.h"

class TreeSpinAnimation : public IAnimation
{
public:
    TreeSpinAnimation(std::shared_ptr<std::vector<PixelPosition>> pixelPositions);

    virtual uint32_t DrawFrame(NeoPixelFrame frame, uint32_t frameCounter) override;

private:
    std::vector<float> _angles; // Angle for each pixel from tree centre
    int segments = 2;
};
